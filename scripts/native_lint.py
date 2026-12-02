from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common  # noqa: E402


@dataclass(frozen=True)
class ToolCheck:
    ecosystem: str
    command: list[str]
    status: str
    exit_code: int | None
    detail: str


SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "target"}


def _default_which(binary: str) -> str | None:
    if sys.platform == "win32":
        for ext in (".cmd", ".exe"):
            if not binary.lower().endswith(ext):
                found = shutil.which(binary + ext)
                if found:
                    return found
    found = shutil.which(binary)
    if found and sys.platform == "win32" and found.lower().endswith(".ps1"):
        for ext in (".cmd", ".exe"):
            cand = Path(found).with_suffix(ext)
            if cand.is_file():
                return str(cand)
    return found


def _default_runner(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    exe = shutil.which(cmd[0]) or cmd[0]
    try:
        return subprocess.run(
            [exe, *cmd[1:]],
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=60,
            check=False,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "timeout after 60s")


def _find_markers(target: Path, pattern: str) -> list[Path]:
    files = [f for f in gate_common.walk_files_pruned(target, SKIP_DIRS) if f.is_file()]
    if pattern.startswith("*"):
        suf = pattern[1:].lower()
        return [f for f in files if f.name.lower().endswith(suf)]
    return [f for f in files if f.name == pattern]


def _resolve_ruff(
    target: Path, which_fn: Callable[[str], str | None]
) -> tuple[str | None, list[str]]:
    for cand in (target / ".venv" / "Scripts" / "ruff.exe", target / ".venv" / "bin" / "ruff"):
        if cand.is_file():
            return str(cand), [str(cand), "check", "--output-format", "concise", "."]
    found = which_fn("ruff")
    if found:
        return "ruff", ["ruff", "check", "--output-format", "concise", "."]
    if which_fn is _default_which:
        sys_ruff = Path(sys.executable).parent / ("ruff.exe" if sys.platform == "win32" else "ruff")
        if sys_ruff.is_file():
            return str(sys_ruff), [str(sys_ruff), "check", "--output-format", "concise", "."]
        if importlib.util.find_spec("ruff") is not None:
            return sys.executable, [
                sys.executable,
                "-m",
                "ruff",
                "check",
                "--output-format",
                "concise",
                ".",
            ]
    return None, ["ruff", "check", "--output-format", "concise", "."]


def detect_ecosystems(
    target: Path, which_fn: Callable[[str], str | None] = _default_which
) -> list[tuple[str, str, list[str], Path]]:
    detected: list[tuple[str, str, list[str], Path]] = []
    py_markers = _find_markers(target, "pyproject.toml") or _find_markers(target, "*.py")
    if py_markers:
        rbin, rcmd = _resolve_ruff(target, which_fn)
        detected.append(("python", rbin or "ruff", rcmd, target))
    ts_markers = _find_markers(target, "tsconfig.json")
    if ts_markers:
        ts_dir = ts_markers[0].parent
        local_tsc = (
            ts_dir / "node_modules" / ".bin" / ("tsc.cmd" if sys.platform == "win32" else "tsc")
        )
        if not local_tsc.is_file():
            local_tsc = (
                target / "node_modules" / ".bin" / ("tsc.cmd" if sys.platform == "win32" else "tsc")
            )
        if local_tsc.is_file():
            detected.append(("typescript", str(local_tsc), [str(local_tsc), "--noEmit"], ts_dir))
        else:
            detected.append(("typescript", "tsc", ["tsc", "--noEmit"], ts_dir))
    else:
        pkg_markers = _find_markers(target, "package.json")
        if pkg_markers:
            js_dir = pkg_markers[0].parent
            local_es = (
                js_dir
                / "node_modules"
                / ".bin"
                / ("eslint.cmd" if sys.platform == "win32" else "eslint")
            )
            if local_es.is_file():
                detected.append(("javascript", str(local_es), [str(local_es), "."], js_dir))
            elif which_fn("eslint"):
                detected.append(("javascript", "eslint", ["eslint", "."], js_dir))
            else:
                js_files = _find_markers(js_dir, "*.js") + _find_markers(js_dir, "*.mjs")
                if js_files:
                    detected.append(
                        ("javascript", "node", ["node", "--check", str(js_files[0])], js_dir)
                    )
    go_markers = _find_markers(target, "go.mod")
    if go_markers:
        detected.append(("go", "go", ["go", "vet", "./..."], go_markers[0].parent))
    rs_markers = _find_markers(target, "Cargo.toml")
    if rs_markers:
        detected.append(
            ("rust", "cargo", ["cargo", "clippy", "--message-format=short"], rs_markers[0].parent)
        )
    return detected


def run_native_lint(
    target: Path,
    which_fn: Callable[[str], str | None] = _default_which,
    runner_fn: Callable[[list[str], Path], subprocess.CompletedProcess[str]] = _default_runner,
) -> dict[str, Any]:
    target = target.resolve()
    if not target.is_dir():
        return {
            "status": "ERROR",
            "passed": False,
            "target": target.as_posix(),
            "checks": [],
            "reason": f"Target directory not found: {target}",
        }

    ecosystems = detect_ecosystems(target, which_fn=which_fn)
    if not ecosystems:
        return {
            "status": "UNKNOWN",
            "passed": None,
            "target": target.as_posix(),
            "checks": [],
            "reason": "No supported Python/TypeScript/Go/Rust project markers found.",
        }

    checks: list[ToolCheck] = []
    any_fail = False
    any_skipped = False
    for eco, binary, cmd, workdir in ecosystems:
        if not Path(binary).is_file() and which_fn(binary) is None:
            any_skipped = True
            checks.append(
                ToolCheck(
                    eco,
                    cmd,
                    "SKIPPED_MISSING_RUNTIME",
                    None,
                    f"Binary '{binary}' not found on PATH",
                )
            )
            continue
        proc = runner_fn(cmd, workdir)
        if proc.returncode == 0:
            checks.append(ToolCheck(eco, cmd, "PASS", 0, "clean"))
        elif proc.returncode == 127:
            any_skipped = True
            checks.append(
                ToolCheck(
                    eco,
                    cmd,
                    "SKIPPED_MISSING_RUNTIME",
                    127,
                    (proc.stderr or "").strip() or f"Binary '{binary}' unavailable",
                )
            )
        else:
            any_fail = True
            snippet = (proc.stdout or proc.stderr or "").strip().splitlines()[:5]
            checks.append(
                ToolCheck(
                    eco,
                    cmd,
                    "FAIL",
                    proc.returncode,
                    " | ".join(snippet) if snippet else f"exit={proc.returncode}",
                )
            )

    if any_fail:
        status = "FAIL"
        passed: bool | None = False
    elif any_skipped:
        status = "SKIPPED_MISSING_RUNTIME"
        passed = None
    else:
        status = "PASS"
        passed = True

    return {
        "status": status,
        "passed": passed,
        "target": target.as_posix(),
        "checks": [asdict(c) for c in checks],
        "reason": "",
    }


def run_self_test() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / "go.mod").write_text("module example.com/demo\ngo 1.22\n", encoding="utf-8")
        rep_skip = run_native_lint(base, which_fn=lambda _b: None)
        (base / "app.py").write_text("x = 1\n", encoding="utf-8")
        rep_ok = run_native_lint(
            base,
            which_fn=lambda b: "/usr/bin/" + b if b == "ruff" else None,
            runner_fn=lambda _c, _d: subprocess.CompletedProcess(_c, 0, "", ""),
        )
        ok = (
            rep_skip["status"] == "SKIPPED_MISSING_RUNTIME"
            and rep_ok["status"] == "SKIPPED_MISSING_RUNTIME"
            and any(c["status"] == "PASS" for c in rep_ok["checks"])
        )
        print("[PASS] native_lint self-test OK" if ok else "[FAIL] native_lint self-test failed")
        return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="native_lint",
        description="Unified multi-language native linter aggregator.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="Detect ecosystems and run available native linters.")
    chk.add_argument("target", nargs="?", default=".", help="Project root directory.")
    chk.add_argument("--format", choices=["text", "json"], default="text")
    chk.add_argument(
        "--require-runtime",
        action="store_true",
        help="Exit 3 when a detected ecosystem linter binary is missing.",
    )
    sub.add_parser("self-test", help="Run embedded native_lint aggregator tests.")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    if args.command == "check":
        rep = run_native_lint(Path(args.target))
        if args.format == "json":
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            print(f"[{rep['status']}] native lint ({len(rep['checks'])} ecosystem(s))")
            for chk in rep["checks"]:
                print(f"  - {chk['ecosystem']}: {chk['status']} ({chk['detail']})")
        if rep["status"] == "ERROR":
            return 2
        if rep["status"] in {"SKIPPED_MISSING_RUNTIME", "UNKNOWN"}:
            return 3 if args.require_runtime else 0
        if rep["status"] == "FAIL":
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
