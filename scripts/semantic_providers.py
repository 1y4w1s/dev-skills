from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import symtable
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gate_common  # noqa: E402

VALID_POLICIES = frozenset({"block", "partial", "skip"})

_GO_TYPES_INSPECTOR_SRC = r'''package main

import (
	"encoding/json"
	"go/ast"
	"go/importer"
	"go/parser"
	"go/token"
	"go/types"
	"os"
	"path/filepath"
	"strings"
)

type finding struct {
	RuleID   string `json:"rule_id"`
	Severity string `json:"severity"`
	File     string `json:"file"`
	Line     int    `json:"line"`
	Detail   string `json:"detail"`
	TypeInfo string `json:"type_info"`
}

func main() {
	if len(os.Args) < 2 {
		os.Exit(2)
	}
	root := os.Args[1]
	fset := token.NewFileSet()
	var files []*ast.File
	var paths []string
	_ = filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			n := d.Name()
			if n == ".git" || n == "vendor" || n == "node_modules" || n == ".venv" {
				return filepath.SkipDir
			}
			return nil
		}
		if strings.HasSuffix(p, ".go") && !strings.HasSuffix(p, "_test.go") {
			f, perr := parser.ParseFile(fset, p, nil, 0)
			if perr == nil {
				files = append(files, f)
				paths = append(paths, p)
			}
		}
		return nil
	})
	if len(files) == 0 {
		_ = json.NewEncoder(os.Stdout).Encode([]finding{})
		return
	}
	info := &types.Info{
		Types: make(map[ast.Expr]types.TypeAndValue),
		Defs:  make(map[*ast.Ident]types.Object),
		Uses:  make(map[*ast.Ident]types.Object),
	}
	cfg := types.Config{
		Importer: importer.Default(),
		Error:    func(error) {},
	}
	_, _ = cfg.Check("target", fset, files, info)
	var out []finding
	for _, f := range files {
		ast.Inspect(f, func(n ast.Node) bool {
			if cl, ok := n.(*ast.CompositeLit); ok {
				if tv, exists := info.Types[cl]; exists && tv.Type != nil {
					tname := strings.TrimPrefix(tv.Type.String(), "*")
					if tname == "net/http.Client" {
						hasTimeout := false
						for _, elt := range cl.Elts {
							if kv, ok2 := elt.(*ast.KeyValueExpr); ok2 {
								if id, ok3 := kv.Key.(*ast.Ident); ok3 && id.Name == "Timeout" {
									hasTimeout = true
								}
							}
						}
						if !hasTimeout {
							pos := fset.Position(cl.Pos())
							rel, rerr := filepath.Rel(root, pos.Filename)
							if rerr != nil {
								rel = pos.Filename
							}
							out = append(out, finding{
								RuleID:   "BE_GO_HTTP_CLIENT_NO_TIMEOUT",
								Severity: "error",
								File:     filepath.ToSlash(rel),
								Line:     pos.Line,
								Detail:   "net/http.Client literal without Timeout (go/types)",
								TypeInfo: tv.Type.String(),
							})
						}
					}
				}
			}
			if call, ok := n.(*ast.CallExpr); ok {
				if sel, ok2 := call.Fun.(*ast.SelectorExpr); ok2 {
					mname := sel.Sel.Name
					isSQL := mname == "Query" || mname == "QueryContext" ||
						mname == "Exec" || mname == "ExecContext"
					if isSQL {
						if tv, exists := info.Types[sel.X]; exists && tv.Type != nil {
							tname := strings.TrimPrefix(tv.Type.String(), "*")
							if tname == "database/sql.DB" || tname == "database/sql.Tx" {
								qIdx := 0
								if strings.HasSuffix(mname, "Context") {
									qIdx = 1
								}
								if len(call.Args) > qIdx {
									if _, isLit := call.Args[qIdx].(*ast.BasicLit); !isLit {
										pos := fset.Position(call.Pos())
										rel, rerr := filepath.Rel(root, pos.Filename)
										if rerr != nil {
											rel = pos.Filename
										}
										msg := "non-literal SQL passed to " + tname + "." + mname +
											" (go/types)"
										out = append(out, finding{
											RuleID:   "SEC_APP_INJECTION_SQL_OR_CMD",
											Severity: "error",
											File:     filepath.ToSlash(rel),
											Line:     pos.Line,
											Detail:   msg,
											TypeInfo: tv.Type.String(),
										})
									}
								}
							}
						}
					}
				}
			}
			return true
		})
	}
	if out == nil {
		out = []finding{}
	}
	_ = json.NewEncoder(os.Stdout).Encode(out)
}
'''


