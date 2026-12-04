from __future__ import annotations

import ast
import copy
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

_CMP_SWAP = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE,
    ast.GtE: ast.Lt,
    ast.Gt: ast.LtE,
    ast.LtE: ast.Gt,
}
_BIN_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add}
_PG_ONLY_RE = re.compile(r"\b(?:SERIAL|BIGSERIAL|JSONB|TIMESTAMPTZ|BYTEA)\b", re.I)
_READYZ_ROUTE_RE = re.compile(r"/(?:readyz|healthz|ready|health)\b")


def _is_test_path(p: Path) -> bool:
    parts = {pt.lower() for pt in p.parts}
    return (
        bool(parts & {"tests", "test", "__tests__"})
        or p.name.startswith("test_")
        or p.name.endswith("_test.py")
    )


def _find_tests(root: Path, fp: Path) -> list[str]:
    cands = [
        root / "tests" / f"test_{fp.stem}.py",
        root / "test" / f"test_{fp.stem}.py",
        fp.parent / f"test_{fp.stem}.py",
    ]
    return [str(c) for c in cands if c.is_file()]


def _collect_mutants(tree: ast.AST, limit: int) -> list[tuple[int, str, ast.AST]]:
    out: list[tuple[int, str, ast.AST]] = []
    for idx, node in enumerate(ast.walk(tree)):
        if len(out) >= limit:
            break
        if isinstance(node, ast.Compare) and node.ops and type(node.ops[0]) in _CMP_SWAP:
            mt = copy.deepcopy(tree)
            tgt = list(ast.walk(mt))[idx]
            old_op = type(tgt.ops[0]).__name__
            new_cls = _CMP_SWAP[type(tgt.ops[0])]
            tgt.ops[0] = new_cls()
            out.append((getattr(node, "lineno", 1), f"{old_op}->{new_cls.__name__}", mt))
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN_SWAP:
            mt = copy.deepcopy(tree)
            tgt = list(ast.walk(mt))[idx]
            old_op = type(tgt.op).__name__
            new_cls = _BIN_SWAP[type(tgt.op)]
            tgt.op = new_cls()
            out.append((getattr(node, "lineno", 1), f"{old_op}->{new_cls.__name__}", mt))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            mt = copy.deepcopy(tree)
            tgt = list(ast.walk(mt))[idx]
            tgt.value = not node.value
            out.append((getattr(node, "lineno", 1), f"{node.value}->{not node.value}", mt))
    return out


def _run_pytest(root: Path, test_files: list[str], timeout_s: float) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *test_files],
            cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={
                **os.environ,
                "PYTHONPATH": str(root) + os.pathsep + os.environ.get("PYTHONPATH", ""),
            },
            timeout=timeout_s, check=False,
        )
        return proc.returncode, (proc.stdout or proc.stderr or "").strip()[:200]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, str(exc)


def run_diff_mutation_probe(
    repo_root: Path,
    changed_files: list[Path],
    *,
    max_mutants: int = 6,
    timeout_s: float = 10.0,
 ) -> dict[str, Any]:
    root = repo_root.resolve()
    py_targets = [
        (fp if fp.is_absolute() else (root / fp)).resolve()
        for fp in changed_files
    ]
    py_targets = [
        fp for fp in py_targets
        if fp.is_file() and fp.suffix.lower() == ".py" and not _is_test_path(fp)
    ]
    if not py_targets:
        return {"status": "SKIPPED", "killed": 0, "survived": 0, "total": 0, "details": []}
    killed = 0
    survived = 0
    details: list[str] = []
    for fp in py_targets:
        tests = _find_tests(root, fp)
        if not tests:
            continue
        orig = fp.read_text(encoding="utf-8")
        try:
            tree = ast.parse(orig, filename=fp.name)
        except SyntaxError:
            continue
        mutants = _collect_mutants(tree, max_mutants - (killed + survived))
        if not mutants:
            continue
        base_rc, base_msg = _run_pytest(root, tests, timeout_s)
        if base_rc != 0:
            return {
                "status": "FAIL", "killed": 0, "survived": 0, "total": 0,
                "details": [f"baseline_failed({fp.name}): {base_msg}"],
            }
        rel = fp.relative_to(root).as_posix() if fp.is_relative_to(root) else fp.name
        try:
            for lineno, desc, mut_tree in mutants:
                fp.write_text(ast.unparse(mut_tree) + "\n", encoding="utf-8")
                rc, _ = _run_pytest(root, tests, timeout_s)
                if rc == 0:
                    survived += 1
                    details.append(f"MUTATION_SURVIVED@{rel}:{lineno} ({desc})")
                else:
                    killed += 1
        finally:
            fp.write_text(orig, encoding="utf-8")
        if killed + survived >= max_mutants:
            break
    total = killed + survived
    if total == 0:
        return {"status": "SKIPPED", "killed": 0, "survived": 0, "total": 0, "details": []}
    status = "FAIL" if survived > 0 else "PASS"
    return {
        "status": status, "killed": killed, "survived": survived,
        "total": total, "details": details,
    }


def _find_sql_migrations(root: Path) -> list[Path]:
    for sub in ("migrations", "db/migrations", "sql/migrations"):
        d = root / sub
        if d.is_dir():
            files = sorted(p for p in d.glob("*.sql") if p.is_file())
            if files:
                return files
    return []


