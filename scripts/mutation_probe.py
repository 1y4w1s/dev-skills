from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
}


@dataclass(frozen=True)
class MutantResult:
    file: str
    line: int
    description: str
    status: str


@dataclass(frozen=True)
class MutationReport:
    status: str
    passed: bool
    total_mutants: int
    killed: int
    survived: int
    mutation_score: float
    surviving_mutants: list[MutantResult]
    detail: str


JS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}
BRACE_LANG_EXTS = JS_EXTS | {".go", ".rs", ".java"}


def _is_test_py(rel: Path) -> bool:
    parts = {p.lower() for p in rel.parts[:-1]}
    if parts & {"tests", "test", "__tests__"}:
        return True
    name = rel.name.lower()
    return (
        name.startswith("test_")
        or name.endswith(
            (
                "_test.py",
                ".test.js",
                ".test.ts",
                ".spec.js",
                ".spec.ts",
                "_test.go",
                "_test.rs",
                "test.java",
                "tests.java",
                "it.java",
            )
        )
        or name == "conftest.py"
    )


def _collect_js_mutants(src_path: Path, limit: int) -> list[tuple[int, str, str]]:
    lines = src_path.read_text(encoding="utf-8-sig").splitlines()
    mutants: list[tuple[int, str, str]] = []
    ext = src_path.suffix.lower()
    is_js = ext in JS_EXTS
    repls = ((("===", "!=="), ("!==", "===")) if is_js else (("==", "!="), ("!=", "=="))) + (
        (">=", "<"),
        ("<=", ">"),
        ("&&", "||"),
        ("||", "&&"),
        (" true", " false"),
        (" false", " true"),
    )
    skip_pfx = ("//", "/*", "*", "import ", "export type ", "package ", "use ", "mod ")
    for idx, ln in enumerate(lines):
        if len(mutants) >= limit:
            break
        s = ln.lstrip()
        if s.startswith(skip_pfx):
            continue
        for old, new in repls:
            if old in ln:
                mut_lines = list(lines)
                mut_lines[idx] = ln.replace(old, new, 1)
                mutants.append(
                    (
                        idx + 1,
                        f"{ext.lstrip('.')} flip {old.strip()} -> {new.strip()}",
                        "\n".join(mut_lines),
                    )
                )
                break
    return mutants


