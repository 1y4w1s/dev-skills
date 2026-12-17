from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def _ensure_gate(name: str) -> Any:
    import deliver_gate

    return deliver_gate._ensure_gate(name)


_CODE_EXTS = {
    ".py",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".mjs",
    ".cjs",
    ".mts",
    ".cts",
    ".vue",
    ".go",
    ".rs",
    ".java",
}
_CONTRACT_HINT_PARTS = {
    "api",
    "route",
    "routes",
    "router",
    "routers",
    "schema",
    "schemas",
    "contract",
    "contracts",
    "dto",
    "client",
    "types",
    "endpoint",
    "endpoints",
    "config",
    "settings",
}


def _has_exact_doc_index(root: Path) -> bool:
    docs_dir = root / "docs"
    if not docs_dir.is_dir():
        return False
    try:
        return "INDEX.md" in {item.name for item in docs_dir.iterdir() if item.is_file()}
    except OSError:
        return False


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("GIT_OPTIONAL_LOCKS", "0")
    return env


def _resolve_git_timeout(default_timeout: float) -> float:
    raw = os.environ.get("DEV_SKILLS_GIT_TIMEOUT_SEC", "").strip()
    if raw:
        try:
            parsed = float(raw)
            if parsed > 0:
                return max(default_timeout, parsed)
        except ValueError:
            pass
    return default_timeout


