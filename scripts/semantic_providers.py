from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gate_common  # noqa: E402
from semantic_go_inspector import _GO_TYPES_INSPECTOR_SRC  # noqa: E402
from semantic_py_provider import (  # noqa: E402, F401
    _node_is_tainted,
    _scan_py_interprocedural_taint,
    _scan_py_symtable_closure_taint,
    run_py_semantic_provider,
)
from semantic_ts_provider import (  # noqa: E402, F401
    _TSC_LINE_RE,
    _extract_braced_block,
    _scan_ts_interprocedural_taint,
    _ts_expr_uses_tainted,
    run_ts_compiler_provider,
    run_ts_semantic_provider,
)

VALID_POLICIES = frozenset({"block", "partial", "skip"})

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
            raw_trace = item.get("trace")
            trace_list = (
                [dict(st) for st in raw_trace if isinstance(st, dict)]
                if isinstance(raw_trace, list) and raw_trace
                else [
                    {
                        "role": "type_check",
                        "file": rel,
                        "line": ln,
                        "symbol": tinfo,
                        "detail": detail,
                    }
                ]
            )
            findings.append(
                {
                    "gate": "semantic:go_types",
                    "rule_id": rid,
                    "severity": str(item.get("severity") or "error"),
                    "file": rel,
                    "line": ln,
                    "message": detail,
                    "detail": detail,
                    "trace": trace_list,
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
    return run_all_semantic_providers(root, repo_cfg, strict_semantic=strict_semantic)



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
        ("ts_semantic", run_ts_semantic_provider),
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
