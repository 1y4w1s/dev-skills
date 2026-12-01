from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ToolCheck:
    ecosystem: str
    command: list[str]
    status: str
    exit_code: int | None
    detail: str


SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "target"}


def _default_which(binary: str) -> str | None:
    return shutil.which(binary)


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
            check=False,
        )
    except OSError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


def _has_marker(target: Path, pattern: str) -> bool:
    if (target / pattern).is_file():
        return True
    for p in target.rglob(pattern):
        if p.is_file() and not (set(p.relative_to(target).parts[:-1]) & SKIP_DIRS):
            return True
    return False


def detect_ecosystems(target: Path) -> list[tuple[str, str, list[str]]]:
    detected: list[tuple[str, str, list[str]]] = []
    if _has_marker(target, "pyproject.toml") or _has_marker(target, "*.py"):
        detected.append(("python", "ruff", ["ruff", "check", "--output-format", "concise", "."]))
    if _has_marker(target, "tsconfig.json"):
        local_tsc = target / "node_modules" / ".bin" / (
            "tsc.cmd" if sys.platform == "win32" else "tsc"
        )
        if local_tsc.is_file():
            detected.append(("typescript", str(local_tsc), [str(local_tsc), "--noEmit"]))
        else:
            detected.append(("typescript", "tsc", ["tsc", "--noEmit"]))
    if _has_marker(target, "go.mod"):
        detected.append(("go", "go", ["go", "vet", "./..."]))
    if _has_marker(target, "Cargo.toml"):
        detected.append(("rust", "cargo", ["cargo", "clippy", "--message-format=short"]))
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

    ecosystems = detect_ecosystems(target)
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
    for eco, binary, cmd in ecosystems:
        if which_fn(binary) is None:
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
        proc = runner_fn(cmd, target)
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
