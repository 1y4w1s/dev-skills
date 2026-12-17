from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import symtable
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gate_common  # noqa: E402


def _scan_py_symtable_closure_taint(root: Path, py_files: list[Path]) -> list[dict[str, Any]]:
    import ast

    findings: list[dict[str, Any]] = []
    for fp in py_files:
        text, enc_err = gate_common.read_source_safely(fp)
        if text is None or enc_err:
            continue
        rel = fp.relative_to(root).as_posix()
        try:
            st_root = symtable.symtable(text, rel, "exec")
            tree = gate_common.parse_python_ast(text, rel)
        except SyntaxError:
            continue

        free_in_children: set[str] = set()
        for child in st_root.get_children():
            if child.get_type() == "function":
                for sub in child.get_children():
                    if sub.get_type() == "function":
                        free_in_children.update(sub.get_frees())
        if not free_in_children:
            continue

        tainted_outer: dict[str, int] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.JoinedStr):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id in free_in_children:
                        tainted_outer[tgt.id] = node.lineno
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"execute", "executemany"}
                and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id in tainted_outer
            ):
                var_name = node.args[0].id
                src_ln = tainted_outer[var_name]
                findings.append(
                    {
                        "gate": "semantic:py_semantic",
                        "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                        "severity": "error",
                        "file": rel,
                        "line": node.lineno,
                        "message": f"Closure-captured SQL variable '{var_name}' in execute()",
                        "detail": f"Closure-captured SQL variable '{var_name}' in execute()",
                        "trace": [
                            {
                                "role": "source",
                                "file": rel,
                                "line": src_ln,
                                "symbol": var_name,
                                "detail": "outer scope f-string",
                            },
                            {
                                "role": "propagator",
                                "file": rel,
                                "line": src_ln,
                                "symbol": var_name,
                                "detail": "symtable free-var capture",
                            },
                            {
                                "role": "sink",
                                "file": rel,
                                "line": node.lineno,
                                "symbol": var_name,
                                "detail": f"execute({var_name})",
                            },
                        ],
                    }
                )
    return findings


_TAINT_SOURCE_RE = re.compile(
    r"\b(?:request|req)\.(?:args|form|json|values|query_params|path_params|body)"
    r"|\binput\s*\(|\bsys\.argv\b"
)


def _node_is_tainted(node: ast.AST, tainted_vars: set[str], src_text: str) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in tainted_vars:
            return True
        if (
            isinstance(sub, ast.Attribute)
            and isinstance(sub.value, ast.Name)
            and f"{sub.value.id}.{sub.attr}" in tainted_vars
        ):
            return True
    seg = ast.get_source_segment(src_text, node) or ""
    return bool(_TAINT_SOURCE_RE.search(seg))


