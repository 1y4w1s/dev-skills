from __future__ import annotations

import ast
import copy
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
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
_MYSQL_ONLY_RE = re.compile(
    r"\b(?:AUTO_INCREMENT|TINYINT|LONGTEXT|MEDIUMTEXT)\b"
    r"|\bCHARACTER\s+SET\b|\bENGINE\s*=|\bON\s+UPDATE\s+CURRENT_TIMESTAMP\b"
    r"|\bDATETIME\s*\(\s*\d+\s*\)|`[^`]+`",
    re.I,
)
_ALEMBIC_SUBDIRS = (
    "alembic/versions",
    "migrations/versions",
    "backend/alembic/versions",
    "backend/app/alembic/versions",
    "app/alembic/versions",
)
_PG_INVALID_RE = re.compile(
    r"\b(?:AUTOINCREMENT|WITHOUT\s+ROWID|PRAGMA|STRICT)\b"
    r"|\bINSERT\s+OR\s+(?:IGNORE|REPLACE|ABORT|FAIL|ROLLBACK)\b"
    r"|\bCREATE\s+VIRTUAL\s+TABLE\b"
    r"|\bdatetime\s*\(\s*[\x27\x22]now[\x27\x22]",
    re.I,
)
_LIVENESS_RE = re.compile(r"/(?:health/live|livez|healthz/live)\b")
_READYZ_ROUTE_RE = re.compile(r"/(?:readyz|ready|health/ready|healthz)\b")
_BUILTIN_ONLY_CALLS = {"str", "int", "float", "bool", "len", "dict", "list", "set", "tuple", "repr"}
_COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"
)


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
            [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *test_files],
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
    with tempfile.TemporaryDirectory() as sandbox_tmp:
        sb_root = Path(sandbox_tmp) / "repo"
        shutil.copytree(root, sb_root, ignore=_COPY_IGNORE)
        for fp in py_targets:
            rel_fp = fp.relative_to(root) if fp.is_relative_to(root) else Path(fp.name)
            sb_fp = sb_root / rel_fp
            tests = _find_tests(sb_root, sb_fp)
            if not tests or not sb_fp.is_file():
                continue
            orig = sb_fp.read_text(encoding="utf-8")
            try:
                tree = ast.parse(orig, filename=sb_fp.name)
            except SyntaxError:
                continue
            mutants = _collect_mutants(tree, max_mutants - (killed + survived))
            if not mutants:
                continue
            base_rc, base_msg = _run_pytest(sb_root, tests, timeout_s)
            if base_rc != 0:
                return {
                    "status": "FAIL", "killed": 0, "survived": 0, "total": 0,
                    "details": [f"baseline_failed({fp.name}): {base_msg}"],
                }
            rel = rel_fp.as_posix()
            for lineno, desc, mut_tree in mutants:
                sb_fp.write_text(ast.unparse(mut_tree) + "\n", encoding="utf-8")
                rc, _ = _run_pytest(sb_root, tests, timeout_s)
                if rc == 0:
                    survived += 1
                    details.append(f"MUTATION_SURVIVED@{rel}:{lineno} ({desc})")
                else:
                    killed += 1
            sb_fp.write_text(orig, encoding="utf-8")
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
    prisma_dir = root / "prisma" / "migrations"
    if prisma_dir.is_dir():
        pfiles = sorted(p for p in prisma_dir.glob("*/migration.sql") if p.is_file())
        if pfiles:
            return pfiles
    return []


