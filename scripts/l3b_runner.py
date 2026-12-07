from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common  # noqa: E402

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
PG_ONLY_RE = re.compile(
    r"\b(?:CONCURRENTLY|LOCK_TIMEOUT|JSONB|SERIAL|BIGSERIAL|PARTITION\s+OF|DO\s+\$\$)\b", re.I
)


@dataclass(frozen=True)
class EngineResult:
    engine: str
    domain: str
    status: str
    exit_code: int | None
    detail: str


def _default_which(binary: str) -> str | None:
    if sys.platform == "win32":
        for ext in (".exe", ".cmd"):
            found = shutil.which(binary + ext)
            if found:
                return found
    return shutil.which(binary)


def _default_runner(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    exe = _default_which(cmd[0]) or cmd[0]
    try:
        return subprocess.run(
            [exe, *cmd[1:]],
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=90,
            check=False,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "timeout after 90s")


def _collect_targets(target: Path) -> dict[str, list[Path]]:
    files = (
        [target]
        if target.is_file()
        else [f for f in gate_common.walk_files_pruned(target, SKIP_DIRS) if f.is_file()]
    )
    sql_files = [f for f in files if f.suffix.lower() == ".sql"]
    dockerfiles = [
        f
        for f in files
        if f.name.lower() == "dockerfile"
        or f.name.lower().startswith("dockerfile.")
        or f.name.lower().endswith(".dockerfile")
    ]
    workflows = [
        f
        for f in files
        if "/.github/workflows/" in ("/" + f.as_posix().lower())
        and f.suffix.lower() in {".yml", ".yaml"}
    ]
    code_files = [
        f
        for f in files
        if f.suffix.lower() in {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}
    ]
    ts_configs = [f for f in files if f.name == "tsconfig.json"]
    go_mods = [f for f in files if f.name == "go.mod"]
    cargo_tomls = [f for f in files if f.name == "Cargo.toml"]
    return {
        "sql": sql_files,
        "docker": dockerfiles,
        "workflows": workflows,
        "code": code_files,
        "ts": ts_configs,
        "go": go_mods,
        "rust": cargo_tomls,
    }


_SQLITE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _seed_sqlite_probe_rows(conn: sqlite3.Connection) -> int:
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    ]
    seeded = 0
    for tbl in tables:
        if not _SQLITE_IDENT_RE.fullmatch(tbl):
            continue
        cols = conn.execute(
            "SELECT cid, name, type, pk FROM pragma_table_info(?)", (tbl,)
        ).fetchall()
        if not cols:
            continue
        col_names: list[str] = []
        literals: list[str] = []
        for _cid, name, ctype, pk in cols:
            if not _SQLITE_IDENT_RE.fullmatch(name):
                continue
            t_up = (ctype or "").upper()
            if pk and "INT" in t_up:
                continue
            col_names.append('"' + name + '"')
            if "INT" in t_up:
                literals.append("1")
            elif any(k in t_up for k in ("REAL", "FLOA", "DOUB", "NUM", "DEC")):
                literals.append("1.5")
            elif "BLOB" in t_up:
                literals.append("X'78'")
            else:
                literals.append("'probe'")
        stmt = (
            f'INSERT OR IGNORE INTO "{tbl}" DEFAULT VALUES;'
            if not col_names
            else f'INSERT OR IGNORE INTO "{tbl}" ({", ".join(col_names)}) '
            f'VALUES ({", ".join(literals)});'
        )
        try:
            conn.executescript(stmt)
            seeded += 1
        except sqlite3.Error:
            pass
    conn.commit()
    return seeded


def probe_sqlite_migrations(target: Path) -> EngineResult:
    mig_dir = target / "migrations" if target.is_dir() else target.parent
    sqls = sorted(mig_dir.glob("*.sql")) if mig_dir.is_dir() else []
    if not sqls:
        return EngineResult(
            "sqlite_migration_replay", "storage", "NOT_APPLICABLE", 0, "no migrations/*.sql found"
        )
    for sp in sqls:
        raw = sp.read_text(encoding="utf-8-sig", errors="replace")
        if PG_ONLY_RE.search(raw):
            return EngineResult(
                "sqlite_migration_replay",
                "storage",
                "SKIPPED_POSTGRES_DIALECT",
                None,
                f"postgres-specific SQL in {sp.name}",
            )
    conn = sqlite3.connect(":memory:")
    try:
        seeded = 0
        if len(sqls) >= 2:
            for sp in sqls[:-1]:
                conn.executescript(sp.read_text(encoding="utf-8-sig"))
            seeded = _seed_sqlite_probe_rows(conn)
            conn.executescript(sqls[-1].read_text(encoding="utf-8-sig"))
        else:
            for sp in sqls:
                conn.executescript(sp.read_text(encoding="utf-8-sig"))
        chk = conn.execute("PRAGMA integrity_check").fetchone()
        if not chk or chk[0] != "ok":
            return EngineResult(
                "sqlite_migration_replay", "storage", "FAIL", 1, f"integrity_check={chk}"
            )
        msg = (
            f"replayed {len(sqls)} migration(s) cleanly (with {seeded} seeded upgrade row(s))"
            if len(sqls) >= 2
            else f"replayed {len(sqls)} migration(s) cleanly"
        )
        return EngineResult("sqlite_migration_replay", "storage", "PASS", 0, msg)
    except sqlite3.Error as exc:
        return EngineResult("sqlite_migration_replay", "storage", "FAIL", 1, str(exc)[:160])
    finally:
        conn.close()