def _scan_py_interprocedural_taint(
    root: Path, py_files: list[Path], *, max_hops: int = 4
) -> list[dict[str, Any]]:
    fn_defs: dict[str, list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, str]]] = {}
    for fp in py_files:
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
            tree = gate_common.parse_python_ast(text, fp.name)
        except (OSError, SyntaxError):
            continue
        rel = fp.relative_to(root).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_defs.setdefault(node.name, []).append((rel, node, text))

    tainted_params: dict[tuple[str, str, int], dict[str, list[dict[str, Any]]]] = {}
    for _name, defs in fn_defs.items():
        for rel, fn, text in defs:
            local_taint: dict[str, list[dict[str, Any]]] = {}
            for dec in fn.decorator_list:
                d_txt = ast.get_source_segment(text, dec) or ""
                if re.search(r"\b(?:app|router)\.(?:get|post|put|patch|delete)\b", d_txt):
                    for arg in list(fn.args.args) + list(fn.args.kwonlyargs):
                        if arg.arg not in {"self", "cls", "db", "cur", "conn", "session"}:
                            local_taint[arg.arg] = [
                                {
                                    "role": "source",
                                    "file": rel,
                                    "line": fn.lineno,
                                    "symbol": arg.arg,
                                    "detail": f"route handler parameter '{arg.arg}'",
                                }
                            ]
                    for default in list(fn.args.defaults) + list(fn.args.kw_defaults):
                        if isinstance(default, ast.Call):
                            dep_nm = (
                                default.func.id
                                if isinstance(default.func, ast.Name)
                                else (
                                    default.func.attr
                                    if isinstance(default.func, ast.Attribute)
                                    else ""
                                )
                            )
                            if dep_nm == "Depends" and default.args:
                                fn_arg = default.args[0]
                                dep_target = (
                                    fn_arg.id
                                    if isinstance(fn_arg, ast.Name)
                                    else (
                                        fn_arg.attr
                                        if isinstance(fn_arg, ast.Attribute)
                                        else ""
                                    )
                                )
                                for d_rel, d_fn, _d_txt in fn_defs.get(dep_target, []):
                                    d_key = (d_rel, d_fn.name, d_fn.lineno)
                                    bucket = tainted_params.setdefault(d_key, {})
                                    skip_args = {"self", "cls", "db", "cur", "conn", "session"}
                                    for d_arg in d_fn.args.args:
                                        if d_arg.arg not in skip_args:
                                            dep_msg = f"FastAPI Depends({dep_target}) param"
                                            bucket.setdefault(
                                                d_arg.arg,
                                                [
                                                    {
                                                        "role": "source",
                                                        "file": rel,
                                                        "line": fn.lineno,
                                                        "symbol": d_arg.arg,
                                                        "detail": dep_msg,
                                                    }
                                                ],
                                            )
            for stmt in ast.walk(fn):
                if isinstance(stmt, ast.Assign):
                    if _node_is_tainted(stmt.value, set(local_taint), text):
                        for tgt in stmt.targets:
                            t_sym = (
                                tgt.id
                                if isinstance(tgt, ast.Name)
                                else (
                                    f"{tgt.value.id}.{tgt.attr}"
                                    if isinstance(tgt, ast.Attribute)
                                    and isinstance(tgt.value, ast.Name)
                                    else ""
                                )
                            )
                            if t_sym:
                                local_taint.setdefault(
                                    t_sym,
                                    [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": t_sym,
                                            "detail": "tainted assignment",
                                        }
                                    ],
                                )
                elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                    for item in stmt.items:
                        if _node_is_tainted(item.context_expr, set(local_taint), text):
                            if isinstance(item.optional_vars, ast.Name):
                                local_taint.setdefault(
                                    item.optional_vars.id,
                                    [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": item.optional_vars.id,
                                            "detail": "tainted with-as binding",
                                        }
                                    ],
                                )
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                cname = (
                    call.func.id
                    if isinstance(call.func, ast.Name)
                    else (call.func.attr if isinstance(call.func, ast.Attribute) else "")
                )
                if not cname or cname not in fn_defs:
                    continue
                for idx, arg in enumerate(call.args):
                    if _node_is_tainted(arg, set(local_taint), text):
                        for c_rel, c_fn, _c_txt in fn_defs[cname]:
                            if idx < len(c_fn.args.args):
                                p_name = c_fn.args.args[idx].arg
                                c_key = (c_rel, c_fn.name, c_fn.lineno)
                                bucket = tainted_params.setdefault(c_key, {})
                                if p_name not in bucket:
                                    bucket[p_name] = [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": call.lineno,
                                            "symbol": cname,
                                            "detail": f"tainted arg passed to {cname}({p_name})",
                                        }
                                    ]

    for _hop in range(max_hops):
        changed = False
        for _name, defs in fn_defs.items():
            for rel, fn, text in defs:
                fkey = (rel, fn.name, fn.lineno)
                seed = dict(tainted_params.get(fkey) or {})
                if not seed:
                    continue
                for stmt in ast.walk(fn):
                    if isinstance(stmt, ast.Assign):
                        if _node_is_tainted(stmt.value, set(seed), text):
                            for tgt in stmt.targets:
                                if isinstance(tgt, ast.Name) and tgt.id not in seed:
                                    first_trace = next(iter(seed.values()))
                                    seed[tgt.id] = first_trace + [
                                        {
                                            "role": "propagator",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": tgt.id,
                                            "detail": f"assigned from tainted param in {fn.name}",
                                        }
                                    ]
                for call in ast.walk(fn):
                    if not isinstance(call, ast.Call):
                        continue
                    cname = (
                        call.func.id
                        if isinstance(call.func, ast.Name)
                        else (call.func.attr if isinstance(call.func, ast.Attribute) else "")
                    )
                    if not cname or cname not in fn_defs:
                        continue
                    for idx, arg in enumerate(call.args):
                        if _node_is_tainted(arg, set(seed), text):
                            for c_rel, c_fn, _c_txt in fn_defs[cname]:
                                if idx < len(c_fn.args.args):
                                    p_name = c_fn.args.args[idx].arg
                                    c_key = (c_rel, c_fn.name, c_fn.lineno)
                                    bucket = tainted_params.setdefault(c_key, {})
                                    if p_name not in bucket:
                                        first_trace = next(iter(seed.values()))
                                        bucket[p_name] = first_trace + [
                                            {
                                                "role": "propagator",
                                                "file": rel,
                                                "line": call.lineno,
                                                "symbol": cname,
                                                "detail": f"forwarded to {cname}({p_name})",
                                            }
                                        ]
                                        changed = True
        if not changed:
            break

    findings: list[dict[str, Any]] = []
    seen_sinks: set[tuple[str, int]] = set()
    for _name, defs in fn_defs.items():
        for rel, fn, text in defs:
            fkey = (rel, fn.name, fn.lineno)
            seed = dict(tainted_params.get(fkey) or {})
            if not seed:
                continue
            for stmt in ast.walk(fn):
                if isinstance(stmt, ast.Assign) and _node_is_tainted(stmt.value, set(seed), text):
                    for tgt in stmt.targets:
                        if isinstance(tgt, ast.Name) and tgt.id not in seed:
                            seed[tgt.id] = next(iter(seed.values()))
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                sink_name = ""
                if (
                    isinstance(call.func, ast.Attribute)
                    and call.func.attr in {"execute", "executemany", "system", "popen"}
                ):
                    sink_name = call.func.attr
                elif isinstance(call.func, ast.Name) and call.func.id in {"eval", "exec"}:
                    sink_name = call.func.id
                if not sink_name or not call.args:
                    continue
                if _node_is_tainted(call.args[0], set(seed), text):
                    sk = (rel, call.lineno)
                    if sk in seen_sinks:
                        continue
                    seen_sinks.add(sk)
                    trace = list(next(iter(seed.values()))) + [
                        {
                            "role": "sink",
                            "file": rel,
                            "line": call.lineno,
                            "symbol": sink_name,
                            "detail": f"tainted argument reaches {sink_name}()",
                        }
                    ]
                    findings.append(
                        {
                            "gate": "semantic:py_semantic",
                            "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                            "severity": "error",
                            "file": rel,
                            "line": call.lineno,
                            "message": (
                                f"Inter-procedural tainted flow ({len(trace) - 1} hops) "
                                f"reaches {sink_name}() in {fn.name}()"
                            ),
                            "detail": f"Inter-procedural taint reaches {sink_name}()",
                            "trace": trace,
                        }
                    )
    return findings