def _check_alembic_migrations(root: Path) -> list[str]:
    bad: list[str] = []
    for sub in _ALEMBIC_SUBDIRS:
        d = root / sub
        if not d.is_dir():
            continue
        for fp in sorted(p for p in d.glob("*.py") if p.is_file() and p.name != "__init__.py"):
            rel = fp.relative_to(root).as_posix()
            try:
                tree = ast.parse(fp.read_text(encoding="utf-8"), filename=fp.name)
            except (OSError, SyntaxError) as exc:
                bad.append(f"DB_ALEMBIC_SYNTAX_ERROR@{rel}: {exc}")
                continue
            fns = {
                n.name: n
                for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            if "upgrade" not in fns:
                bad.append(f"DB_ALEMBIC_MISSING_UPGRADE@{rel}")
            dg = fns.get("downgrade")
            if dg is None:
                bad.append(f"DB_ALEMBIC_MISSING_DOWNGRADE@{rel}")
            else:
                non_trivial = [
                    st
                    for st in dg.body
                    if not isinstance(st, ast.Pass)
                    and not (
                        isinstance(st, ast.Expr)
                        and isinstance(st.value, ast.Constant)
                        and (st.value.value is Ellipsis or isinstance(st.value.value, str))
                    )
                ]
                if not non_trivial:
                    bad.append(f"DB_ALEMBIC_EMPTY_DOWNGRADE@{rel}:{dg.lineno}")
    return bad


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


def _run_pg_dsn_replay(dsn: str, sql_files: list[Path]) -> dict[str, Any] | None:
    schema = f"devskills_r_{uuid.uuid4().hex[:8]}"
    psql_bin = shutil.which("psql")
    if psql_bin:
        try:
            setup = f"CREATE SCHEMA {schema}; SET search_path TO {schema};"
            for sf in sql_files:
                payload = setup + "\n" + sf.read_text(encoding="utf-8")
                res = subprocess.run(
                    [psql_bin, dsn, "-v", "ON_ERROR_STOP=1"],
                    input=payload, text=True, capture_output=True, timeout=15.0, check=False,
                )
                if res.returncode != 0:
                    err = (res.stderr or res.stdout).strip()[:180]
                    return {"status": "FAIL", "applied": 0, "reason": f"{sf.name}: {err}"}
                setup = f"SET search_path TO {schema};"
            return {"status": "PASS", "applied": len(sql_files), "engine": "postgres-dsn"}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"status": "FAIL", "applied": 0, "reason": str(exc)}
        finally:
            subprocess.run(
                [psql_bin, dsn, "-c", f"DROP SCHEMA IF EXISTS {schema} CASCADE;"],
                capture_output=True, timeout=5.0, check=False,
            )
    return None