def resolve_provider_policy(
    provider: str,
    repo_cfg: dict[str, Any],
    *,
    strict_semantic: bool = False,
) -> str:
    raw_map = repo_cfg.get("semantic_providers")
    if isinstance(raw_map, dict):
        raw_val = str(raw_map.get(provider, "")).strip().lower()
        if raw_val in VALID_POLICIES:
            return raw_val
    if strict_semantic:
        return "block"
    return "skip"


def _ensure_go_types_binary(go_bin: str, *, build_timeout_sec: int = 45) -> Path | None:
    src_hash = hashlib.sha256(_GO_TYPES_INSPECTOR_SRC.encode("utf-8")).hexdigest()[:12]
    ext = ".exe" if os.name == "nt" else ""
    bin_path = Path(tempfile.gettempdir()) / f"dev_skills_gotypes_{src_hash}{ext}"
    if bin_path.is_file():
        return bin_path
    with tempfile.TemporaryDirectory(prefix="dev_skills_gotypes_build_") as tmp:
        helper_fp = Path(tmp) / "inspect.go"
        helper_fp.write_text(_GO_TYPES_INSPECTOR_SRC, encoding="utf-8")
        try:
            proc = subprocess.run(
                [go_bin, "build", "-o", str(bin_path), str(helper_fp)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=build_timeout_sec,
                check=False,
            )
            if proc.returncode == 0 and bin_path.is_file():
                return bin_path
        except (OSError, subprocess.SubprocessError):
            return None
    return None


def run_go_types_provider(root: Path, *, timeout_sec: int = 30) -> dict[str, Any]:
    go_bin = shutil.which("go")
    if not go_bin:
        return {
            "provider": "go_types",
            "status": "MISSING_RUNTIME",
            "findings": [],
            "detail": "go binary not found on PATH",
        }
    go_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", "vendor", "node_modules", ".venv"})
        if p.suffix.lower() == ".go" and not p.name.endswith("_test.go")
    ]
    if not go_files:
        return {
            "provider": "go_types",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no non-test .go files found",
        }
    cached_bin = _ensure_go_types_binary(go_bin)
    with tempfile.TemporaryDirectory(prefix="dev_skills_gotypes_") as tmp:
        if cached_bin is not None:
            cmd = [str(cached_bin), str(root)]
        else:
            helper_fp = Path(tmp) / "inspect.go"
            helper_fp.write_text(_GO_TYPES_INSPECTOR_SRC, encoding="utf-8")
            cmd = [go_bin, "run", str(helper_fp), str(root)]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {
                "provider": "go_types",
                "status": "ERROR",
                "findings": [],
                "detail": str(exc),
            }
        if proc.returncode != 0:
            return {
                "provider": "go_types",
                "status": "ERROR",
                "findings": [],
                "detail": (proc.stderr or proc.stdout or f"exit={proc.returncode}")[:240],
            }
        try:
            raw_items = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError as exc:
            return {
                "provider": "go_types",
                "status": "ERROR",
                "findings": [],
                "detail": f"bad json: {exc}",
            }
        findings: list[dict[str, Any]] = []
        for item in raw_items if isinstance(raw_items, list) else []:
            if not isinstance(item, dict):
                continue
            rel = str(item.get("file") or "")
            ln = int(item.get("line") or 0)
            rid = str(item.get("rule_id") or "BE_GO_HTTP_CLIENT_NO_TIMEOUT")
            tinfo = str(item.get("type_info") or "")
            detail = str(item.get("detail") or "")
            findings.append(
                {
                    "gate": "semantic:go_types",
                    "rule_id": rid,
                    "severity": str(item.get("severity") or "error"),
                    "file": rel,
                    "line": ln,
                    "message": detail,
                    "detail": detail,
                    "trace": [
                        {
                            "role": "type_check",
                            "file": rel,
                            "line": ln,
                            "symbol": tinfo,
                            "detail": detail,
                        }
                    ],
                }
            )
        return {
            "provider": "go_types",
            "status": "PASS" if not findings else "FAIL",
            "findings": findings,
            "scanned_files": len(go_files),
        }