def _run_git(
    cmd: list[str],
    *,
    cwd: Path | str | None = None,
    timeout: float = 10.0,
    encoding: str = "utf-8",
    errors: str = "replace",
) -> subprocess.CompletedProcess[str]:
    eff_timeout = _resolve_git_timeout(timeout)
    env = _git_env()
    if sys.platform == "win32":
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding=encoding,
            errors=errors,
            env=env,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        try:
            out, err = proc.communicate(timeout=eff_timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=3,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
            try:
                proc.communicate(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                for pipe in (proc.stdout, proc.stderr):
                    if pipe is not None:
                        try:
                            pipe.close()
                        except OSError:
                            pass
            raise subprocess.TimeoutExpired(
                cmd, eff_timeout, output=exc.output, stderr=exc.stderr
            ) from exc
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    return subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding=encoding,
        errors=errors,
        env=env,
        timeout=eff_timeout,
        check=False,
    )


def _resolve_auto_diff_base(root: Path) -> str | None:
    if not (root / ".git").exists():
        has_git_ancestor = bool(os.environ.get("GIT_DIR")) or any(
            (p / ".git").exists() for p in root.parents
        )
        if not has_git_ancestor:
            return None
        chk = _run_git(
            ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
            timeout=5,
        )
        if chk.returncode != 0:
            return None
    for ref in ("origin/main", "main", "origin/master", "master", "HEAD"):
        res = _run_git(
            ["git", "-C", str(root), "rev-parse", "--verify", ref],
            timeout=5,
        )
        if res.returncode == 0:
            return ref
    return None


def _resolve_profile(profile: str, root: Path, excludes: tuple[str, ...]) -> str:
    if profile != "auto":
        return profile
    if root.is_file():
        return "lite"
    if (root / ".github" / "workflows").is_dir() or _has_exact_doc_index(root):
        return "standard"
    code_count = 0
    gate_common = _ensure_gate("gate_common")
    sec_gate = _ensure_gate("sec_gate")
    for p in gate_common.walk_files_pruned(root, sec_gate.SKIP_DIRS):
        if p.is_file() and p.suffix.lower() in _CODE_EXTS:
            rel = p.relative_to(root)
            if not sec_gate._is_excluded(rel, excludes):
                code_count += 1
                if code_count >= 40:
                    return "standard"
    return "lite"


def _is_contract_relevant_rel(rel: str) -> bool:
    p = Path(rel)
    name = p.name.lower()
    if ".env" in name or name in {"package.json", "pyproject.toml"} or "requirements" in name:
        return True
    parts = {part.lower() for part in p.parts}
    return bool(parts.intersection(_CONTRACT_HINT_PARTS))


def _fmt_sample(items: list[Any], limit: int = 3) -> str:
    if not items:
        return ""
    tags = [
        f"{getattr(x, 'rule_id', '?')}@{getattr(x, 'file', '?')}:{getattr(x, 'line', 0)}"
        for x in items[:limit]
    ]
    return " [" + ", ".join(tags) + "]"


def _norm_rel_file(file_str: str, root: Path) -> str:
    norm = file_str.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return ""
    cand = Path(norm)
    if cand.is_absolute():
        try:
            return cand.resolve().relative_to(root).as_posix()
        except ValueError:
            return norm
    return norm


def _unquote_git_path(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
        esc_map = {
            "a": "\a",
            "b": "\b",
            "f": "\f",
            "n": "\n",
            "r": "\r",
            "t": "\t",
            "v": "\v",
            "\\": "\\",
            '"': '"',
        }
        buf = bytearray()
        i = 0
        while i < len(s):
            ch = s[i]
            if ch == "\\" and i + 1 < len(s):
                nxt = s[i + 1]
                if "0" <= nxt <= "7":
                    oct_end = i + 2
                    while oct_end < min(i + 4, len(s)) and "0" <= s[oct_end] <= "7":
                        oct_end += 1
                    oct_val = int(s[i + 1 : oct_end], 8)
                    if oct_val <= 255:
                        buf.append(oct_val)
                    else:
                        buf.extend(s[i:oct_end].encode("utf-8"))
                    i = oct_end
                    continue
                if nxt in esc_map:
                    buf.extend(esc_map[nxt].encode("utf-8"))
                    i += 2
                    continue
            buf.extend(os.fsencode(ch))
            i += 1
        return os.fsdecode(bytes(buf))
    return s


def _collect_git_diff_hunks(
    root: Path,
    diff_base: str,
    stats_out: dict[str, int] | None = None,
    *,
    diff_tracked_only: bool = False,
    excludes: tuple[str, ...] = (),
    anti_cheat_out: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, set[int]], set[str], str | None]:
    base_spec = diff_base.strip()
    if ".." in base_spec or base_spec == "HEAD":
        diff_arg = base_spec
    else:
        mb = _run_git(
            ["git", "-C", str(root), "merge-base", base_spec, "HEAD"],
            timeout=10,
        )
        diff_arg = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else base_spec

    proc = _run_git(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "core.quotePath=false",
            "diff",
            "--unified=0",
            "--no-color",
            diff_arg,
        ],
        errors="surrogateescape",
        timeout=15,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        return {}, set(), f"diff_base_error: {err}"

    changed_lines: dict[str, set[int]] = {}
    cur_file: str | None = None
    added_lines = 0
    deleted_lines = 0
    cur_line = 0
    deleted_raises: set[str] = set()
    touched_except: set[str] = set()
    deleted_asserts: dict[str, int] = {}
    added_asserts: dict[str, int] = {}

    def _is_test_rel(p: str) -> bool:
        lp = p.lower()
        parts = Path(lp).parts
        name = parts[-1] if parts else lp
        return (
            bool(set(parts[:-1]) & {"tests", "test", "__tests__"})
            or name.startswith("test_")
            or name.endswith("_test.py")
            or ".test." in name
            or ".spec." in name
        )

    pfx_proc = _run_git(
        ["git", "-C", str(root), "-c", "core.quotePath=false", "rev-parse", "--show-prefix"],
        errors="surrogateescape",
        timeout=5,
    )
    git_prefix = pfx_proc.stdout.strip().replace("\\", "/") if pfx_proc.returncode == 0 else ""
    if git_prefix and not git_prefix.endswith("/"):
        git_prefix += "/"

    def _strip_prefix(p: str) -> str:
        norm = _norm_rel_file(p, root)
        if not git_prefix or not norm:
            return norm
        if norm.startswith(git_prefix):
            return norm[len(git_prefix) :]
        return ""

    hunk_re = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
    for raw in proc.stdout.splitlines():
        if raw.startswith("+++ "):
            path_part = _unquote_git_path(raw[4:])
            if path_part == "/dev/null":
                cur_file = None
            elif path_part.startswith("b/"):
                cur_file = _strip_prefix(path_part[2:]) or None
            else:
                cur_file = _strip_prefix(path_part) or None
            if cur_file:
                changed_lines.setdefault(cur_file, set())
            continue
        if cur_file:
            if raw.startswith("+") and not raw.startswith("+++ "):
                added_lines += 1
                body = raw[1:]
                if anti_cheat_out is not None:
                    is_reg_import = bool(
                        re.search(r"^\s*(?:import|from)\b.*#\s*noqa:\s*F401\b", body)
                    )
                    if not is_reg_import and re.search(
                        r"(?:#\s*noqa\b|//\s*@ts-ignore\b|/\*\s*eslint-disable\b"
                        r"|\bgate-ignore\s*:"
                        r"|^\s*@pytest\.mark\.skip\s*(?:\(\s*\))?\s*$|^\s*#\[ignore\]\s*$)",
                        body,
                    ):
                        anti_cheat_out.append(
                            {
                                "gate": "diff_anti_cheat",
                                "rule_id": "DIFF_ANTI_CHEAT_SUPPRESS",
                                "severity": "ERROR",
                                "file": cur_file,
                                "line": cur_line or 1,
                                "message": "Diff adds lint suppression or unreasoned test skip",
                                "detail": body.strip()[:80],
                            }
                        )
                    if cur_file.endswith(".py") and (
                        re.search(r"^\s*except\b", body)
                        or re.search(r"^\s*return\s+(?:None|0|\[\]|\{\})\b", body)
                    ):
                        touched_except.add(cur_file)
                    if _is_test_rel(cur_file) and re.search(
                        r"\b(?:assert\w*|expect\s*\(|pytest\.raises|self\.assert\w*)\b", body
                    ):
                        added_asserts[cur_file] = added_asserts.get(cur_file, 0) + 1
                cur_line += 1
            elif raw.startswith("-") and not raw.startswith("--- "):
                deleted_lines += 1
                body = raw[1:]
                if cur_file.endswith(".py"):
                    if re.search(r"\bRaises\s*:", body, re.I):
                        deleted_raises.add(cur_file)
                    if re.search(r"^\s*except\b", body):
                        touched_except.add(cur_file)
                if _is_test_rel(cur_file) and re.search(
                    r"\b(?:assert\w*|expect\s*\(|pytest\.raises|self\.assert\w*)\b", body
                ):
                    deleted_asserts[cur_file] = deleted_asserts.get(cur_file, 0) + 1
            m = hunk_re.match(raw)
            if m:
                start = int(m.group(1))
                count = int(m.group(2)) if m.group(2) is not None else 1
                cur_line = start
                if count > 0:
                    changed_lines[cur_file].update(range(start, start + count))
    if anti_cheat_out is not None:
        for rf in sorted(deleted_raises & touched_except):
            anti_cheat_out.append(
                {
                    "gate": "diff_anti_cheat",
                    "rule_id": "DIFF_ANTI_CHEAT_CONTRACT_TAMPER",
                    "severity": "ERROR",
                    "file": rf,
                    "line": 1,
                    "message": "Diff deletes Raises: docstring contract alongside except change",
                    "detail": f"{rf}: deleted Raises: while modifying except",
                }
            )
        for tf, del_cnt in sorted(deleted_asserts.items()):
            if del_cnt > added_asserts.get(tf, 0):
                anti_cheat_out.append(
                    {
                        "gate": "diff_anti_cheat",
                        "rule_id": "DIFF_ANTI_CHEAT_TEST_WEAKEN",
                        "severity": "ERROR",
                        "file": tf,
                        "line": 1,
                        "message": (
                            "Diff deletes or weakens existing test assertions without replacement"
                        ),
                        "detail": (
                            f"{tf}: deleted {del_cnt} assertion(s), "
                            f"added {added_asserts.get(tf, 0)}"
                        ),
                    }
                )
    if stats_out is not None:
        stats_out["added_lines"] = added_lines
        stats_out["deleted_lines"] = deleted_lines

    untracked: set[str] = set()
    if diff_tracked_only:
        return changed_lines, untracked, None
    _untracked_skip = {
        "tmp",
        "backups",
        "benchmark_results",
        "uploads",
        "research",
        "experiments",
        "runtime-deps",
        "site-packages",
        "source-snapshot",
        "checkpoints",
        "__pycache__",
        ".pytest_cache",
        "node_modules",
        "dist",
        "build",
        ".mypy_cache",
        ".ruff_cache",
    }
    st = _run_git(
        ["git", "-C", str(root), "-c", "core.quotePath=false", "status", "--porcelain"],
        errors="surrogateescape",
        timeout=25,
    )
    if st.returncode == 0:
        for line in st.stdout.splitlines():
            if not line.startswith("?? "):
                continue
            rel = _unquote_git_path(line[3:])
            norm_rel = _strip_prefix(rel)
            if not norm_rel:
                continue
            parts0 = Path(norm_rel).parts
            if any(pt in _untracked_skip or pt.startswith((".venv", "dist-")) for pt in parts0):
                continue
            sec_gate = _ensure_gate("sec_gate")
            if excludes and sec_gate._is_excluded(Path(norm_rel), excludes):
                continue
            cand = root / norm_rel
            if cand.is_dir():
                gate_common = _ensure_gate("gate_common")
                for child in gate_common.walk_files_pruned(cand, _untracked_skip):
                    if child.is_file():
                        rel_child = child.relative_to(root).as_posix()
                        if not excludes or not sec_gate._is_excluded(Path(rel_child), excludes):
                            untracked.add(rel_child)
            else:
                untracked.add(norm_rel)
    return changed_lines, untracked, None


def _filter_diff_findings(
    findings: list[Any],
    root: Path,
    changed_lines: dict[str, set[int]],
    untracked: set[str],
) -> list[Any]:
    kept: list[Any] = []
    for f in findings:
        nf = _norm_rel_file(str(getattr(f, "file", "")), root)
        if nf in untracked:
            kept.append(f)
        elif nf in changed_lines:
            ln = int(getattr(f, "line", 0) or 0)
            if ln <= 0 or ln in changed_lines[nf]:
                kept.append(f)
    return kept