def run_pg_migration_replay(
    repo_root: Path,
    *,
    require_runtime: bool = False,
    sqlite_fallback: bool = True,
    pg_dsn: str | None = None,
) -> dict[str, Any]:
    root = repo_root.resolve()
    sql_files = _find_sql_migrations(root)
    alembic_errs = _check_alembic_migrations(root)
    if alembic_errs:
        return {"status": "FAIL", "applied": 0, "reason": "; ".join(alembic_errs[:3])}
    alembic_cnt = sum(
        len([p for p in (root / s).glob("*.py") if p.is_file() and p.name != "__init__.py"])
        for s in _ALEMBIC_SUBDIRS
        if (root / s).is_dir()
    )
    if not sql_files:
        if alembic_cnt > 0:
            return {"status": "PASS", "applied": alembic_cnt, "engine": "alembic-ast"}
        return {"status": "N/A", "applied": 0, "reason": "no sql migrations"}
    blob = "\n".join(sf.read_text(encoding="utf-8") for sf in sql_files)
    out_chars: list[str] = []
    i = 0
    n = len(blob)
    depth = 0
    in_sq = False
    in_sq_esc = False
    in_dq = False
    dollar_tag = ""
    quote_start = -1
    quoted_spans: list[tuple[int, int]] = []
    dollar_re = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")
    while i < n:
        ch = blob[i]
        nxt = blob[i + 1] if i + 1 < n else ""
        if in_sq:
            out_chars.append(ch)
            if in_sq_esc and ch == "\\" and nxt:
                out_chars.append(nxt)
                i += 2
                continue
            if ch == "'":
                if nxt == "'":
                    out_chars.append(nxt)
                    i += 2
                    continue
                in_sq = False
                in_sq_esc = False
                quoted_spans.append((quote_start, len(out_chars) - 1))
            i += 1
            continue
        if in_dq:
            out_chars.append(ch)
            if ch == '"':
                if nxt == '"':
                    out_chars.append(nxt)
                    i += 2
                    continue
                in_dq = False
                quoted_spans.append((quote_start, len(out_chars) - 1))
            i += 1
            continue
        if dollar_tag:
            if blob.startswith(dollar_tag, i):
                out_chars.extend(dollar_tag)
                i += len(dollar_tag)
                dollar_tag = ""
                quoted_spans.append((quote_start, len(out_chars) - 1))
                continue
            out_chars.append(ch)
            i += 1
            continue
        if depth > 0:
            if ch == "/" and nxt == "*":
                depth += 1
                i += 2
                continue
            if ch == "*" and nxt == "/":
                depth -= 1
                if depth == 0:
                    out_chars.append(" ")
                i += 2
                continue
            i += 1
            continue
        if ch == "/" and nxt == "*":
            depth = 1
            i += 2
            continue
        if ch == "-" and nxt == "-":
            nl = blob.find("\n", i + 2)
            out_chars.append(" ")
            if nl == -1:
                break
            i = nl
            continue
        if ch in {"E", "e"} and nxt == "'":
            in_sq = True
            in_sq_esc = True
            quote_start = len(out_chars) + 1
            out_chars.append(ch)
            out_chars.append(nxt)
            i += 2
            continue
        if ch == "$":
            dm = dollar_re.match(blob, i)
            if dm:
                dollar_tag = dm.group(0)
                quote_start = len(out_chars)
                out_chars.extend(dollar_tag)
                i = dm.end()
                continue
        if ch == "'":
            in_sq = True
            in_sq_esc = False
            quote_start = len(out_chars)
        elif ch == '"':
            in_dq = True
            quote_start = len(out_chars)
        out_chars.append(ch)
        i += 1
    sql_no_comments = "".join(out_chars)
    m_bad = next(
        (
            m
            for m in _PG_INVALID_RE.finditer(sql_no_comments)
            if not any(s < m.start() < e for s, e in quoted_spans)
        ),
        None,
    )
    if m_bad:
        return {
            "status": "FAIL",
            "applied": 0,
            "reason": f"PostgreSQL-invalid SQLite syntax: {m_bad.group(0)}",
        }
    dsn = (pg_dsn if pg_dsn is not None else os.environ.get("DEV_SKILLS_PG_DSN", "")).strip()
    if dsn:
        dsn_res = _run_pg_dsn_replay(dsn, sql_files)
        if dsn_res is not None:
            return dsn_res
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
    if (
        sqlite_fallback
        and not require_runtime
        and not _PG_ONLY_RE.search(blob)
        and not _MYSQL_ONLY_RE.search(blob)
    ):
        conn = sqlite3.connect(":memory:")
        try:
            conn.executescript(blob)
            return {"status": "PASS", "applied": len(sql_files), "engine": "sqlite3-dialect"}
        except sqlite3.Error as exc:
            return {"status": "FAIL", "applied": 0, "reason": str(exc)}
        finally:
            conn.close()
    st = "FAIL" if require_runtime else "SKIPPED_MISSING_RUNTIME"
    return {"status": st, "applied": 0, "reason": "docker postgres image unavailable"}


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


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
    ready_seen = 0
    for fp in cands:
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=fp.name)
        except (OSError, SyntaxError):
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decs = " ".join(ast.dump(d) for d in fn.decorator_list)
            if _LIVENESS_RE.search(decs) or not _READYZ_ROUTE_RE.search(decs):
                continue
            ready_seen += 1
            dec_set = set(fn.decorator_list)
            has_real_dep = any(
                isinstance(n, ast.Await)
                or (isinstance(n, ast.Call) and _call_name(n) not in _BUILTIN_ONLY_CALLS)
                for n in ast.walk(fn) if n not in dec_set
            )
            if not has_real_dep:
                rel = fp.relative_to(root).as_posix()
                bad.append(f"READYZ_STATIC_OK_FALSE_INSTRUMENT@{rel}:{fn.lineno}")
    if ready_seen == 0:
        return {"status": "N/A", "checked": len(cands), "details": []}
    if bad:
        return {"status": "FAIL", "checked": len(cands), "details": bad}
    return {"status": "PASS", "checked": len(cands), "details": []}


def run_readyz_asgi_fault_probe(
    asgi_app: Any,
    *,
    path: str = "/readyz",
    dep_overrides: dict[Any, Any] | None = None,
) -> dict[str, Any]:
    try:
        from fastapi.testclient import TestClient
    except ImportError:
        return {
            "status": "SKIPPED_MISSING_RUNTIME",
            "status_code": None,
            "detail": "fastapi.testclient/httpx unavailable",
        }
    overrides = getattr(asgi_app, "dependency_overrides", None)
    saved: dict[Any, Any] = {}
    missing_keys: list[Any] = []
    if dep_overrides and isinstance(overrides, dict):
        for k, v in dep_overrides.items():
            if k in overrides:
                saved[k] = overrides[k]
            else:
                missing_keys.append(k)
            overrides[k] = v
    try:
        client = TestClient(asgi_app, raise_server_exceptions=False)
        resp = client.get(path)
        if resp.status_code >= 500:
            return {
                "status": "PASS",
                "status_code": resp.status_code,
                "detail": f"broken dependency surfaced HTTP {resp.status_code}",
            }
        return {
            "status": "FAIL",
            "status_code": resp.status_code,
            "detail": (
                f"READYZ_FALSE_200_ON_FAULT: {path} returned HTTP {resp.status_code} "
                "under broken dependency"
            ),
        }
    finally:
        if dep_overrides and isinstance(overrides, dict):
            for k in missing_keys:
                overrides.pop(k, None)
            for k, v in saved.items():
                overrides[k] = v