def run_semantic_providers(
    root: Path,
    repo_cfg: dict[str, Any],
    *,
    strict_semantic: bool = False,
) -> dict[str, Any]:
    if os.environ.get("DEV_SKILLS_NO_SEMANTIC") == "1":
        return {
            "status": "SKIPPED_DISABLED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    policy = resolve_provider_policy("go_types", repo_cfg, strict_semantic=strict_semantic)
    if policy == "skip":
        return {
            "status": "SKIPPED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    res = run_go_types_provider(root)
    st = str(res.get("status") or "ERROR")
    failures: list[str] = []
    partial_engines: list[str] = []
    findings: list[dict[str, Any]] = list(res.get("findings") or [])
    if st in {"MISSING_RUNTIME", "ERROR"}:
        if policy == "block":
            failures.append(f"semantic:go_types: {st} ({res.get('detail', '')})")
        elif policy == "partial":
            partial_engines.append(f"semantic:go_types:{st}")
    elif findings:
        failures.append(f"semantic:go_types: {len(findings)} finding(s)")
    return {
        "status": "FAIL" if failures else ("PARTIAL_PASS" if partial_engines else "PASS"),
        "providers": {
            "go_types": {"status": st, "policy": policy, "detail": res.get("detail", "")}
        },
        "findings": findings,
        "failures": failures,
        "partial_engines": partial_engines,
    }


_TSC_LINE_RE = re.compile(r"^(.+?)\((\d+),(\d+)\):\s+error\s+(TS\d+):\s+(.+)$")


def run_ts_compiler_provider(root: Path, *, timeout_sec: int = 20) -> dict[str, Any]:
    ts_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", "node_modules", "dist", "build"})
        if p.suffix.lower() in {".ts", ".tsx"} and not p.name.endswith(".d.ts")
    ]
    if not ts_files:
        return {
            "provider": "ts_compiler",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no .ts/.tsx files found",
        }
    local_tsc = root / "node_modules" / ".bin" / ("tsc.cmd" if os.name == "nt" else "tsc")
    tsc_bin = str(local_tsc) if local_tsc.is_file() else shutil.which("tsc")
    if not tsc_bin:
        return {
            "provider": "ts_compiler",
            "status": "MISSING_RUNTIME",
            "findings": [],
            "detail": "tsc binary not found on PATH or node_modules/.bin",
        }
    cmd = [tsc_bin, "--noEmit", "--pretty", "false"]
    if not (root / "tsconfig.json").is_file():
        cmd.extend(str(p) for p in ts_files[:50])
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"provider": "ts_compiler", "status": "ERROR", "findings": [], "detail": str(exc)}

    findings: list[dict[str, Any]] = []
    for raw_ln in (proc.stdout + "\n" + proc.stderr).splitlines():
        m = _TSC_LINE_RE.match(raw_ln.strip())
        if not m:
            continue
        fpath, ln_s, _, code, msg = m.groups()
        ln = int(ln_s)
        findings.append(
            {
                "gate": "semantic:ts_compiler",
                "rule_id": f"SEMANTIC_{code}",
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
                        "symbol": code,
                        "detail": msg,
                    }
                ],
            }
        )
    return {
        "provider": "ts_compiler",
        "status": "FAIL" if (proc.returncode != 0 and findings) else "PASS",
        "findings": findings,
        "scanned_files": len(ts_files),
    }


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
                    for arg in fn.args.args:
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
            for stmt in ast.walk(fn):
                if isinstance(stmt, ast.Assign):
                    if _node_is_tainted(stmt.value, set(local_taint), text):
                        for tgt in stmt.targets:
                            if isinstance(tgt, ast.Name):
                                local_taint.setdefault(
                                    tgt.id,
                                    [
                                        {
                                            "role": "source",
                                            "file": rel,
                                            "line": stmt.lineno,
                                            "symbol": tgt.id,
                                            "detail": "tainted assignment",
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


def run_all_semantic_providers(
    root: Path,
    repo_cfg: dict[str, Any],
    *,
    strict_semantic: bool = False,
) -> dict[str, Any]:
    if os.environ.get("DEV_SKILLS_NO_SEMANTIC") == "1":
        return {
            "status": "SKIPPED_DISABLED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    runners = (
        ("go_types", run_go_types_provider),
        ("ts_compiler", run_ts_compiler_provider),
        ("py_semantic", run_py_semantic_provider),
    )
    providers_out: dict[str, Any] = {}
    findings: list[dict[str, Any]] = []
    failures: list[str] = []
    partial_engines: list[str] = []

    for pname, fn in runners:
        policy = resolve_provider_policy(pname, repo_cfg, strict_semantic=strict_semantic)
        if policy == "skip":
            continue
        res = fn(root)
        st = str(res.get("status") or "ERROR")
        providers_out[pname] = {"status": st, "policy": policy, "detail": res.get("detail", "")}
        p_findings = list(res.get("findings") or [])
        findings.extend(p_findings)
        if st in {"MISSING_RUNTIME", "ERROR"}:
            if policy == "block":
                failures.append(f"semantic:{pname}: {st} ({res.get('detail', '')})")
            elif policy == "partial":
                partial_engines.append(f"semantic:{pname}:{st}")
        elif p_findings:
            failures.append(f"semantic:{pname}: {len(p_findings)} finding(s)")

    if not providers_out:
        return {
            "status": "SKIPPED",
            "providers": {},
            "findings": [],
            "failures": [],
            "partial_engines": [],
        }
    return {
        "status": "FAIL" if failures else ("PARTIAL_PASS" if partial_engines else "PASS"),
        "providers": providers_out,
        "findings": findings,
        "failures": failures,
        "partial_engines": partial_engines,
    }
