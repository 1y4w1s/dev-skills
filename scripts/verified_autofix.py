from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import be_gate  # noqa: E402
import db_gate  # noqa: E402
import gate_common  # noqa: E402

_HTTP_CALL_RE = re.compile(
    r"\b(?:requests|httpx)\.(?:get|post|put|patch|delete|head|options|request)\s*\(",
)
_TARGET_BLANK_RE = re.compile(
    r"<a\b([^>]*\btarget\s*=\s*['\"]_blank['\"][^>]*)>",
    re.IGNORECASE,
)
_REL_ATTR_RE = re.compile(r"\brel\s*=\s*['\"]([^'\"]*)['\"]", re.IGNORECASE)
_CREATE_INDEX_RE = re.compile(
    r"^(\s*CREATE\s+(?:UNIQUE\s+)?INDEX\s+)(?!CONCURRENTLY\b)",
    re.IGNORECASE | re.MULTILINE,
)


def _fix_python_http_timeout(text: str) -> str:
    try:
        tree = gate_common.parse_python_ast(text, "<autofix>")
    except SyntaxError:
        return text
    lines = text.splitlines(keepends=True)
    if not lines:
        return text
    offsets: list[int] = [0]
    for ln in lines:
        offsets.append(offsets[-1] + len(ln))

    edits: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute):
            continue
        if isinstance(node.func.value, ast.Name) and node.func.value.id in {"requests", "httpx"}:
            verbs = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
            if node.func.attr in verbs:
                if any(kw.arg == "timeout" for kw in node.keywords):
                    continue
                if node.end_lineno is None or node.end_col_offset is None:
                    continue
                end_idx = offsets[node.end_lineno - 1] + node.end_col_offset
                if end_idx <= 0 or text[end_idx - 1] != ")":
                    continue
                prefix = "" if (not node.args and not node.keywords) else ", "
                edits.append((end_idx - 1, end_idx - 1, f"{prefix}timeout=10"))
    if not edits:
        return text
    out = text
    for start, end, ins in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:start] + ins + out[end:]
    return out


def _fix_target_blank_rel(text: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        attrs = m.group(1)
        m_rel = _REL_ATTR_RE.search(attrs)
        if m_rel:
            vals = m_rel.group(1).split()
            if "noopener" in vals:
                return m.group(0)
            merged = " ".join([*vals, "noopener", "noreferrer"])
            new_attrs = attrs[: m_rel.start(1)] + merged + attrs[m_rel.end(1) :]
            return f"<a{new_attrs}>"
        return f'<a{attrs} rel="noopener noreferrer">'

    return _TARGET_BLANK_RE.sub(_repl, text)


def _fix_sql_concurrent_index(text: str) -> str:
    if re.search(r"^\s*BEGIN\b", text, re.IGNORECASE | re.MULTILINE):
        return text
    return _CREATE_INDEX_RE.sub(r"\1CONCURRENTLY ", text)


def _verify_file_fix(
    path: Path,
    old_text: str,
    new_text: str,
    gate_kind: str,
) -> tuple[bool, str]:
    if new_text == old_text:
        return False, "unchanged"
    if path.suffix.lower() == ".py":
        try:
            ast.parse(new_text)
        except SyntaxError as exc:
            return False, f"syntax error after fix: {exc}"
    if gate_kind == "be":
        before = be_gate.check_path_report(path, lang="en")
        path.write_text(new_text, encoding="utf-8")
        after = be_gate.check_path_report(path, lang="en")
        before_target = sum(1 for f in before.findings if f.rule_id == "BE_HTTP_MISSING_TIMEOUT")
        after_target = sum(1 for f in after.findings if f.rule_id == "BE_HTTP_MISSING_TIMEOUT")
        before_other = {
            f.rule_id for f in before.findings if f.rule_id != "BE_HTTP_MISSING_TIMEOUT"
        }
        after_other = {f.rule_id for f in after.findings if f.rule_id != "BE_HTTP_MISSING_TIMEOUT"}
        ok = after_target < before_target and after_other <= before_other
        return ok, "verified" if ok else "be_gate post-fix check failed"
    if gate_kind == "db":
        before = db_gate.check_path_report(path, lang="en")
        path.write_text(new_text, encoding="utf-8")
        after = db_gate.check_path_report(path, lang="en")
        before_target = sum(
            1 for f in before.findings if f.rule_id == "DB_CREATE_INDEX_NOT_CONCURRENT"
        )
        after_target = sum(
            1 for f in after.findings if f.rule_id == "DB_CREATE_INDEX_NOT_CONCURRENT"
        )
        ok = after_target < before_target and len(after.findings) <= len(before.findings)
        return ok, "verified" if ok else "db_gate post-fix check failed"
    path.write_text(new_text, encoding="utf-8")
    return True, "verified"


def apply_verified_fixes(
    target: Path,
    *,
    exclude_paths: list[str] | tuple[str, ...] = (),
    dry_run: bool = False,
    verify_tests: bool = False,
    test_cmd: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    target = target.resolve()
    files = [target] if target.is_file() else gate_common.walk_files_pruned(
        target, {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
    )
    excludes = tuple(
        ex.strip().replace("\\", "/").strip("/") for ex in exclude_paths if ex.strip()
    )
    fixed: list[str] = []
    rolled_back: list[dict[str, str]] = []
    backups: dict[Path, tuple[str, str]] = {}

    for fp in files:
        if target.is_dir():
            rel = fp.relative_to(target).as_posix()
            if any(rel == ex or rel.startswith(ex + "/") for ex in excludes):
                continue
        else:
            rel = fp.name
        suf = fp.suffix.lower()
        old_text, enc_err = gate_common.read_source_safely(fp)
        if old_text is None or enc_err:
            continue

        candidate_pairs: list[tuple[str, str]] = []
        if suf == ".py" and _HTTP_CALL_RE.search(old_text):
            candidate_pairs.append(("be", _fix_python_http_timeout(old_text)))
        elif suf in {".html", ".htm", ".tsx", ".jsx", ".vue"} and "target=" in old_text:
            candidate_pairs.append(("ui", _fix_target_blank_rel(old_text)))
        elif suf == ".sql" and "INDEX" in old_text.upper():
            candidate_pairs.append(("db", _fix_sql_concurrent_index(old_text)))

        for gate_kind, new_text in candidate_pairs:
            if new_text == old_text:
                continue
            ok, reason = _verify_file_fix(fp, old_text, new_text, gate_kind)
            if not ok or dry_run:
                fp.write_text(old_text, encoding="utf-8")
            if ok:
                fixed.append(rel)
                if not dry_run:
                    backups[fp] = (rel, old_text)
            else:
                rolled_back.append({"file": rel, "reason": reason})

    test_verified: bool | None = None
    if (verify_tests or test_cmd) and not dry_run and fixed:
        cmd = list(test_cmd) if test_cmd else [sys.executable, "-m", "pytest", "-q"]
        cwd = str(target if target.is_dir() else target.parent)
        try:
            proc = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=120, check=False)
            test_verified = proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            test_verified = False
        if not test_verified:
            for bfp, (brel, btext) in backups.items():
                bfp.write_text(btext, encoding="utf-8")
                rolled_back.append({"file": brel, "reason": "post-fix test check failed"})
            fixed = []

    return {
        "fixed_files": fixed,
        "fixed_count": len(fixed),
        "rolled_back": rolled_back,
        "dry_run": dry_run,
        "test_verified": test_verified,
    }