_PUBLIC_ALLOWLIST_DEFAULT = frozenset(
    {"/health", "/healthz", "/livez", "/readyz", "/docs", "/redoc", "/openapi.json"}
)

_ISOLATED_ASGI_WORKER = r"""
import importlib
import json
import os
import re
import sys
from pathlib import Path

repo_root = Path(sys.argv[1]).resolve()
app_spec = sys.argv[2]
fe_paths = json.loads(sys.argv[3])
scripts_dir = sys.argv[4]

sys.path.insert(0, str(repo_root))
if scripts_dir not in sys.path:
    sys.path.insert(0, scripts_dir)

import heavy_sandbox

mod_name, _, attr_name = app_spec.partition(":")
attr_name = attr_name or "app"
mod = importlib.import_module(mod_name)
asgi_app = getattr(mod, attr_name)

bola_paths = []
has_readyz = False
for route in getattr(asgi_app, "routes", []):
    rpath = str(getattr(route, "path", "") or "")
    methods = set(getattr(route, "methods", None) or ())
    if rpath == "/readyz" and "GET" in methods:
        has_readyz = True
    if (
        "GET" in methods
        and "{" in rpath
        and rpath not in heavy_sandbox._PUBLIC_ALLOWLIST_DEFAULT
        and not rpath.startswith(("/docs", "/redoc", "/openapi"))
    ):
        bola_paths.append(re.sub(r"\{[^}]+\}", "1", rpath))

out = {"probes": {}, "failures": []}
if has_readyz:
    rdy_asgi = heavy_sandbox.run_readyz_asgi_fault_probe(asgi_app)
    out["probes"]["readyz_asgi"] = rdy_asgi
    if rdy_asgi.get("status") == "FAIL":
        out["failures"].append(str(rdy_asgi.get("detail") or "readyz_asgi failed"))

if bola_paths:
    bola_rep = heavy_sandbox.run_bola_asgi_probe(asgi_app, target_paths=bola_paths[:10])
    out["probes"]["bola_asgi"] = bola_rep
    if bola_rep.get("status") == "FAIL":
        out["failures"].extend(bola_rep.get("failures", []))

if fe_paths:
    contract_rep = heavy_sandbox.run_openapi_contract_probe(asgi_app, fe_paths[:20])
    out["probes"]["openapi_contract"] = contract_rep
    if contract_rep.get("status") == "FAIL":
        out["failures"].extend(contract_rep.get("failures", []))

print(json.dumps(out, ensure_ascii=False))
"""


def _collect_frontend_api_paths(repo_root: Path) -> list[str]:
    skip_dirs = {
        ".git", ".venv", "venv", "node_modules", "__pycache__",
        "tests", "test", "examples", "fixtures",
    }
    fe_paths: list[str] = []
    fe_re = re.compile(r"""(?:fetch|axios\.\w+)\s*\(\s*[\x27\x22`](/api/[^?\s\x27\x22`]+)""")
    for dirpath, dirnames, filenames in os.walk(repo_root, topdown=True):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fname in filenames:
            if Path(fname).suffix.lower() not in {".ts", ".tsx", ".js", ".jsx"}:
                continue
            try:
                ftxt = (Path(dirpath) / fname).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for m in fe_re.finditer(ftxt):
                p = m.group(1)
                if p not in fe_paths:
                    fe_paths.append(p)
    return fe_paths[:20]


def _sanitized_probe_env() -> dict[str, str]:
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE")
    env = {k: v for k, v in os.environ.items() if k in keep}
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_asgi_probes_isolated(
    repo_root: Path,
    asgi_app_spec: str,
    *,
    timeout_sec: int = 60,
) -> dict[str, Any]:
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$", asgi_app_spec):
        return {
            "probes": {},
            "failures": [f"ASGI_SPEC_INVALID: expected module:attr, got {asgi_app_spec!r}"],
        }
    fe_paths = _collect_frontend_api_paths(repo_root)
    scripts_dir = str(Path(__file__).resolve().parent)
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                _ISOLATED_ASGI_WORKER,
                str(repo_root),
                asgi_app_spec,
                json.dumps(fe_paths),
                scripts_dir,
            ],
            cwd=str(repo_root),
            env=_sanitized_probe_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"probes": {}, "failures": [f"ASGI_PROBE_TIMEOUT after {timeout_sec}s"]}
    except OSError as exc:
        return {"probes": {}, "failures": [f"ASGI_PROBE_ERROR: {exc}"]}
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:240]
        return {"probes": {}, "failures": [f"ASGI_PROBE_FAILED: {err}"]}
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        return {"probes": {}, "failures": [f"ASGI_PROBE_BAD_JSON: {exc}"]}
    return data if isinstance(data, dict) else {"probes": {}, "failures": []}