def run_py_semantic_provider(
    root: Path,
    *,
    timeout_sec: int = 25,
    require_pyright: bool = False,
) -> dict[str, Any]:
    py_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", ".venv", "venv", "__pycache__"})
        if p.suffix.lower() == ".py"
    ]
    if not py_files:
        return {
            "provider": "py_semantic",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no .py files found",
        }
    venv_pyr = root / ".venv" / ("Scripts" if os.name == "nt" else "bin") / (
        "pyright.exe" if os.name == "nt" else "pyright"
    )
    pyr_bin = str(venv_pyr) if venv_pyr.is_file() else shutil.which("pyright")
    if pyr_bin:
        try:
            proc = subprocess.run(
                [pyr_bin, "--outputjson"],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                check=False,
            )
            payload = json.loads(proc.stdout or "{}")
            findings: list[dict[str, Any]] = []
            for diag in payload.get("generalDiagnostics", []):
                if diag.get("severity") != "error":
                    continue
                fpath = str(diag.get("file") or "")
                rng = diag.get("range") or {}
                ln = int((rng.get("start") or {}).get("line", 0)) + 1
                msg = str(diag.get("message") or "")
                rule = str(diag.get("rule") or "PYRIGHT_ERROR")
                findings.append(
                    {
                        "gate": "semantic:py_semantic",
                        "rule_id": f"SEMANTIC_{rule}",
                        "severity": "error",
                        "file": fpath.replace("\\", "/"),
                        "line": ln,
                        "message": msg,
                        "detail": msg,
                        "trace": [
                            {
                                "role": "type_check",
                                "file": fpath.replace("\\", "/"),
                                "line": ln,
                                "symbol": rule,
                                "detail": msg,
                            }
                        ],
                    }
                )
            return {
                "provider": "py_semantic",
                "engine": "pyright",
                "status": "FAIL" if findings else "PASS",
                "findings": findings,
                "scanned_files": len(py_files),
            }
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            return {
                "provider": "py_semantic",
                "status": "ERROR",
                "findings": [],
                "detail": str(exc),
            }

    if require_pyright:
        return {
            "provider": "py_semantic",
            "status": "MISSING_RUNTIME",
            "findings": [],
            "detail": "pyright not found on PATH",
        }

    sym_findings = _scan_py_symtable_closure_taint(root, py_files)
    ip_findings = _scan_py_interprocedural_taint(root, py_files)
    all_py = sym_findings + ip_findings
    return {
        "provider": "py_semantic",
        "engine": "symtable+interproc",
        "status": "FAIL" if all_py else "PASS",
        "findings": all_py,
        "scanned_files": len(py_files),
    }