def _local_pg_image() -> str:
    for img in ("postgres:16-alpine", "postgres:16", "postgres:alpine"):
        try:
            p = subprocess.run(
                ["docker", "images", "-q", img],
                capture_output=True, text=True, timeout=3.0, check=False,
            )
            if p.returncode == 0 and p.stdout.strip():
                return img
        except (OSError, subprocess.TimeoutExpired):
            return ""
    return ""


def run_pg_migration_replay(
    repo_root: Path,
    *,
    require_runtime: bool = False,
    sqlite_fallback: bool = True,
 ) -> dict[str, Any]:
    root = repo_root.resolve()
    sql_files = _find_sql_migrations(root)
    if not sql_files:
        return {"status": "N/A", "applied": 0, "reason": "no sql migrations"}
    img = _local_pg_image()
    if img:
        cname = f"devskills_pg_{uuid.uuid4().hex[:8]}"
        try:
            up = subprocess.run(
                ["docker", "run", "--rm", "-d", "--name", cname,
                 "-e", "POSTGRES_PASSWORD=dev", "-e", "POSTGRES_DB=rehearsal", img],
                capture_output=True, text=True, timeout=8.0, check=False,
            )
            if up.returncode == 0:
                ready = False
                for _ in range(16):
                    chk = subprocess.run(
                        ["docker", "exec", cname, "pg_isready", "-U", "postgres"],
                        capture_output=True, timeout=2.0, check=False,
                    )
                    if chk.returncode == 0:
                        ready = True
                        break
                    time.sleep(0.5)
                if ready:
                    for sf in sql_files:
                        res = subprocess.run(
                            ["docker", "exec", "-i", cname, "psql", "-U", "postgres",
                             "-d", "rehearsal", "-v", "ON_ERROR_STOP=1"],
                            input=sf.read_text(encoding="utf-8"), text=True,
                            capture_output=True, timeout=8.0, check=False,
                        )
                        if res.returncode != 0:
                            err = (res.stderr or res.stdout).strip()[:180]
                            return {"status": "FAIL", "applied": 0, "reason": f"{sf.name}: {err}"}
                    return {"status": "PASS", "applied": len(sql_files), "engine": img}
        except (OSError, subprocess.TimeoutExpired) as exc:
            if require_runtime:
                return {"status": "FAIL", "applied": 0, "reason": str(exc)}
        finally:
            subprocess.run(["docker", "rm", "-f", cname], capture_output=True, check=False)
    if sqlite_fallback:
        blob = "\n".join(sf.read_text(encoding="utf-8") for sf in sql_files)
        if not _PG_ONLY_RE.search(blob):
            conn = sqlite3.connect(":memory:")
            try:
                conn.executescript(blob)
                return {"status": "PASS", "applied": len(sql_files), "engine": "sqlite3"}
            except sqlite3.Error as exc:
                return {"status": "FAIL", "applied": 0, "reason": str(exc)}
            finally:
                conn.close()
    st = "FAIL" if require_runtime else "SKIPPED_MISSING_RUNTIME"
    return {"status": st, "applied": 0, "reason": "docker postgres image unavailable"}


def run_readyz_fault_probe(repo_root: Path) -> dict[str, Any]:
    root = repo_root.resolve()
    cands = [
        p for p in root.rglob("*.py")
        if p.is_file() and not _is_test_path(p)
        and ("health" in p.stem.lower() or "ready" in p.stem.lower())
    ]
    if not cands:
        return {"status": "N/A", "checked": 0, "details": []}
    bad: list[str] = []
    for fp in cands:
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=fp.name)
        except (OSError, SyntaxError):
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decs = " ".join(ast.dump(d) for d in fn.decorator_list)
            if not _READYZ_ROUTE_RE.search(decs):
                continue
            has_call = any(
                isinstance(n, (ast.Call, ast.Await))
                for n in ast.walk(fn) if n not in fn.decorator_list
            )
            if not has_call:
                rel = fp.relative_to(root).as_posix()
                bad.append(f"READYZ_STATIC_OK_FALSE_INSTRUMENT@{rel}:{fn.lineno}")
    if bad:
        return {"status": "FAIL", "checked": len(cands), "details": bad}
    return {"status": "PASS", "checked": len(cands), "details": []}


def run_heavy_sandbox(
    repo_root: Path,
    changed_files: list[str] | list[Path] | None = None,
    *,
    require_runtime: bool = False,
    max_mutants: int = 6,
 ) -> dict[str, Any]:
    root = repo_root.resolve()
    ch_paths = [Path(x) for x in (changed_files or [])]
    mut = run_diff_mutation_probe(root, ch_paths, max_mutants=max_mutants)
    pg = run_pg_migration_replay(root, require_runtime=require_runtime)
    rdy = run_readyz_fault_probe(root)
    failures: list[str] = []
    if mut["status"] == "FAIL":
        failures.extend(mut.get("details", []) or ["mutation probe failed"])
    if pg["status"] == "FAIL":
        failures.append(f"pg_migration: {pg.get('reason', 'failed')}")
    elif require_runtime and pg["status"] == "SKIPPED_MISSING_RUNTIME":
        failures.append("pg_migration: SKIPPED_MISSING_RUNTIME")
    if rdy["status"] == "FAIL":
        failures.extend(rdy.get("details", []) or ["readyz probe failed"])
    return {
        "status": "FAIL" if failures else "PASS",
        "passed": not failures,
        "probes": {"mutation": mut, "pg_migration": pg, "readyz_fault": rdy},
        "failures": failures,
    }