def _collect_mutants(src_path: Path, rel_str: str, limit: int) -> list[tuple[int, str, str]]:
    raw = src_path.read_text(encoding="utf-8-sig")
    tree = ast.parse(raw, filename=rel_str)
    mutants: list[tuple[int, str, str]] = []
    cmp_flip = {
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.Lt: ast.GtE,
        ast.GtE: ast.Lt,
        ast.Gt: ast.LtE,
        ast.LtE: ast.Gt,
    }
    bool_flip = {ast.And: ast.Or, ast.Or: ast.And}

    for idx, node in enumerate(ast.walk(tree)):
        if len(mutants) >= limit:
            break
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            op_cls = type(node.ops[0])
            if op_cls in cmp_flip:
                clone = copy.deepcopy(tree)
                target = list(ast.walk(clone))[idx]
                assert isinstance(target, ast.Compare)
                target.ops[0] = cmp_flip[op_cls]()
                desc = f"flip {op_cls.__name__} -> {cmp_flip[op_cls].__name__}"
                mutants.append((node.lineno, desc, ast.unparse(clone)))
        elif isinstance(node, ast.BoolOp):
            op_cls = type(node.op)
            if op_cls in bool_flip:
                clone = copy.deepcopy(tree)
                target = list(ast.walk(clone))[idx]
                assert isinstance(target, ast.BoolOp)
                target.op = bool_flip[op_cls]()
                desc = f"flip {op_cls.__name__} -> {bool_flip[op_cls].__name__}"
                mutants.append((node.lineno, desc, ast.unparse(clone)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            clone = copy.deepcopy(tree)
            target = list(ast.walk(clone))[idx]
            assert isinstance(target, ast.Constant)
            target.value = not node.value
            mutants.append(
                (node.lineno, f"flip bool {node.value} -> {not node.value}", ast.unparse(clone))
            )
        elif (
            isinstance(node, ast.Return)
            and node.value is not None
            and not (isinstance(node.value, ast.Constant) and node.value.value is None)
        ):
            clone = copy.deepcopy(tree)
            target = list(ast.walk(clone))[idx]
            assert isinstance(target, ast.Return)
            target.value = ast.Constant(value=None)
            mutants.append((node.lineno, "replace return value -> None", ast.unparse(clone)))
    return mutants


def _changed_py_from_diff(root: Path, diff_base: str) -> list[str]:
    try:
        gp = subprocess.run(
            ["git", "diff", "--name-only", diff_base],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if gp.returncode != 0:
        return []
    out: list[str] = []
    for ln in gp.stdout.splitlines():
        rel = ln.strip().replace("\\", "/")
        p = root / rel
        if (
            (rel.endswith(".py") or p.suffix.lower() in BRACE_LANG_EXTS)
            and not _is_test_py(Path(rel))
            and p.is_file()
        ):
            out.append(rel)
    return out


def run_mutation_probe(
    root: Path,
    test_cmd: str | list[str],
    *,
    target_files: list[str] | None = None,
    diff_base: str | None = None,
    max_mutants: int = 8,
    timeout_s: int = 15,
) -> MutationReport:
    root = root.resolve()
    if not root.is_dir():
        return MutationReport("ERROR", False, 0, 0, 0, 0.0, [], f"Not a directory: {root}")
    if isinstance(test_cmd, str):
        raw_tokens = shlex.split(test_cmd, posix=(os.name != "nt"))
        cmd = [
            t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"') else t
            for t in raw_tokens
        ]
    else:
        cmd = list(test_cmd)
    if not cmd:
        return MutationReport("ERROR", False, 0, 0, 0, 0.0, [], "Empty test command")
    if target_files is None and diff_base:
        diff_files = _changed_py_from_diff(root, diff_base)
        if not diff_files:
            return MutationReport("PASS", True, 0, 0, 0, 1.0, [], "No changed Python files")
        target_files = diff_files

    with tempfile.TemporaryDirectory(prefix="dev_skills_mut_") as tmp:
        sandbox = Path(tmp) / "repo"
        shutil.copytree(
            root,
            sandbox,
            ignore=shutil.ignore_patterns(*SKIP_DIRS, "*.pyc", "__pycache__"),
        )
        try:
            base_run = subprocess.run(
                cmd, cwd=sandbox, capture_output=True, text=True, timeout=timeout_s
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return MutationReport("ERROR", False, 0, 0, 0, 0.0, [], f"Baseline error: {exc}")
        if base_run.returncode != 0:
            return MutationReport(
                "ERROR",
                False,
                0,
                0,
                0,
                0.0,
                [],
                f"Baseline tests failed (exit {base_run.returncode})",
            )

        candidates: list[tuple[Path, str]] = []
        if target_files:
            for rel in target_files:
                fp = sandbox / rel
                if (
                    fp.is_file()
                    and (fp.suffix.lower() == ".py" or fp.suffix.lower() in BRACE_LANG_EXTS)
                    and not _is_test_py(Path(rel))
                ):
                    candidates.append((fp, rel.replace("\\", "/")))
        else:
            for fp in sorted(sandbox.rglob("*")):
                if not fp.is_file() or (
                    fp.suffix.lower() != ".py" and fp.suffix.lower() not in BRACE_LANG_EXTS
                ):
                    continue
                rel_p = fp.relative_to(sandbox)
                if any(pt in SKIP_DIRS for pt in rel_p.parts):
                    continue
                if not _is_test_py(rel_p):
                    candidates.append((fp, rel_p.as_posix()))

        mutants_plan: list[tuple[Path, str, int, str, str]] = []
        for fp, rel_str in candidates:
            rem = max_mutants - len(mutants_plan)
            if rem <= 0:
                break
            try:
                items = (
                    _collect_mutants(fp, rel_str, rem)
                    if fp.suffix.lower() == ".py"
                    else _collect_js_mutants(fp, rem)
                )
            except (OSError, SyntaxError):
                continue
            for ln, desc, code in items:
                mutants_plan.append((fp, rel_str, ln, desc, code))

        if not mutants_plan:
            return MutationReport("PASS", True, 0, 0, 0, 1.0, [], "No mutable statements found")

        killed = 0
        surviving: list[MutantResult] = []
        for fp, rel_str, ln, desc, mut_src in mutants_plan:
            orig_src = fp.read_text(encoding="utf-8")
            try:
                fp.write_text(mut_src + "\n", encoding="utf-8")
                res = subprocess.run(
                    cmd, cwd=sandbox, capture_output=True, text=True, timeout=timeout_s
                )
                if res.returncode != 0:
                    killed += 1
                else:
                    surviving.append(MutantResult(rel_str, ln, desc, "SURVIVED"))
            except subprocess.TimeoutExpired:
                killed += 1
            finally:
                fp.write_text(orig_src, encoding="utf-8")

        total = len(mutants_plan)
        score = round(killed / total, 4) if total else 1.0
        passed = len(surviving) == 0
        return MutationReport(
            status="PASS" if passed else "FAIL",
            passed=passed,
            total_mutants=total,
            killed=killed,
            survived=len(surviving),
            mutation_score=score,
            surviving_mutants=surviving,
            detail=f"killed {killed}/{total} mutants (score={score:.2%})",
        )


def _self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / "calc.py").write_text(
            "def is_adult(age: int) -> bool:\n    return age >= 18\n",
            encoding="utf-8",
        )
        (base / "test_calc.py").write_text(
            "from calc import is_adult\n"
            "def test_age():\n"
            "    assert is_adult(18) is True\n"
            "    assert is_adult(17) is False\n",
            encoding="utf-8",
        )
        r_good = run_mutation_probe(
            base,
            f"{sys.executable} -m pytest -q",
            target_files=["calc.py"],
        )
        if not r_good.passed or r_good.total_mutants == 0:
            print(f"[FAIL] self-test good case failed: {r_good}", file=sys.stderr)
            return 1
        (base / "test_calc.py").write_text(
            "from calc import is_adult\n"
            "def test_weak():\n"
            "    assert isinstance(is_adult(20), bool)\n",
            encoding="utf-8",
        )
        r_bad = run_mutation_probe(
            base, [sys.executable, "-m", "pytest", "-q"], target_files=["calc.py"]
        )
        if r_bad.passed or r_bad.survived == 0:
            print(f"[FAIL] self-test bad case failed: {r_bad}", file=sys.stderr)
            return 1
    print("[PASS] mutation_probe self-test")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lightweight Python AST mutation probe")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("self-test")
    chk = sub.add_parser("check")
    chk.add_argument("target")
    chk.add_argument("--test-cmd", required=True)
    chk.add_argument("--files", nargs="*", default=None)
    chk.add_argument("--diff-base", default=None)
    chk.add_argument("--max-mutants", type=int, default=8)
    chk.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if args.cmd == "self-test":
        return _self_test()
    rep = run_mutation_probe(
        Path(args.target),
        args.test_cmd,
        target_files=args.files,
        diff_base=args.diff_base,
        max_mutants=args.max_mutants,
    )
    if args.format == "json":
        print(json.dumps(asdict(rep), indent=2))
    else:
        print(f"[{rep.status}] {rep.detail}")
        for m in rep.surviving_mutants:
            print(f"  SURVIVED {m.file}:{m.line} — {m.description}")
    return 0 if rep.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
