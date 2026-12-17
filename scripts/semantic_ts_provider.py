from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gate_common  # noqa: E402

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


_TS_FN_DEF_RE = re.compile(
    r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)[^{;\n]*\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\(([^)]*)\)(?:\s*:\s*[^=\n]+)?\s*=>\s*\{"
)
_TS_ROUTE_RE = re.compile(
    r"(?:app|router)\.(?:get|post|put|patch|delete)\s*\([^,]+,\s*(?:async\s+)?\(([^)]*)\)\s*=>\s*\{"
)
_TS_TAINT_SRC_RE = re.compile(
    r"\b(?:req\.(?:query|params|body|headers)|request\.(?:query|params|body|headers)|searchParams\.get|URLSearchParams)\b"
)
_TS_ASSIGN_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*([^;\n]+)")
_TS_CALL_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(([^()\n]*)\)")
_TS_SINK_RE = re.compile(
    r"(?:\.(?:query|execute|raw)\s*\(([^()\n]+)\)|\b(?:exec|execSync|eval)\s*\(([^()\n]+)\))"
)


def _extract_braced_block(text: str, open_brace_idx: int) -> tuple[str, int]:
    depth = 0
    in_sq = False
    in_dq = False
    in_bt = False
    i = open_brace_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and (in_sq or in_dq or in_bt):
            i += 2
            continue
        if not (in_dq or in_bt) and ch == "'":
            in_sq = not in_sq
        elif not (in_sq or in_bt) and ch == '"':
            in_dq = not in_dq
        elif not (in_sq or in_dq) and ch == "`":
            in_bt = not in_bt
        elif not (in_sq or in_dq or in_bt):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[open_brace_idx : i + 1], i + 1
        i += 1
    return text[open_brace_idx:], n


def _ts_expr_uses_tainted(expr: str, tainted: set[str]) -> str | None:
    if _TS_TAINT_SRC_RE.search(expr):
        return "req"
    for var in tainted:
        if re.search(rf"\b{re.escape(var)}\b", expr):
            return var
    return None


