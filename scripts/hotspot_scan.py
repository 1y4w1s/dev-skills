from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import be_gate  # noqa: E402
import gate_common  # noqa: E402

SKIP_DIRS = be_gate.SKIP_DIRS | {
    "tests",
    "test",
    "__tests__",
    "tmp",
    "backups",
    "benchmark_results",
    "uploads",
}
CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx"}
JS_IMPORT_RE = re.compile(
    r"""\b(?:import\s+[^;]*?\s+from\s+|export\s+(?:\*|\{[^}]*\})\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]"""
)
ENTRY_STEMS = {"main", "app", "index", "__init__", "__main__", "cli", "server", "desktop_core"}


def _max_brace_nesting(text: str) -> int:
    depth = 0
    peak = 0
    for ch in text:
        if ch == "{":
            depth += 1
            if depth > peak:
                peak = depth
        elif ch == "}":
            depth = max(0, depth - 1)
    return peak


def _analyze_python_file(path: Path, text: str) -> tuple[int, int, set[str]]:
    try:
        tree = gate_common.parse_python_ast(text, path.name)
    except SyntaxError:
        return 0, 0, set()
    max_fn = 0
    max_nest = 0
    refs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            span = (node.end_lineno or node.lineno) - node.lineno + 1
            if span > max_fn:
                max_fn = span
            nest = be_gate._max_control_nesting(node.body)
            if nest > max_nest:
                max_nest = nest
        elif isinstance(node, ast.Import):
            for alias in node.names:
                refs.add(alias.name.split(".")[-1])
        elif isinstance(node, ast.ImportFrom) and node.module:
            refs.add(node.module.split(".")[-1])
            for alias in node.names:
                if alias.name != "*":
                    refs.add(alias.name)
    return max_fn, max_nest, refs


def _analyze_js_file(text: str) -> tuple[int, int, set[str]]:
    refs: set[str] = set()
    for m in JS_IMPORT_RE.finditer(text):
        stem = Path(m.group(1)).stem
        if stem and stem not in {"index", ""}:
            refs.add(stem)
    max_nest = _max_brace_nesting(text)
    return 0, min(max_nest, 20), refs


def scan_hotspots(
    target: Path,
    top: int = 15,
    exclude_paths: tuple[str, ...] = (),
) -> dict[str, Any]:
    target = target.resolve()
    if not target.exists():
        return {"status": "ERROR", "scanned_files": 0, "hotspots": [], "zero_fan_in": []}

    files = (
        [target]
        if target.is_file()
        else [
            p
            for p in gate_common.walk_files_pruned(target, SKIP_DIRS)
            if p.is_file()
            and p.suffix.lower() in CODE_EXTS
            and not any(
                p.relative_to(target).as_posix().startswith(ex.strip("/"))
                for ex in exclude_paths
                if ex.strip("/")
            )
        ]
    )

    records: list[dict[str, Any]] = []
    all_refs: dict[str, int] = {}
    for fp in files:
        rel = fp.name if target.is_file() else fp.relative_to(target).as_posix()
        try:
            text = fp.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        lines = len(text.splitlines())
        if fp.suffix.lower() == ".py":
            max_fn, max_nest, refs = _analyze_python_file(fp, text)
        else:
            max_fn, max_nest, refs = _analyze_js_file(text)
        stem = fp.stem
        for r in refs:
            if r != stem:
                all_refs[r] = all_refs.get(r, 0) + 1
        records.append(
            {
                "file": rel,
                "stem": stem,
                "lines": lines,
                "max_fn_lines": max_fn,
                "max_nesting": max_nest,
            }
        )

    for rec in records:
        fan_in = all_refs.get(rec["stem"], 0)
        rec["fan_in"] = fan_in
        effective_span = (
            0.5 * rec["lines"] + 1.5 * rec["max_fn_lines"]
            if rec["max_fn_lines"] > 0
            else float(rec["lines"])
        )
        rec["score"] = round(
            effective_span * (1.0 + 0.4 * fan_in) * (1.0 + 0.25 * rec["max_nesting"]),
            1,
        )

    hotspots = sorted(records, key=lambda r: (-r["score"], -r["lines"], r["file"]))[:top]
    zero_fan_in = [
        {"file": r["file"], "lines": r["lines"]}
        for r in sorted(records, key=lambda x: (-x["lines"], x["file"]))
        if r["fan_in"] == 0 and r["lines"] >= 20 and r["stem"] not in ENTRY_STEMS
    ][:top]
    return {
        "status": "PASS",
        "scanned_files": len(records),
        "hotspots": hotspots,
        "zero_fan_in": zero_fan_in,
    }


def run_self_test() -> int:
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        (base / "core.py").write_text(
            "def big(a, b):\n    if a:\n        if b:\n            return 1\n    return 0\n"
            + ("x = 1\n" * 30),
            encoding="utf-8",
        )
        (base / "monolith.py").write_text(
            "def giant(a, b, c):\n"
            "    if a:\n        if b:\n            if c:\n                return 1\n"
            + ("    x = 1\n" * 40)
            + "    return 0\n",
            encoding="utf-8",
        )
        (base / "cohesive.py").write_text(
            "\n".join(f"def helper_{i}(x):\n    return x + {i}\n" for i in range(18)),
            encoding="utf-8",
        )
        (base / "caller.py").write_text("from core import big\n", encoding="utf-8")
        (base / "orphan.py").write_text(
            "def unused():\n    return 1\n" + ("y = 2\n" * 20), encoding="utf-8"
        )
        rep = scan_hotspots(base, top=6)
        by_file = {h["file"]: h["score"] for h in rep["hotspots"]}
        ok = (
            rep["status"] == "PASS"
            and rep["hotspots"][0]["fan_in"] in {0, 1}
            and any(h["file"] == "core.py" and h["fan_in"] == 1 for h in rep["hotspots"])
            and by_file.get("monolith.py", 0) > by_file.get("cohesive.py", 0)
            and any(z["file"] == "orphan.py" for z in rep["zero_fan_in"])
        )
        print("[PASS] hotspot_scan self-test OK" if ok else "[FAIL] hotspot_scan self-test failed")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hotspot_scan", description="Rank refactoring hotspots.")
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check")
    chk.add_argument("target", type=Path, nargs="?", default=Path("."))
    chk.add_argument("--top", type=int, default=15)
    chk.add_argument("--exclude", action="append", default=[])
    chk.add_argument("--format", choices=["text", "json"], default="text")
    sub.add_parser("self-test")
    args = parser.parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    rep = scan_hotspots(args.target, top=args.top, exclude_paths=tuple(args.exclude))
    if args.format == "json":
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(f"[{rep['status']}] hotspot_scan ({rep['scanned_files']} file(s))")
        for h in rep["hotspots"]:
            print(
                f"  - {h['file']} | score={h['score']} | lines={h['lines']} | "
                f"fan_in={h['fan_in']} | max_fn={h['max_fn_lines']} | nest={h['max_nesting']}"
            )
    return 0 if rep["status"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