def run_heavy_sandbox(
    repo_root: Path,
    changed_files: list[str] | list[Path] | None = None,
    *,
    require_runtime: bool = False,
    max_mutants: int = 6,
    asgi_app_spec: str | None = None,
) -> dict[str, Any]:
    root = repo_root.resolve()
    ch_paths = [Path(x) for x in (changed_files or [])]
    mut = run_diff_mutation_probe(root, ch_paths, max_mutants=max_mutants)
    pg = run_pg_migration_replay(root, require_runtime=require_runtime)
    rdy = run_readyz_fault_probe(root)
    probes: dict[str, Any] = {"mutation": mut, "pg_migration": pg, "readyz_fault": rdy}
    failures: list[str] = []
    if mut["status"] == "FAIL":
        failures.extend(mut.get("details", []) or ["mutation probe failed"])
    if pg["status"] == "FAIL":
        failures.append(f"pg_migration: {pg.get('reason', 'failed')}")
    elif require_runtime and pg["status"] == "SKIPPED_MISSING_RUNTIME":
        failures.append("pg_migration: SKIPPED_MISSING_RUNTIME")
    if rdy["status"] == "FAIL":
        failures.extend(rdy.get("details", []) or ["readyz probe failed"])

    if asgi_app_spec:
        iso = _run_asgi_probes_isolated(root, asgi_app_spec)
        probes.update(iso.get("probes") or {})
        failures.extend(iso.get("failures") or [])

    ran_any = any(p["status"] in {"PASS", "FAIL"} for p in probes.values())
    if not failures and not ran_any:
        return {
            "status": "SKIPPED",
            "passed": False,
            "probes": probes,
            "failures": ["heavy_sandbox: all probes SKIPPED/N/A (zero verification ran)"],
        }
    return {
        "status": "FAIL" if failures else "PASS",
        "passed": not failures,
        "probes": probes,
        "failures": failures,
    }


def run_bola_asgi_probe(
    asgi_app: Any,
    *,
    target_paths: list[str],
    low_priv_headers: dict[str, str] | None = None,
    auth_headers: dict[str, str] | None = None,
    public_paths: set[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    try:
        from fastapi.testclient import TestClient
    except ImportError:
        return {
            "status": "SKIPPED_MISSING_RUNTIME",
            "checked": 0,
            "failures": [],
        }
    allow = _PUBLIC_ALLOWLIST_DEFAULT | set(public_paths)
    client = TestClient(asgi_app, raise_server_exceptions=False)
    failures: list[str] = []
    checked = 0
    for path in target_paths:
        if path in allow:
            continue
        checked += 1
        resp = client.get(path, headers=low_priv_headers or {})
        if resp.status_code == 404 and auth_headers:
            auth_resp = client.get(path, headers=auth_headers)
            if auth_resp.status_code == 404:
                continue
        if resp.status_code not in {401, 403}:
            failures.append(f"BOLA_AUTHZ_BYPASS: {path} returned HTTP {resp.status_code}")
    return {
        "status": "FAIL" if failures else "PASS",
        "checked": checked,
        "failures": failures,
    }


def run_openapi_contract_probe(
    asgi_app: Any,
    frontend_api_paths: list[str],
) -> dict[str, Any]:
    if not hasattr(asgi_app, "openapi"):
        return {
            "status": "SKIPPED_MISSING_RUNTIME",
            "checked": 0,
            "failures": [],
        }
    schema = asgi_app.openapi()
    raw_paths = set((schema.get("paths") or {}).keys())
    be_patterns = [
        re.compile("^" + re.sub(r"\\\{[^}]+\\\}", r"[^/]+", re.escape(p.rstrip("/") or "/")) + "$")
        for p in raw_paths
    ]
    failures: list[str] = []
    for fe_path in frontend_api_paths:
        norm_fe = re.sub(r"\{[^}]+\}|:[A-Za-z_][A-Za-z0-9_]*", "PARAM", fe_path.rstrip("/") or "/")
        if not any(pat.match(norm_fe) for pat in be_patterns):
            failures.append(f"CONTRACT_OPENAPI_PATH_MISMATCH: {fe_path} not in OpenAPI paths")
    return {
        "status": "FAIL" if failures else "PASS",
        "checked": len(frontend_api_paths),
        "failures": failures,
    }