def _scan_ts_interprocedural_taint(
    root: Path, ts_files: list[Path], *, max_hops: int = 4
) -> list[dict[str, Any]]:
    fn_defs: dict[str, list[tuple[str, str, list[str], str, int]]] = {}
    route_blocks: list[tuple[str, list[str], str, int]] = []
    for fp in ts_files:
        text, enc_err = gate_common.read_source_safely(fp)
        if text is None or enc_err:
            continue
        rel = fp.relative_to(root).as_posix()
        for m in _TS_FN_DEF_RE.finditer(text):
            fname = m.group(1) or m.group(3) or ""
            raw_params = m.group(2) if m.group(1) else (m.group(4) or "")
            params = [
                p.split(":")[0].split("=")[0].strip() for p in raw_params.split(",") if p.strip()
            ]
            body, _ = _extract_braced_block(text, m.end() - 1)
            ln = text[: m.start()].count("\n") + 1
            if fname:
                fn_defs.setdefault(fname, []).append((rel, fname, params, body, ln))
        for m in _TS_ROUTE_RE.finditer(text):
            params = [
                p.split(":")[0].split("=")[0].strip() for p in m.group(1).split(",") if p.strip()
            ]
            body, _ = _extract_braced_block(text, m.end() - 1)
            ln = text[: m.start()].count("\n") + 1
            route_blocks.append((rel, params, body, ln))

    tainted_params: dict[tuple[str, str, int], dict[str, list[dict[str, Any]]]] = {}

    def _seed_block(
        rel: str,
        block_name: str,
        base_line: int,
        body: str,
        init_taint: dict[str, list[dict[str, Any]]],
    ) -> None:
        local_taint = dict(init_taint)
        for am in _TS_ASSIGN_RE.finditer(body):
            lhs, rhs = am.group(1), am.group(2)
            ln = base_line + body[: am.start()].count("\n")
            if _ts_expr_uses_tainted(rhs, set(local_taint)) is not None and lhs not in local_taint:
                local_taint[lhs] = [
                    {
                        "role": "source",
                        "file": rel,
                        "line": ln,
                        "symbol": lhs,
                        "detail": f"tainted assignment in {block_name}",
                    }
                ]
        for cm in _TS_CALL_RE.finditer(body):
            cname, raw_args = cm.group(1), cm.group(2)
            if cname not in fn_defs:
                continue
            args = [a.strip() for a in raw_args.split(",") if a.strip()]
            ln = base_line + body[: cm.start()].count("\n")
            for idx, arg in enumerate(args):
                if _ts_expr_uses_tainted(arg, set(local_taint)) is not None:
                    for c_rel, c_name, c_params, _c_body, c_ln in fn_defs[cname]:
                        if idx < len(c_params):
                            p_name = c_params[idx]
                            ckey = (c_rel, c_name, c_ln)
                            bucket = tainted_params.setdefault(ckey, {})
                            if p_name not in bucket:
                                bucket[p_name] = [
                                    {
                                        "role": "source",
                                        "file": rel,
                                        "line": ln,
                                        "symbol": cname,
                                        "detail": f"tainted arg passed to {cname}({p_name})",
                                    }
                                ]

    for rel, params, body, ln in route_blocks:
        init: dict[str, list[dict[str, Any]]] = {}
        if params:
            init[params[0]] = [
                {
                    "role": "source",
                    "file": rel,
                    "line": ln,
                    "symbol": params[0],
                    "detail": f"route handler request '{params[0]}'",
                }
            ]
        _seed_block(rel, "route_handler", ln, body, init)
    for fname, defs in fn_defs.items():
        for rel, _fn, _params, body, ln in defs:
            _seed_block(rel, fname, ln, body, {})

    for _hop in range(max_hops):
        changed = False
        for _fname, defs in fn_defs.items():
            for rel, fn, _params, body, ln in defs:
                fkey = (rel, fn, ln)
                seed = dict(tainted_params.get(fkey) or {})
                if not seed:
                    continue
                for am in _TS_ASSIGN_RE.finditer(body):
                    lhs, rhs = am.group(1), am.group(2)
                    hit = _ts_expr_uses_tainted(rhs, set(seed))
                    if hit is not None and lhs not in seed:
                        aln = ln + body[: am.start()].count("\n")
                        base_tr = seed.get(hit) or next(iter(seed.values()))
                        seed[lhs] = base_tr + [
                            {
                                "role": "propagator",
                                "file": rel,
                                "line": aln,
                                "symbol": lhs,
                                "detail": f"assigned from tainted param in {fn}",
                            }
                        ]
                for cm in _TS_CALL_RE.finditer(body):
                    cname, raw_args = cm.group(1), cm.group(2)
                    if cname not in fn_defs:
                        continue
                    args = [a.strip() for a in raw_args.split(",") if a.strip()]
                    cln = ln + body[: cm.start()].count("\n")
                    for idx, arg in enumerate(args):
                        hit = _ts_expr_uses_tainted(arg, set(seed))
                        if hit is not None:
                            base_tr = seed.get(hit) or next(iter(seed.values()))
                            for c_rel, c_name, c_params, _c_body, c_ln in fn_defs[cname]:
                                if idx < len(c_params):
                                    p_name = c_params[idx]
                                    ckey = (c_rel, c_name, c_ln)
                                    bucket = tainted_params.setdefault(ckey, {})
                                    if p_name not in bucket:
                                        bucket[p_name] = base_tr + [
                                            {
                                                "role": "propagator",
                                                "file": rel,
                                                "line": cln,
                                                "symbol": cname,
                                                "detail": f"forwarded to {cname}({p_name})",
                                            }
                                        ]
                                        changed = True
        if not changed:
            break

    findings: list[dict[str, Any]] = []
    seen_sinks: set[tuple[str, int]] = set()
    for _fname, defs in fn_defs.items():
        for rel, fn, _params, body, ln in defs:
            fkey = (rel, fn, ln)
            seed = dict(tainted_params.get(fkey) or {})
            if not seed:
                continue
            for am in _TS_ASSIGN_RE.finditer(body):
                lhs, rhs = am.group(1), am.group(2)
                hit = _ts_expr_uses_tainted(rhs, set(seed))
                if hit is not None and lhs not in seed:
                    seed[lhs] = seed.get(hit) or next(iter(seed.values()))
            for sm in _TS_SINK_RE.finditer(body):
                arg_expr = sm.group(1) or sm.group(2) or ""
                hit = _ts_expr_uses_tainted(arg_expr, set(seed))
                if hit is not None:
                    sln = ln + body[: sm.start()].count("\n")
                    if (rel, sln) in seen_sinks:
                        continue
                    seen_sinks.add((rel, sln))
                    sink_sym = sm.group(0).split("(", 1)[0].strip().lstrip(".")
                    trace = list(seed.get(hit) or next(iter(seed.values()))) + [
                        {
                            "role": "sink",
                            "file": rel,
                            "line": sln,
                            "symbol": sink_sym,
                            "detail": f"tainted argument reaches {sink_sym}()",
                        }
                    ]
                    findings.append(
                        {
                            "gate": "semantic:ts_semantic",
                            "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                            "severity": "error",
                            "file": rel,
                            "line": sln,
                            "message": (
                                f"Inter-procedural TS/JS taint ({len(trace) - 1} hops) "
                                f"reaches {sink_sym}() in {fn}()"
                            ),
                            "detail": f"Inter-procedural TS/JS taint reaches {sink_sym}()",
                            "trace": trace,
                        }
                    )
    return findings


def run_ts_semantic_provider(
    root: Path, *, timeout_sec: int = 20, require_tsc: bool = False
) -> dict[str, Any]:
    js_ts_files = [
        p
        for p in gate_common.walk_files_pruned(root, {".git", "node_modules", "dist", "build"})
        if p.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs"}
        and not p.name.endswith(".d.ts")
    ]
    if not js_ts_files:
        return {
            "provider": "ts_semantic",
            "status": "NOT_APPLICABLE",
            "findings": [],
            "detail": "no .ts/.tsx/.js/.jsx files found",
        }
    findings = _scan_ts_interprocedural_taint(root, js_ts_files)
    if require_tsc:
        tsc_rep = run_ts_compiler_provider(root, timeout_sec=timeout_sec)
        if tsc_rep.get("status") == "MISSING_RUNTIME":
            return tsc_rep
        findings = list(tsc_rep.get("findings") or []) + findings
    return {
        "provider": "ts_semantic",
        "engine": "ts_heuristic_4hop",
        "status": "FAIL" if findings else "PASS",
        "findings": findings,
        "scanned_files": len(js_ts_files),
    }