def probe_postgres_migrations(
    target: Path,
    *,
    pg_url: str | None = None,
    which_fn: Callable[[str], str | None] = _default_which,
    runner_fn: Callable[[list[str], Path], subprocess.CompletedProcess[str]] = _default_runner,
) -> EngineResult:
    mig_dir = target / "migrations" if target.is_dir() else target.parent
    sqls = sorted(mig_dir.glob("*.sql")) if mig_dir.is_dir() else []
    if not sqls:
        return EngineResult(
            "postgres_migration_replay", "storage", "NOT_APPLICABLE", 0, "no migrations/*.sql found"
        )
    has_pg_sql = any(
        PG_ONLY_RE.search(sp.read_text(encoding="utf-8-sig", errors="replace")) for sp in sqls
    )
    raw_url = pg_url if pg_url is not None else os.environ.get("DEV_SKILLS_PG_URL", "")
    resolved_url = raw_url.strip()
    if not has_pg_sql and not resolved_url:
        return EngineResult(
            "postgres_migration_replay", "storage", "NOT_APPLICABLE", 0, "no postgres SQL dialect"
        )
    if not resolved_url:
        return EngineResult(
            "postgres_migration_replay",
            "storage",
            "SKIPPED_MISSING_RUNTIME",
            None,
            "DEV_SKILLS_PG_URL not set for postgres migrations",
        )
    if which_fn("psql") is None:
        return EngineResult(
            "postgres_migration_replay",
            "storage",
            "SKIPPED_MISSING_RUNTIME",
            None,
            "psql binary not found on PATH",
        )
    cwd = target if target.is_dir() else target.parent
    for sp in sqls:
        proc = runner_fn(
            [
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "--single-transaction",
                "-d",
                resolved_url,
                "-f",
                str(sp),
            ],
            cwd,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:160]
            return EngineResult(
                "postgres_migration_replay", "storage", "FAIL", proc.returncode, detail or sp.name
            )
    return EngineResult(
        "postgres_migration_replay",
        "storage",
        "PASS",
        0,
        f"replayed {len(sqls)} postgres migration(s) cleanly",
    )


def probe_http_endpoint(url: str, expected_status: int = 200) -> EngineResult:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return EngineResult(
            "http_probe", "release", "ERROR", 2, "URL must start with http:// or https://"
        )
    if parsed.hostname == "169.254.169.254":
        return EngineResult("http_probe", "release", "ERROR", 2, "metadata IP blocked")
    path_q = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
    conn_cls = (
        http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    )
    conn = conn_cls(parsed.hostname, parsed.port, timeout=5)
    try:
        conn.request("GET", path_q)
        resp = conn.getresponse()
        code = resp.status
    except (http.client.HTTPException, TimeoutError, OSError) as exc:
        return EngineResult("http_probe", "release", "FAIL", 1, str(exc)[:140])
    finally:
        conn.close()
    ok = code == expected_status
    return EngineResult(
        "http_probe",
        "release",
        "PASS" if ok else "FAIL",
        0 if ok else 1,
        f"{url} -> HTTP {code} (expected {expected_status})",
    )


def run_l3b(
    target: Path,
    *,
    require_runtime: bool = False,
    allow_skipped: bool = False,
    readyz_url: str | None = None,
    expect_readyz_status: int = 200,
    mutation: bool = False,
    pg_url: str | None = None,
    which_fn: Callable[[str], str | None] = _default_which,
    runner_fn: Callable[[list[str], Path], subprocess.CompletedProcess[str]] = _default_runner,
) -> dict[str, Any]:
    root = target.resolve()
    if not root.exists():
        return {"status": "ERROR", "passed": False, "results": [], "reason": "target not found"}
    buckets = _collect_targets(root)
    specs: list[tuple[str, str, list[str]]] = []
    results: list[EngineResult] = []
    if buckets["code"]:
        rules_fp = Path(__file__).resolve().parent.parent / "rules" / "semgrep.yml"
        if rules_fp.is_file():
            specs.append(
                (
                    "semgrep",
                    "security/backend",
                    ["semgrep", "scan", "--config", str(rules_fp), "--error", "--quiet", str(root)],
                )
            )
        else:
            results.append(
                EngineResult(
                    "semgrep",
                    "security/backend",
                    "SKIPPED_MISSING_RUNTIME",
                    None,
                    f"rules file missing: {rules_fp}",
                )
            )
    if buckets["sql"]:
        specs.append(("squawk", "storage", ["squawk", *[str(p) for p in buckets["sql"]]]))
    if buckets["workflows"]:
        wf_dir = str(root / ".github" / "workflows") if root.is_dir() else str(root)
        specs.append(("zizmor", "security/release", ["zizmor", wf_dir]))
        specs.append(("actionlint", "release", ["actionlint"]))
    if buckets["docker"]:
        specs.append(("hadolint", "release", ["hadolint", *[str(p) for p in buckets["docker"]]]))
    if buckets["ts"]:
        specs.append(("tsc", "frontend/backend", ["tsc", "--noEmit"]))
    if buckets["go"]:
        specs.append(("golangci-lint", "backend/go", ["golangci-lint", "run"]))
    if buckets["rust"]:
        specs.append(
            ("cargo", "backend/rust", ["cargo", "clippy", "--all-targets", "--", "-D", "warnings"])
        )
    if mutation:
        if any(f.suffix.lower() == ".py" for f in buckets["code"]):
            specs.append(("mutmut", "testing", ["mutmut", "run"]))
        if any(f.suffix.lower() in {".ts", ".tsx", ".js", ".jsx"} for f in buckets["code"]):
            specs.append(("stryker", "testing", ["stryker", "run"]))

    _install_hints = {
        "semgrep": "pip install semgrep (Linux/WSL/CI; not native on Windows)",
        "zizmor": "pip install zizmor / cargo install zizmor",
        "actionlint": "winget / brew / go install actionlint",
        "squawk": "npm i -g squawk-cli / cargo install squawk",
        "hadolint": "scoop / brew install hadolint",
    }
    for eng, dom, cmd in specs:
        resolved_bin = None
        if eng in {"tsc", "eslint", "stryker"}:
            local_name = f"{eng}.cmd" if os.name == "nt" else eng
            bin_dir = (root if root.is_dir() else root.parent) / "node_modules" / ".bin"
            local_cand = bin_dir / local_name
            if local_cand.is_file():
                resolved_bin = str(local_cand)
        if resolved_bin is None:
            resolved_bin = which_fn(eng)
        if resolved_bin is None:
            hint = _install_hints.get(eng)
            msg = f"{eng} binary not found on PATH"
            if hint:
                msg += f" ({hint})"
            results.append(
                EngineResult(
                    eng, dom, "SKIPPED_MISSING_RUNTIME", None, msg
                )
            )
            continue
        run_cmd = [resolved_bin, *cmd[1:]]
        proc = runner_fn(run_cmd, root if root.is_dir() else root.parent)
        out = (proc.stdout or proc.stderr or "").strip()[:240]
        st = "PASS" if proc.returncode == 0 else "FAIL"
        results.append(EngineResult(eng, dom, st, proc.returncode, out or st))

    mig_res = probe_sqlite_migrations(root)
    if mig_res.status != "NOT_APPLICABLE":
        results.append(mig_res)
    pg_res = probe_postgres_migrations(
        root, pg_url=pg_url, which_fn=which_fn, runner_fn=runner_fn
    )
    if pg_res.status != "NOT_APPLICABLE":
        results.append(pg_res)
    if readyz_url:
        results.append(probe_http_endpoint(readyz_url, expected_status=expect_readyz_status))

    has_fail = any(r.status in {"FAIL", "ERROR"} for r in results)
    has_skip = any(r.status == "SKIPPED_MISSING_RUNTIME" for r in results)
    if has_fail:
        status, passed = "FAIL", False
    elif has_skip and (require_runtime or not allow_skipped):
        status, passed = "SKIPPED_MISSING_RUNTIME", False
    elif has_skip:
        status, passed = "PARTIAL_PASS", True
    else:
        status, passed = "PASS", True
    return {"status": status, "passed": passed, "results": [asdict(r) for r in results]}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="l3b_runner", description="Tier 1 L3b pro engine adapters and runtime sandbox probes."
    )
    sub = p.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check")
    chk.add_argument("target", type=Path, nargs="?", default=Path("."))
    chk.add_argument("--require-runtime", action="store_true")
    chk.add_argument("--allow-skipped", action="store_true")
    chk.add_argument("--readyz-url", default=None)
    chk.add_argument("--expect-readyz-status", type=int, default=200)
    chk.add_argument("--mutation", action="store_true")
    chk.add_argument("--pg-url", default=None)
    chk.add_argument("--format", choices=["text", "json"], default="text")
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    rep = run_l3b(
        args.target,
        require_runtime=args.require_runtime,
        allow_skipped=args.allow_skipped,
        readyz_url=args.readyz_url,
        expect_readyz_status=args.expect_readyz_status,
        mutation=args.mutation,
        pg_url=args.pg_url,
    )
    if args.format == "json":
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"[{rep['status']}] l3b_runner ({len(rep['results'])} check(s))")
        for r in rep["results"]:
            print(f"  - {r['engine']} ({r['domain']}): {r['status']} - {r['detail']}")
    if rep["status"] == "ERROR":
        return 2
    if rep["status"] == "SKIPPED_MISSING_RUNTIME":
        return 3
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
