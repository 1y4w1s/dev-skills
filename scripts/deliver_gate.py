from __future__ import annotations

import argparse
import dataclasses
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

_GATES_LOADED = False
ai_gate: Any = None
be_gate: Any = None
contract_gate: Any = None
db_gate: Any = None
doc_gate: Any = None
gate_common: Any = None
handoff_gate: Any = None
l3b_runner: Any = None
rel_gate: Any = None
sec_gate: Any = None
test_gate: Any = None
ui_gate: Any = None
ui_runtime_probe: Any = None


_GATE_CACHE: dict[str, Any] = {}


def _ensure_gate(name: str) -> Any:
    mod = _GATE_CACHE.get(name)
    if mod is not None:
        return mod
    if name == "gate_common":
        import gate_common as mod
    elif name == "sec_gate":
        import sec_gate as mod
    elif name == "ui_gate":
        import ui_gate as mod
    elif name == "be_gate":
        import be_gate as mod
    elif name == "db_gate":
        import db_gate as mod
    elif name == "test_gate":
        import test_gate as mod
    elif name == "ai_gate":
        import ai_gate as mod
    elif name == "rel_gate":
        import rel_gate as mod
    elif name == "contract_gate":
        import contract_gate as mod
    elif name == "doc_gate":
        import doc_gate as mod
    elif name == "handoff_gate":
        import handoff_gate as mod
    else:
        raise ValueError(f"Unknown gate: {name}")
    _GATE_CACHE[name] = mod
    return mod


def _load_gates() -> None:
    global _GATES_LOADED
    global ai_gate, be_gate, contract_gate, db_gate, doc_gate, gate_common
    global handoff_gate, l3b_runner, rel_gate, sec_gate, test_gate, ui_gate, ui_runtime_probe
    if _GATES_LOADED:
        return
    import ai_gate as _ai_gate
    import be_gate as _be_gate
    import contract_gate as _contract_gate
    import db_gate as _db_gate
    import doc_gate as _doc_gate
    import gate_common as _gate_common
    import handoff_gate as _handoff_gate
    import l3b_runner as _l3b_runner
    import rel_gate as _rel_gate
    import sec_gate as _sec_gate
    import test_gate as _test_gate
    import ui_gate as _ui_gate
    import ui_runtime_probe as _ui_runtime_probe

    ai_gate = _ai_gate
    be_gate = _be_gate
    contract_gate = _contract_gate
    db_gate = _db_gate
    doc_gate = _doc_gate
    gate_common = _gate_common
    handoff_gate = _handoff_gate
    l3b_runner = _l3b_runner
    rel_gate = _rel_gate
    sec_gate = _sec_gate
    test_gate = _test_gate
    ui_gate = _ui_gate
    ui_runtime_probe = _ui_runtime_probe
    _GATES_LOADED = True


READ_ONLY_TOOLS = {
    "Read",
    "Glob",
    "Grep",
    "LS",
    "View",
    "Search",
    "WebFetch",
    "WebSearch",
    "aki__read_text_file",
    "aki__find_path",
    "aki__search_content",
    "aki__get_file_info",
    "aki__git",
    "aki__list_allowed_directories",
    "aki__port_status",
    "aki__sqlite_query",
    "aki__sqlite_schema",
    "aki__devtools_targets",
    "aki__devtools_screenshot",
    "aki__clipboard_read",
    "aki__chrome_profiles",
    "aki__akidevrule_context",
}
ALLOWED_HOOK_EVENTS = {
    "Stop",
    "PreToolUse",
    "PostToolUse",
    "SubagentStop",
    "TaskCompleted",
    "SessionStart",
    "UserPromptSubmit",
}
_HOOK_EVENT_ALIASES = {
    "preToolUse": "PreToolUse",
    "postToolUse": "PostToolUse",
    "stop": "Stop",
    "subagentStop": "SubagentStop",
    "sessionStart": "SessionStart",
    "beforeSubmitPrompt": "UserPromptSubmit",
    "beforeShellExecution": "PreToolUse",
    "beforeReadFile": "PreToolUse",
}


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
            if excludes and sec_gate._is_excluded(Path(norm_rel), excludes):
                continue
            cand = root / norm_rel
            if cand.is_dir():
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


def _finding_to_dict(gate_name: str, f: Any, root: Path) -> dict[str, Any]:
    item: dict[str, Any] = {
        "gate": gate_name,
        "rule_id": str(getattr(f, "rule_id", getattr(f, "code", "?"))),
        "severity": str(getattr(f, "severity", "ERROR")),
        "file": _norm_rel_file(str(getattr(f, "file", "")), root),
        "line": int(getattr(f, "line", 0) or 0),
        "message": str(getattr(f, "message", "")),
        "detail": str(getattr(f, "detail", "")),
    }
    raw_trace = getattr(f, "trace", None)
    if raw_trace:
        item["trace"] = [
            dataclasses.asdict(st) if dataclasses.is_dataclass(st) else dict(st)
            for st in raw_trace
        ]
    return item


def _to_sarif(rep: dict[str, Any]) -> dict[str, Any]:
    return gate_common.findings_to_sarif(
        rep.get("findings", []),
        tool_name="dev-skills",
        status=str(rep.get("status", "UNKNOWN")),
        skipped_engines=list(rep.get("skipped_engines") or []),
        warnings=list(rep.get("warnings") or []),
    )


def _auto_discover_handoff(
    root: Path,
) -> tuple[Path | None, Path | None, Path | None, str | None]:
    plans_dir = root / "docs" / "plans"
    arch_dir = root / "docs" / "architecture"
    if not plans_dir.is_dir() or not arch_dir.is_dir():
        return None, None, None, None
    prds = sorted(plans_dir.glob("*-prd.md"))
    if len(prds) > 1:
        return None, None, None, f"ambiguous PRDs in docs/plans/ ({len(prds)} *-prd.md files)"
    arch = arch_dir / "overview.md"
    if not arch.is_file():
        arches = sorted(arch_dir.glob("*.md"))
        arch = arches[0] if len(arches) == 1 else None
    if len(prds) != 1 or arch is None:
        return None, None, None, None
    manifest = root / ".handoff.json"
    return prds[0], arch, (manifest if manifest.is_file() else None), None


def _run_auto_target_regressions(
    root: Path,
    changed_rel_files: list[str],
    *,
    require_runtime: bool,
    checked: list[str],
    failures: list[str],
    switch_phase: Any = None,
) -> None:
    gate_changed = any(
        r.startswith("scripts/") and r.endswith("_gate.py") for r in changed_rel_files
    )
    eval_script = root / "scripts" / "eval_corpus.py"
    if gate_changed and eval_script.is_file():
        if switch_phase is not None:
            switch_phase("auto_eval_corpus_gt")
        checked.append("auto_eval_corpus_gt")
        try:
            proc = subprocess.run(
                [sys.executable, str(eval_script), "--mode", "ground-truth", "--json"],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,
            )
            data = json.loads(proc.stdout) if proc.stdout.strip() else {}
            gt = data.get("ground_truth", {}) if isinstance(data, dict) else {}
            passes_floor = bool(gt.get("passes_precision_floor"))
            fp = int(gt.get("fp", 0))
            fn = int(gt.get("fn", 0))
            if proc.returncode != 0 or not passes_floor or fp > 0 or fn > 0:
                failures.append(
                    f"auto_eval_corpus_gt: rc={proc.returncode} fp={fp} fn={fn} "
                    f"passes_floor={passes_floor}"
                )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            failures.append(f"auto_eval_corpus_gt: ERROR ({exc})")

    if require_runtime:
        return
    html_targets: list[Path] = []
    seen_html: set[Path] = set()
    for rel in changed_rel_files:
        if (
            rel.startswith("examples/")
            and rel.endswith((".html", ".htm"))
            and "ui-slop-before" not in rel
        ):
            hp = (root / rel).resolve()
            if hp.is_file() and hp not in seen_html:
                seen_html.add(hp)
                html_targets.append(hp)
    if "scripts/ui_runtime_probe.py" in changed_rel_files and not html_targets:
        for hp in sorted((root / "examples").glob("tier3-*/index.html")):
            rp = hp.resolve()
            if rp.is_file() and rp not in seen_html:
                seen_html.add(rp)
                html_targets.append(rp)
    if not html_targets:
        return
    if switch_phase is not None:
        switch_phase("auto_ui_runtime_probe")
    checked.append("auto_ui_runtime_probe")
    ui_runtime_probe = _ensure_gate("ui_runtime_probe")
    for hp in html_targets:
        try:
            rel_lbl = hp.relative_to(root).as_posix()
        except ValueError:
            rel_lbl = hp.name
        try:
            pr = ui_runtime_probe.probe_target(
                str(hp), require_runtime=False, interact=True, stress=True
            )
        except OSError as exc:
            failures.append(f"auto_ui_runtime_probe({rel_lbl}): ERROR ({exc})")
            continue
        status = pr.get("status")
        if status == "SKIPPED_MISSING_RUNTIME":
            continue
        if not pr.get("passed"):
            failures.append(f"auto_ui_runtime_probe({rel_lbl}): {status}")


_VIBECHECK_RULE_ALIASES: dict[str, frozenset[str]] = {
    "VC_ENV_NOT_IGNORED": frozenset({"SEC_AGENT_CONFIG_LEAK"}),
    "VC_CLIENT_SECRET_EXPOSURE": frozenset({"SEC_CLIENT_BUNDLE_SECRET", "SEC_SECRET_LITERAL"}),
    "VC_UNSAFE_RLS": frozenset({"DB_UNSAFE_RLS_OR_DROP_ALL"}),
    "VC_DB_PROD_TRAP": frozenset({"DB_GLOBAL_IDEMPOTENCY_KEY", "DB_NULLABLE_UNIQUE"}),
    "VC_ERROR_LEAK": frozenset({"BE_RAW_ERROR_LEAK"}),
    "VC_DEPLOY_BLINDSPOT": frozenset(
        {"SEC_DOCKER_COPY_NO_IGNORE", "BE_PROD_LOCALHOST_OR_LOOPBACK"}
    ),
}


def _norm_rel_finding_path(raw_path: str, root: Path) -> str:
    norm = str(raw_path or "").replace("\\", "/").strip()
    if norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return ""
    try:
        p = Path(norm)
        if p.is_absolute():
            return p.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        pass
    return norm


def _resolve_vibecheck_cmd() -> list[str] | None:
    import shutil

    exe = shutil.which("vibecheck")
    if exe:
        return [exe]
    sibling_src = SCRIPTS_DIR.parent.parent / "vibecheck" / "src"
    if (sibling_src / "vibecheck" / "cli.py").is_file():
        runner_code = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from vibecheck.cli import main; raise SystemExit(main(sys.argv[2:]))"
        )
        return [
            sys.executable,
            "-c",
            runner_code,
            str(sibling_src),
        ]
    return None


def _run_vibecheck_preflight(
    root: Path,
    *,
    profile: str = "fast",
    changed_only: bool = False,
    diff_base: str | None = None,
) -> dict[str, Any] | None:
    base_cmd = _resolve_vibecheck_cmd()
    if not base_cmd:
        return {"_error": "vibecheck CLI not found"}
    vc_profile = "strict" if profile == "strict" else "fast"
    cmd = [*base_cmd, str(root), "--format", "json", "--no-html", "--profile", vc_profile]
    base_spec = (diff_base or "").strip()
    if base_spec:
        cmd.extend(["--base", base_spec])
    elif changed_only:
        cmd.append("--changed")
    run_cwd = root.parent if root.is_file() else root
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(run_cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"_error": f"vibecheck execution failed: {exc}"}
    if not proc.stdout.strip():
        err_tail = (proc.stderr or "").strip()[:200]
        suffix = f": {err_tail}" if err_tail else ""
        return {"_error": f"vibecheck produced no JSON output (exit {proc.returncode}{suffix})"}
    try:
        parsed = json.loads(proc.stdout)
        if not isinstance(parsed, dict):
            return {"_error": "vibecheck returned non-object JSON"}
        return parsed
    except ValueError as exc:
        return {"_error": f"vibecheck invalid JSON: {exc}"}


_CI_LINT_CMD_RE = re.compile(
    r'^(?:'
    r'(?:python(?:3)?\s+-m\s+)?ruff\s+(?:check|format\s+--check)\b'
    r'|(?:python(?:3)?\s+-m\s+)?mypy\b'
    r'|(?:npx\s+)?(?:eslint|tsc\s+--noEmit)\b'
    r'|(?:npm|pnpm)\s+(?:--prefix\s+\S+\s+)?run\s+(?:check|lint|typecheck)(?::\S+)?\b'
    r'|cargo\s+(?:check|clippy)\b'
    r'|bash\s+-n\b'
    r')'
)


def _detect_ci_lint_commands(root: Path) -> list[dict[str, str]]:
    wf_dir = root / '.github' / 'workflows'
    if not wf_dir.is_dir():
        return []
    guards: list[dict[str, str]] = []
    seen: set[str] = set()
    for wf in sorted(wf_dir.iterdir()):
        if wf.suffix.lower() not in {'.yml', '.yaml'} or not wf.is_file():
            continue
        try:
            wf_text = wf.read_text(encoding='utf-8-sig', errors='replace')
        except OSError:
            continue
        cmds: list[str] = []
        for raw in wf_text.splitlines():
            m = re.match(r'^\s*(?:-\s*)?run\s*:\s*(.+?)\s*$', raw)
            if not m:
                continue
            cmd = m.group(1).strip()
            if not cmd or cmd in {'|', '>', '|-', '>-'}:
                continue
            if len(cmd) >= 2 and cmd[0] == cmd[-1] and cmd[0] in ('"', "'"):
                cmd = cmd[1:-1].strip()
            if any(tok in cmd for tok in ('${{', '$', '&&', '||', ';', '|', '>', '<', '`')):
                continue
            is_py_gate = bool(
                re.match(r'^python(?:3)?\s+\S+\.py\b', cmd)
                and any(flag in cmd.split() for flag in ('--doctor', '--ci'))
            )
            if not (_CI_LINT_CMD_RE.match(cmd) or is_py_gate):
                continue
            if cmd not in seen:
                seen.add(cmd)
                cmds.append(cmd)
        for idx, cmd in enumerate(cmds, start=1):
            g_name = f'ci-lint:{wf.stem}' if len(cmds) == 1 else f'ci-lint:{wf.stem}:{idx}'
            guards.append({'name': g_name, 'command': cmd})
    return guards


def _run_ci_lint_guards(
    root: Path, guards: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    import importlib.util
    import shlex
    import shutil

    results: list[dict[str, Any]] = []
    warnings: list[str] = []
    for entry in guards:
        cmd = str(entry.get('command') or '').strip()
        name = str(entry.get('name') or 'ci-lint')
        if not cmd:
            continue
        try:
            argv = shlex.split(cmd)
        except ValueError:
            continue
        if not argv:
            continue
        bin_name = argv[0]
        if bin_name in {'python', 'python3'}:
            argv[0] = sys.executable
        else:
            resolved = shutil.which(bin_name)
            if resolved:
                argv[0] = resolved
            elif bin_name == 'ruff' and importlib.util.find_spec('ruff') is not None:
                argv = [sys.executable, '-m', 'ruff', *argv[1:]]
            else:
                warnings.append(f'ci-lint skipped: {cmd} ({bin_name} not found)')
                continue
        try:
            proc = subprocess.run(
                argv,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            results.append(
                {
                    'name': name,
                    'command': cmd,
                    'passed': proc.returncode == 0,
                    'exit_code': proc.returncode,
                    'output_tail': (proc.stdout + '\n' + proc.stderr).strip()[-400:],
                }
            )
        except (OSError, subprocess.SubprocessError) as exc:
            warnings.append(f'ci-lint skipped: {cmd} ({exc})')
    return results, warnings


def _run_configured_project_guards(
    root: Path, repo_cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    import shlex
    import shutil

    raw_guards = repo_cfg.get("project_guards")
    if not isinstance(raw_guards, list):
        return []
    results: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_guards, start=1):
        if isinstance(entry, str) and entry.strip():
            name, cmd = f"guard-{idx}", entry.strip()
            argv = shlex.split(cmd)
        elif isinstance(entry, dict) and isinstance(entry.get("command"), (str, list)):
            raw_cmd = entry["command"]
            if isinstance(raw_cmd, list):
                argv = [str(x) for x in raw_cmd if str(x).strip()]
                cmd = " ".join(argv)
            else:
                cmd = raw_cmd.strip()
                argv = shlex.split(cmd)
            if not argv:
                continue
            name = str(entry.get("name") or f"guard-{idx}")
        else:
            continue
        if not argv:
            continue
        resolved = shutil.which(argv[0])
        if resolved:
            argv[0] = resolved
        try:
            proc = subprocess.run(
                argv,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            results.append(
                {
                    "name": name,
                    "command": cmd,
                    "passed": proc.returncode == 0,
                    "exit_code": proc.returncode,
                    "output_tail": (proc.stdout + "\n" + proc.stderr).strip()[-400:],
                }
            )
        except (OSError, subprocess.SubprocessError) as exc:
            results.append(
                {
                    "name": name,
                    "command": cmd,
                    "passed": False,
                    "exit_code": 1,
                    "output_tail": str(exc),
                }
            )
    return results


def run_deliver_gate(
    target: Path,
    *,
    lang: str = "en",
    strict_unknown: bool = True,
    require_runtime: bool = False,
    no_suppress: bool = False,
    prd: Path | None = None,
    arch: Path | None = None,
    impl: list[Path] | None = None,
    manifest: Path | None = None,
    html_targets: list[Path] | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    profile: str = "strict",
    baseline_path: Path | None = None,
    tier: str = "fast",
    diff_base: str | None = None,
    diff_tracked_only: bool = False,
    fail_on: str | None = None,
    cache_only_index: bool = False,
    allow_skipped_engines: bool = False,
    full_repo: bool = False,
    mutation_test_cmd: str | None = None,
    strict_semantic: bool = False,
    no_baseline: bool = False,
    asgi_app_spec: str | None = None,
    auto_targets: bool = True,
    with_vibecheck: bool = False,
    with_project_guards: bool = False,
    with_ci_lint: bool = True,
) -> dict[str, Any]:
    root = target.resolve()
    gate_common_mod = _ensure_gate("gate_common")
    repo_cfg = gate_common_mod.load_repo_config(root)
    merged_excludes = list(exclude_paths)
    cfg_excludes = repo_cfg.get("exclude")
    if isinstance(cfg_excludes, list):
        merged_excludes.extend(str(x) for x in cfg_excludes if isinstance(x, str))
    with gate_common_mod.scan_context(root, merged_excludes):
        return _run_deliver_gate_inner(
            target,
            lang=lang,
            strict_unknown=strict_unknown,
            require_runtime=require_runtime,
            no_suppress=no_suppress,
            prd=prd,
            arch=arch,
            impl=impl,
            manifest=manifest,
            html_targets=html_targets,
            exclude_paths=exclude_paths,
            profile=profile,
            baseline_path=None if no_baseline else baseline_path,
            tier=tier,
            diff_base=diff_base,
            diff_tracked_only=diff_tracked_only,
            fail_on=fail_on,
            cache_only_index=cache_only_index,
            allow_skipped_engines=allow_skipped_engines,
            full_repo=full_repo,
            mutation_test_cmd=mutation_test_cmd,
            strict_semantic=strict_semantic,
            no_baseline=no_baseline,
            asgi_app_spec=asgi_app_spec,
            auto_targets=auto_targets,
            with_vibecheck=with_vibecheck,
            with_project_guards=with_project_guards,
            with_ci_lint=with_ci_lint,
        )


def _run_deliver_gate_inner(
    target: Path,
    *,
    lang: str = "en",
    strict_unknown: bool = True,
    require_runtime: bool = False,
    no_suppress: bool = False,
    prd: Path | None = None,
    arch: Path | None = None,
    impl: list[Path] | None = None,
    manifest: Path | None = None,
    html_targets: list[Path] | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    profile: str = "strict",
    baseline_path: Path | None = None,
    tier: str = "fast",
    diff_base: str | None = None,
    diff_tracked_only: bool = False,
    fail_on: str | None = None,
    cache_only_index: bool = False,
    allow_skipped_engines: bool = False,
    full_repo: bool = False,
    mutation_test_cmd: str | None = None,
    strict_semantic: bool = False,
    no_baseline: bool = False,
    asgi_app_spec: str | None = None,
    auto_targets: bool = True,
    with_vibecheck: bool = False,
    with_project_guards: bool = False,
    with_ci_lint: bool = True,
) -> dict[str, Any]:
    run_t0 = time.perf_counter()
    gate_timings_ms: dict[str, float] = {}
    _phase_state: list[Any] = ["setup", run_t0]

    def _switch_phase(next_phase: str) -> None:
        now_t = time.perf_counter()
        prev_name, prev_t = _phase_state
        gate_timings_ms[prev_name] = round(
            gate_timings_ms.get(prev_name, 0.0) + (now_t - prev_t) * 1000.0, 2
        )
        _phase_state[0] = next_phase
        _phase_state[1] = now_t

    root = target.resolve()
    is_single = root.is_file()
    single_ext = root.suffix.lower() if is_single else ""
    if is_single:
        gate_common_mod = _ensure_gate("gate_common")
        sec_gate_mod = _ensure_gate("sec_gate")
    else:
        _load_gates()
        gate_common_mod = gate_common
        sec_gate_mod = sec_gate
    repo_cfg = gate_common_mod.load_repo_config(root)
    merged_excludes = list(exclude_paths)
    cfg_excludes = repo_cfg.get("exclude")
    if isinstance(cfg_excludes, list):
        merged_excludes.extend(str(x) for x in cfg_excludes if isinstance(x, str))
    eff_fail_on = (fail_on or str(repo_cfg.get("fail_on") or "all")).lower()
    if eff_fail_on not in {"all", "critical"}:
        eff_fail_on = "all"
    if not no_baseline and baseline_path is None and isinstance(repo_cfg.get("baseline"), str):
        cand_bl = (root if not is_single else root.parent) / str(repo_cfg["baseline"])
        if cand_bl.is_file():
            baseline_path = cand_bl
    if diff_base is None and not full_repo and isinstance(repo_cfg.get("diff_base"), str):
        diff_base = str(repo_cfg["diff_base"])
    if diff_base and diff_base.strip().lower() == "auto":
        diff_base = _resolve_auto_diff_base(root if not is_single else root.parent)
    ignored_rules: set[str] = set()
    cfg_ignores = repo_cfg.get("ignore_rules")
    if not no_suppress and isinstance(cfg_ignores, list):
        ignored_rules = {str(x).upper() for x in cfg_ignores if isinstance(x, str)}
    failures: list[str] = []
    checked: list[str] = []
    all_findings: list[dict[str, Any]] = []
    all_unknowns: list[dict[str, Any]] = []
    l3b_partial: list[str] = []
    total_scanned = 0

    def _add_unknowns(gname: str, items: list[Any]) -> None:
        for unk in items:
            ucode = str(getattr(unk, "code", "") or getattr(unk, "rule_id", ""))
            if ucode.endswith("_NO_SCANNED_FILES"):
                continue
            all_unknowns.append(
                {
                    "gate": gname,
                    "code": ucode or "UNKNOWN",
                    "file": _norm_rel_file(str(getattr(unk, "file", ".")), root),
                    "line": int(getattr(unk, "line", 0) or 0),
                    "detail": str(getattr(unk, "detail", "") or getattr(unk, "message", "")),
                }
            )

    excludes = sec_gate_mod._normalize_excludes(merged_excludes)
    raw_profile = (
        str(repo_cfg.get("profile") or profile)
        if profile == "strict" and "profile" in repo_cfg
        else profile
    )
    eff_profile = (
        _resolve_profile(raw_profile, root, excludes)
        if not is_single
        else ("lite" if raw_profile == "auto" else raw_profile)
    )
    is_lite = eff_profile == "lite"
    # Keep strict_unknown intact unless caller explicitly passes allow-unknown
    sec_profile = "standard" if is_lite else eff_profile
    changed_lines: dict[str, set[int]] = {}
    untracked_files: set[str] = set()
    diff_active = bool(diff_base and diff_base.strip())
    diff_stats: dict[str, int] = {"added_lines": 0, "deleted_lines": 0}
    anti_cheat_findings: list[dict[str, Any]] = []
    if diff_active and diff_base is not None:
        changed_lines, untracked_files, diff_err = _collect_git_diff_hunks(
            root,
            diff_base,
            stats_out=diff_stats,
            diff_tracked_only=diff_tracked_only,
            excludes=excludes,
            anti_cheat_out=anti_cheat_findings,
        )
        if diff_err:
            return {
                "status": "FAIL",
                "passed": False,
                "scanned_files": 0,
                "checked": [],
                "failures": [diff_err],
                "findings": [],
                "unknowns": [],
                "diff_base": diff_base,
            }
        if not changed_lines and not untracked_files:
            return {
                "status": "PASS",
                "passed": True,
                "scanned_files": 0,
                "checked": [],
                "failures": [],
                "findings": [],
                "unknowns": [],
                "diff_base": diff_base,
            }

    def _keep(items: list[Any]) -> list[Any]:
        if not diff_active:
            return items
        return _filter_diff_findings(items, root, changed_lines, untracked_files)

    changed_rel_files: list[str] = []
    if diff_active:
        changed_rel_files = sorted(
            rel
            for rel in (set(changed_lines) | untracked_files)
            if (root / rel).is_file() and not sec_gate_mod._is_excluded(Path(rel), excludes)
        )
        if not changed_rel_files:
            return {
                "status": "PASS",
                "passed": True,
                "scanned_files": 0,
                "checked": [],
                "failures": [],
                "findings": [],
                "unknowns": [],
                "diff_base": diff_base,
            }
        if anti_cheat_findings:
            checked.append("diff_anti_cheat")
            all_findings.extend(anti_cheat_findings)
            failures.append(f"diff_anti_cheat: {len(anti_cheat_findings)} finding(s)")

    pre_idx = None
    _switch_phase("repo_index")
    if diff_active and any(Path(r).suffix.lower() in _CODE_EXTS for r in changed_rel_files):
        import repo_index

        diff_idx_files: list[Path] = []
        seen_idx: set[Path] = set()
        for rel in changed_rel_files:
            fp = root / rel
            if fp.suffix.lower() not in _CODE_EXTS or not fp.is_file():
                continue
            parent = fp.parent
            if parent.is_dir():
                for sib in parent.iterdir():
                    if sib.is_file() and sib.suffix.lower() in _CODE_EXTS and sib not in seen_idx:
                        seen_idx.add(sib)
                        diff_idx_files.append(sib)
        pre_idx = repo_index.build_repo_index(
            root, only_files=diff_idx_files if diff_idx_files else None
        )
    elif is_single and single_ext in {".jsx", ".tsx", ".vue"}:
        import repo_index

        pre_idx = repo_index.build_repo_index(
            root.parent, only_files=[root], cache_only=cache_only_index
        )
    elif is_single and single_ext in {
        ".py",
        ".js",
        ".ts",
        ".mjs",
        ".cjs",
        ".mts",
        ".cts",
        ".go",
        ".rs",
        ".java",
    }:
        import repo_index

        pre_idx = repo_index.build_repo_index(root.parent, cache_only=cache_only_index)
    elif not is_single and not diff_active:
        import repo_index

        pre_idx = repo_index.build_repo_index(root, cache_only=cache_only_index)

    def _scan_diff_gate(
        gate_mod: Any,
        *,
        exts: set[str] | None = None,
        extra_kwargs: dict[str, Any] | None = None,
    ) -> tuple[int, list[Any], list[Any], bool]:
        scanned = 0
        collected: list[Any] = []
        collected_unknowns: list[Any] = []
        had_error = False
        kw: dict[str, Any] = {
            "lang": lang,
            "baseline_path": None,
            "no_suppress": no_suppress,
        }
        if extra_kwargs:
            kw.update(extra_kwargs)
        for rel in changed_rel_files:
            fp = root / rel
            if exts is not None and fp.suffix.lower() not in exts:
                continue
            rep = gate_mod.check_path_report(fp, **kw)
            if getattr(rep, "status", "") == "ERROR":
                had_error = True
                continue
            scanned += int(getattr(rep, "scanned_files", 0) or 0)
            for item in getattr(rep, "findings", []):
                if dataclasses.is_dataclass(item):
                    item = dataclasses.replace(item, file=rel)
                else:
                    try:
                        item.file = rel
                    except AttributeError:
                        pass
                collected.append(item)
            for unk in getattr(rep, "unknowns", []):
                ucode = str(getattr(unk, "code", "") or getattr(unk, "rule_id", ""))
                if ucode.endswith("_NO_SCANNED_FILES"):
                    continue
                if dataclasses.is_dataclass(unk):
                    unk = dataclasses.replace(unk, file=rel)
                collected_unknowns.append(unk)
        kept_findings = _keep(collected)
        if baseline_path is not None and kept_findings:
            bl_map = gate_common_mod.load_baseline(baseline_path, expected_root=root.name)
            kept_findings, _ = gate_common_mod.filter_baseline(kept_findings, bl_map)
        return scanned, kept_findings, _keep(collected_unknowns), had_error

    changed_doc_files = (
        {
            r
            for r in changed_rel_files
            if (r == "docs" or r.startswith("docs/")) and r.endswith(".md")
        }
        if diff_active
        else None
    )
    _switch_phase("doc_gate")
    has_doc_index = _has_exact_doc_index(root)
    if (
        not is_lite
        and (root / "docs").is_dir()
        and (has_doc_index or no_suppress)
        and (not diff_active or bool(changed_doc_files))
    ):
        checked.append("doc_gate")
        doc_findings = _keep(
            doc_gate.check_repo(
                root,
                lang=lang,
                exclude_paths=exclude_paths,
                baseline_path=baseline_path,
                no_suppress=no_suppress,
                only_files=changed_doc_files,
            )
        )
        if diff_active and changed_doc_files is not None:
            total_scanned += len(changed_doc_files)
        else:
            total_scanned += sum(
                1
                for p in (root / "docs").rglob("*.md")
                if not sec_gate._is_excluded(p.relative_to(root), excludes)
            )
        all_findings.extend(_finding_to_dict("doc_gate", f, root) for f in doc_findings)
        if doc_findings:
            failures.append(f"doc_gate: {len(doc_findings)} finding(s){_fmt_sample(doc_findings)}")

    if (
        not is_lite
        and diff_active
        and (root / "docs").is_dir()
        and (has_doc_index or no_suppress)
        and changed_rel_files
    ):
        affected_docs = doc_gate.find_affected_docs(root, changed_rel_files)
        changed_doc_set = changed_doc_files or set()
        stale_affected = [
            doc_gate.Finding(
                "AFFECTED_DOC_STALE",
                "warning",
                aff_doc,
                1,
                "Source files changed without updating doc",
                ", ".join(changed_rel_files[:3]),
            )
            for aff_doc in affected_docs
            if aff_doc not in changed_doc_set and not sec_gate._is_excluded(Path(aff_doc), excludes)
        ]
        if stale_affected:
            if "doc_gate" not in checked:
                checked.append("doc_gate")
            all_findings.extend(_finding_to_dict("doc_gate", f, root) for f in stale_affected)
            failures.append(
                f"doc_gate: {len(stale_affected)} affected doc(s) not updated"
                f"{_fmt_sample(stale_affected)}"
            )

    run_ui = (not is_single) or single_ext in {
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".vue",
        ".jsx",
        ".tsx",
        ".ts",
        ".js",
        ".mjs",
        ".mts",
        ".cjs",
    }
    _switch_phase("ui_gate")
    if run_ui:
        ui_gate_mod = _ensure_gate("ui_gate")
        checked.append("ui_gate")
    if run_ui and diff_active:
        ui_scanned, ui_findings, ui_unknowns, ui_err = _scan_diff_gate(
            ui_gate_mod,
            exts=ui_gate_mod.UI_EXTENSIONS,
        )
        total_scanned += ui_scanned
        all_findings.extend(_finding_to_dict("ui_gate", f, root) for f in ui_findings)
        if ui_err:
            failures.append("ui_gate: ERROR")
        elif ui_findings or (strict_unknown and ui_unknowns):
            _add_unknowns("ui_gate", ui_unknowns)
            failures.append(
                f"ui_gate: {len(ui_findings)} finding(s), {len(ui_unknowns)} unknown(s)"
                f"{_fmt_sample(ui_findings)}"
            )
        elif ui_unknowns:
            _add_unknowns("ui_gate", ui_unknowns)
    elif run_ui:
        ui_rep = ui_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
        )
        no_ui = len(ui_rep.unknowns) == 1 and ui_rep.unknowns[0].rule_id == "UI_NO_SCANNED_FILES"
        if no_ui and "ui_gate" in checked:
            checked.remove("ui_gate")
        if not no_ui:
            total_scanned += 1
        ui_findings = _keep(ui_rep.findings)
        all_findings.extend(_finding_to_dict("ui_gate", f, root) for f in ui_findings)
        if ui_rep.status == "ERROR":
            failures.append("ui_gate: ERROR")
        elif not no_ui and (ui_findings or (strict_unknown and ui_rep.unknowns)):
            _add_unknowns("ui_gate", ui_rep.unknowns)
            failures.append(
                f"ui_gate: {len(ui_findings)} finding(s), {len(ui_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(ui_findings)}"
            )
        elif not no_ui and ui_rep.unknowns:
            _add_unknowns("ui_gate", ui_rep.unknowns)

    run_be = (not is_single) or single_ext in {
        ".py",
        ".js",
        ".ts",
        ".mjs",
        ".cjs",
        ".mts",
        ".cts",
        ".go",
        ".rs",
    }
    _switch_phase("be_gate")
    if run_be:
        be_gate_mod = _ensure_gate("be_gate")
        checked.append("be_gate")
    if run_be and diff_active:
        be_scanned, be_findings, be_unknowns, be_err = _scan_diff_gate(
            be_gate_mod,
            exts={
                ".py",
                ".js",
                ".ts",
                ".mjs",
                ".cjs",
                ".mts",
                ".cts",
                ".go",
                ".rs",
            },
            extra_kwargs={"pre_index": pre_idx},
        )
        total_scanned += be_scanned
        all_findings.extend(_finding_to_dict("be_gate", f, root) for f in be_findings)
        if be_err:
            failures.append("be_gate: ERROR")
        elif be_findings or (strict_unknown and be_unknowns):
            _add_unknowns("be_gate", be_unknowns)
            failures.append(
                f"be_gate: {len(be_findings)} finding(s), {len(be_unknowns)} unknown(s)"
                f"{_fmt_sample(be_findings)}"
            )
        elif be_unknowns:
            _add_unknowns("be_gate", be_unknowns)
    elif run_be:
        be_rep = be_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
            pre_index=pre_idx,
        )
        total_scanned += be_rep.scanned_files
        be_findings = _keep(be_rep.findings)
        all_findings.extend(_finding_to_dict("be_gate", f, root) for f in be_findings)
        if be_rep.status == "ERROR":
            failures.append("be_gate: ERROR")
        elif be_rep.scanned_files > 0 and (be_findings or (strict_unknown and be_rep.unknowns)):
            _add_unknowns("be_gate", be_rep.unknowns)
            failures.append(
                f"be_gate: {len(be_findings)} finding(s), {len(be_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(be_findings)}"
            )
        elif be_rep.scanned_files > 0 and be_rep.unknowns:
            _add_unknowns("be_gate", be_rep.unknowns)

    run_sec = (not is_single) or single_ext in {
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
        ".yml",
        ".yaml",
        ".sh",
        ".bash",
        ".json",
        ".pth",
        ".txt",
        ".toml",
        ".lock",
        ".md",
    }
    _switch_phase("sec_gate")
    if run_sec:
        checked.append("sec_gate")
    if run_sec and diff_active:
        sec_scanned, sec_findings, sec_unknowns, sec_err = _scan_diff_gate(
            sec_gate_mod,
            exts={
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
                ".yml",
                ".yaml",
                ".md",
            },
            extra_kwargs={"profile": sec_profile, "pre_index": pre_idx},
        )
        total_scanned += sec_scanned
        all_findings.extend(_finding_to_dict("sec_gate", f, root) for f in sec_findings)
        if sec_err:
            failures.append("sec_gate: ERROR")
        elif sec_findings or (strict_unknown and sec_unknowns):
            _add_unknowns("sec_gate", sec_unknowns)
            failures.append(
                f"sec_gate: {len(sec_findings)} finding(s), {len(sec_unknowns)} unknown(s)"
                f"{_fmt_sample(sec_findings)}"
            )
        elif sec_unknowns:
            _add_unknowns("sec_gate", sec_unknowns)
    elif run_sec:
        sec_rep = sec_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            profile=sec_profile,
            no_suppress=no_suppress,
            baseline_path=baseline_path,
            pre_index=pre_idx,
        )
        total_scanned += sec_rep.scanned_files
        no_sec = len(sec_rep.unknowns) == 1 and sec_rep.unknowns[0].code == "SEC_NO_SCANNED_FILES"
        sec_findings = _keep(sec_rep.findings)
        all_findings.extend(_finding_to_dict("sec_gate", f, root) for f in sec_findings)
        if sec_rep.status == "ERROR":
            failures.append("sec_gate: ERROR")
        elif not no_sec and (sec_findings or (strict_unknown and sec_rep.unknowns)):
            _add_unknowns("sec_gate", sec_rep.unknowns)
            failures.append(
                f"sec_gate: {len(sec_findings)} finding(s), {len(sec_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(sec_findings)}"
            )
        elif not no_sec and sec_rep.unknowns:
            _add_unknowns("sec_gate", sec_rep.unknowns)

    has_db_artifacts = is_lite and (
        is_single
        or (root / "migrations").is_dir()
        or any(
            p.suffix.lower() in {".sql", ".prisma"}
            for p in gate_common_mod.walk_files_pruned(root, sec_gate_mod.SKIP_DIRS)
        )
    )
    run_db = (not is_single and (not is_lite or has_db_artifacts)) or single_ext in {
        ".py",
        ".sql",
        ".prisma",
        ".ts",
        ".js",
    }
    _switch_phase("db_gate")
    if run_db:
        db_gate_mod = _ensure_gate("db_gate")
        checked.append("db_gate")
    if run_db and diff_active:
        db_scanned, db_findings, db_unknowns, db_err = _scan_diff_gate(
            db_gate_mod, exts={".py", ".sql", ".prisma", ".ts", ".js"}
        )
        total_scanned += db_scanned
        all_findings.extend(_finding_to_dict("db_gate", f, root) for f in db_findings)
        if db_err:
            failures.append("db_gate: ERROR")
        elif db_findings or (strict_unknown and db_unknowns):
            failures.append(
                f"db_gate: {len(db_findings)} finding(s), {len(db_unknowns)} unknown(s)"
                f"{_fmt_sample(db_findings)}"
            )
    elif run_db:
        db_rep = db_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
        )
        total_scanned += db_rep.scanned_files
        no_db = len(db_rep.unknowns) == 1 and db_rep.unknowns[0].code == "DB_NO_SCANNED_FILES"
        db_findings = _keep(db_rep.findings)
        all_findings.extend(_finding_to_dict("db_gate", f, root) for f in db_findings)
        if db_rep.status == "ERROR":
            failures.append("db_gate: ERROR")
        elif not no_db and (db_findings or (strict_unknown and db_rep.unknowns)):
            failures.append(
                f"db_gate: {len(db_findings)} finding(s), {len(db_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(db_findings)}",
            )

    run_test = ((not is_single) and not is_lite) or (
        single_ext in {".py", ".js", ".ts", ".jsx", ".tsx"}
        and ("test" in root.name.lower() or "spec" in root.name.lower())
    )
    _switch_phase("test_gate")
    if run_test:
        test_gate_mod = _ensure_gate("test_gate")
        checked.append("test_gate")
    if run_test and diff_active:
        test_scanned, test_findings, test_unknowns, test_err = _scan_diff_gate(
            test_gate_mod, exts={".py", ".js", ".ts", ".jsx", ".tsx"}
        )
        total_scanned += test_scanned
        all_findings.extend(_finding_to_dict("test_gate", f, root) for f in test_findings)
        if test_err:
            failures.append("test_gate: ERROR")
        elif test_findings or (strict_unknown and test_unknowns):
            failures.append(
                f"test_gate: {len(test_findings)} finding(s), {len(test_unknowns)} unknown(s)"
                f"{_fmt_sample(test_findings)}"
            )
    elif run_test:
        test_rep = test_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
        )
        total_scanned += test_rep.scanned_files
        no_test = (
            len(test_rep.unknowns) == 1 and test_rep.unknowns[0].code == "TEST_NO_SCANNED_FILES"
        )
        test_findings = _keep(test_rep.findings)
        all_findings.extend(_finding_to_dict("test_gate", f, root) for f in test_findings)
        if test_rep.status == "ERROR":
            failures.append("test_gate: ERROR")
        elif not no_test and (test_findings or (strict_unknown and test_rep.unknowns)):
            failures.append(
                f"test_gate: {len(test_findings)} finding(s), {len(test_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(test_findings)}"
            )

    run_ai = ((not is_single) and not is_lite) or single_ext in {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
    }
    _switch_phase("ai_gate")
    if run_ai:
        ai_gate_mod = _ensure_gate("ai_gate")
        checked.append("ai_gate")
    if run_ai and diff_active:
        ai_scanned, ai_findings, ai_unknowns, ai_err = _scan_diff_gate(
            ai_gate_mod, exts={".py", ".ts", ".tsx", ".js", ".jsx"}
        )
        total_scanned += ai_scanned
        all_findings.extend(_finding_to_dict("ai_gate", f, root) for f in ai_findings)
        if ai_err:
            failures.append("ai_gate: ERROR")
        elif ai_findings or (strict_unknown and ai_unknowns):
            failures.append(
                f"ai_gate: {len(ai_findings)} finding(s), {len(ai_unknowns)} unknown(s)"
                f"{_fmt_sample(ai_findings)}"
            )
    elif run_ai:
        ai_rep = ai_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
        )
        total_scanned += ai_rep.scanned_files
        no_ai = len(ai_rep.unknowns) == 1 and ai_rep.unknowns[0].code == "AI_NO_SCANNED_FILES"
        ai_findings = _keep(ai_rep.findings)
        all_findings.extend(_finding_to_dict("ai_gate", f, root) for f in ai_findings)
        if ai_rep.status == "ERROR":
            failures.append("ai_gate: ERROR")
        elif not no_ai and (ai_findings or (strict_unknown and ai_rep.unknowns)):
            failures.append(
                f"ai_gate: {len(ai_findings)} finding(s), {len(ai_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(ai_findings)}"
            )

    run_rel = ((not is_single) and not is_lite) or (
        is_single
        and (
            single_ext in {".yml", ".yaml", ".json", ".toml", ".sh", ".ps1", ""}
            or root.name == "Dockerfile"
        )
    )
    _switch_phase("rel_gate")
    if run_rel:
        rel_gate_mod = _ensure_gate("rel_gate")
        checked.append("rel_gate")
    if run_rel and diff_active:
        rel_scanned, rel_findings, rel_unknowns, rel_err = _scan_diff_gate(
            rel_gate_mod,
            exts={
                ".yml",
                ".yaml",
                ".json",
                ".toml",
                ".sh",
                ".ps1",
                "",
                ".py",
                ".ts",
                ".tsx",
                ".js",
                ".jsx",
                ".md",
            },
        )
        total_scanned += rel_scanned
        all_findings.extend(_finding_to_dict("rel_gate", f, root) for f in rel_findings)
        if rel_err:
            failures.append("rel_gate: ERROR")
        elif rel_findings or (strict_unknown and rel_unknowns):
            failures.append(
                f"rel_gate: {len(rel_findings)} finding(s), {len(rel_unknowns)} unknown(s)"
                f"{_fmt_sample(rel_findings)}"
            )
    elif run_rel:
        rel_rep = rel_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
        )
        total_scanned += rel_rep.scanned_files
        no_rel = len(rel_rep.unknowns) == 1 and rel_rep.unknowns[0].code == "REL_NO_SCANNED_FILES"
        rel_findings = _keep(rel_rep.findings)
        all_findings.extend(_finding_to_dict("rel_gate", f, root) for f in rel_findings)
        if rel_rep.status == "ERROR":
            failures.append("rel_gate: ERROR")
        elif not no_rel and (rel_findings or (strict_unknown and rel_rep.unknowns)):
            failures.append(
                f"rel_gate: {len(rel_findings)} finding(s), {len(rel_rep.unknowns)} unknown(s)"
                f"{_fmt_sample(rel_findings)}"
            )

    _switch_phase("contract_gate")
    if not is_lite and (
        (not is_single and not diff_active)
        or (diff_active and any(_is_contract_relevant_rel(r) for r in changed_rel_files))
    ):
        contract_gate_mod = _ensure_gate("contract_gate")
        checked.append("contract_gate")
        contract_rep = contract_gate_mod.check_path_report(
            root,
            lang=lang,
            exclude_paths=merged_excludes,
            baseline_path=baseline_path,
            no_suppress=no_suppress,
        )
        if not diff_active:
            total_scanned += contract_rep.scanned_files
        contract_findings = _keep(contract_rep.findings)
        all_findings.extend(_finding_to_dict("contract_gate", f, root) for f in contract_findings)
        if contract_rep.status == "ERROR":
            failures.append("contract_gate: ERROR")
        elif contract_rep.scanned_files > 0 and (
            contract_findings or (strict_unknown and not diff_active and contract_rep.unknowns)
        ):
            failures.append(
                f"contract_gate: {len(contract_findings)} finding(s), "
                f"{len(contract_rep.unknowns)} unknown(s){_fmt_sample(contract_findings)}"
            )

    _switch_phase("handoff_gate")
    if prd is None and arch is None:
        auto_prd, auto_arch, auto_manifest, auto_err = _auto_discover_handoff(root)
        if auto_err:
            checked.append("handoff_gate")
            failures.append(f"handoff_gate: {auto_err}")
        elif auto_prd is not None and auto_arch is not None:
            prd, arch = auto_prd, auto_arch
            if manifest is None:
                manifest = auto_manifest
    if (prd is not None) != (arch is not None):
        checked.append("handoff_gate")
        failures.append("handoff_gate: --prd and --arch must both be provided")
    elif prd is not None and arch is not None:
        checked.append("handoff_gate")
        t_paths = [d for d in (root / "tests", root / "test") if d.is_dir()]
        hf = handoff_gate.check_handoff(
            prd,
            arch,
            impl or [],
            manifest,
            test_paths=t_paths,
            baseline_path=baseline_path,
            baseline_root=root.name,
        )
        for h_item in hf.get("findings", []):
            all_findings.append(
                {
                    "gate": "handoff_gate",
                    "rule_id": str(h_item.get("rule_id", "HANDOFF_GATE")),
                    "severity": str(h_item.get("severity", "error")).upper(),
                    "file": _norm_rel_file(str(h_item.get("file", "")), root),
                    "line": 1,
                    "message": str(h_item.get("detail", "")),
                    "detail": str(h_item.get("detail", "")),
                }
            )
        if not hf.get("passed"):
            failures.append(
                f"handoff_gate: {hf.get('status')} ({len(hf.get('findings', []))} finding(s))"
            )

    mig_relevant = (not diff_active) or any(
        Path(r).suffix.lower() in {".sql", ".prisma"}
        or "migrations" in {part.lower() for part in Path(r).parts}
        for r in changed_rel_files
    )
    if (root / "migrations").is_dir() and mig_relevant:
        checked.append("l3b_migration_replay")
        mig_res = l3b_runner.probe_sqlite_migrations(root)
        if mig_res.status == "FAIL":
            failures.append(f"l3b_migration_replay: {mig_res.detail}")

    if require_runtime:
        checked.append("ui_runtime_probe")
        resolved_htmls = list(html_targets or [])
        if not resolved_htmls:
            for cand in gate_common.walk_files_pruned(
                root, {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
            ):
                if cand.is_file() and cand.suffix.lower() in {".html", ".htm"}:
                    rel_html = cand.relative_to(root).as_posix()
                    if rel_html.startswith("evals/canaries/ui-slop-before/"):
                        continue
                    if not sec_gate_mod._is_excluded(cand.relative_to(root), excludes):
                        resolved_htmls.append(cand)
        if not resolved_htmls:
            failures.append("ui_runtime_probe: --require-runtime specified without --html target")
        else:
            for html_item in resolved_htmls:
                h_str = str(html_item)
                if h_str.startswith(("http://", "https://")):
                    label = h_str
                    target_arg = h_str
                else:
                    html_p = Path(h_str)
                    label = html_p.name
                    if not html_p.is_file():
                        failures.append(f"ui_runtime_probe({label}): MISSING_FILE")
                        continue
                    target_arg = str(html_p)
                try:
                    pr = ui_runtime_probe.probe_target(target_arg, require_runtime=True)
                except OSError as exc:
                    failures.append(f"ui_runtime_probe({label}): ERROR ({exc})")
                    continue
                if pr.get("status") == "SKIPPED_MISSING_RUNTIME" or not pr.get("passed"):
                    failures.append(f"ui_runtime_probe({label}): {pr.get('status')}")

    if auto_targets and not is_single and diff_active and changed_rel_files:
        _run_auto_target_regressions(
            root,
            changed_rel_files,
            require_runtime=require_runtime,
            checked=checked,
            failures=failures,
            switch_phase=_switch_phase,
        )

    if tier in {"full", "heavy"}:
        checked.append("l3b_runner")
        l3b_rep = l3b_runner.run_l3b(
            root, require_runtime=require_runtime, allow_skipped=allow_skipped_engines
        )
        l3b_partial = sorted(
            {
                str(r.get("engine", ""))
                for r in l3b_rep.get("results", [])
                if isinstance(r, dict)
                and r.get("status") == "SKIPPED_MISSING_RUNTIME"
                and r.get("engine")
            }
        )
        if not l3b_rep.get("passed"):
            st = l3b_rep.get("status")
            if st == "SKIPPED_MISSING_RUNTIME" and l3b_partial:
                miss = ", ".join(l3b_partial)
                failures.append(
                    f"l3b_runner: {st} (missing: {miss}, pass --allow-skipped-engines to allow)"
                )
            else:
                failures.append(f"l3b_runner: {st}")
    if tier == "heavy":
        import heavy_sandbox

        checked.append("heavy_sandbox")
        heavy_changed = list(changed_rel_files)
        if not heavy_changed and not diff_active:
            try:
                gp = _run_git(
                    ["git", "diff", "--name-only", "HEAD~1", "HEAD"],
                    cwd=root,
                    timeout=2.0,
                )
                if gp.returncode == 0:
                    heavy_changed = [ln.strip() for ln in gp.stdout.splitlines() if ln.strip()]
            except (OSError, subprocess.TimeoutExpired):
                pass
        hs_rep = heavy_sandbox.run_heavy_sandbox(
            root,
            changed_files=heavy_changed,
            require_runtime=require_runtime,
        )
        if not hs_rep.get("passed"):
            failures.extend(f"heavy_sandbox: {m}" for m in hs_rep.get("failures", []))
        if mutation_test_cmd:
            import mutation_probe

            checked.append("mutation_probe")
            mut_targets = [f for f in heavy_changed if f.endswith(".py")] or None
            mut_rep = mutation_probe.run_mutation_probe(
                root,
                mutation_test_cmd,
                target_files=mut_targets,
            )
            if not mut_rep.passed:
                failures.append(f"mutation_probe: {mut_rep.detail}")

    if total_scanned == 0 and strict_unknown and not diff_active and not failures:
        failures.append("no_scannable_files: 0 files scanned across all gates")

    all_warnings: list[dict[str, Any]] = []
    if diff_active:
        added_n = diff_stats["added_lines"]
        deleted_n = diff_stats["deleted_lines"]
        if len(changed_rel_files) > 15 or (added_n > 400 and added_n > deleted_n * 4):
            all_warnings.append(
                {
                    "gate": "deliver_gate",
                    "rule_id": "DIFF_BLOAT_WARNING",
                    "severity": "warning",
                    "file": ".",
                    "line": 1,
                    "message": (
                        "Diff exceeds reviewability budget; split PR or delete superseded code"
                    ),
                    "detail": f"{len(changed_rel_files)} files, +{added_n}/-{deleted_n} lines",
                }
            )
    if ignored_rules:
        all_findings = [
            f for f in all_findings if str(f.get("rule_id", "")).upper() not in ignored_rules
        ]
        rebuilt_failures: list[str] = []
        filterable_gates = {
            "doc_gate",
            "ui_gate",
            "be_gate",
            "sec_gate",
            "db_gate",
            "test_gate",
            "ai_gate",
            "rel_gate",
            "contract_gate",
            "handoff_gate",
            "diff_anti_cheat",
        }
        for item in failures:
            gname = item.split(":", 1)[0].strip()
            if gname not in filterable_gates or ": ERROR" in item:
                rebuilt_failures.append(item)
                continue
            rem_f = [f for f in all_findings if f.get("gate") == gname]
            rem_u = [u for u in all_unknowns if u.get("gate") == gname]
            if not rem_f and (not strict_unknown or not rem_u):
                continue
            if gname in {"diff_anti_cheat", "doc_gate"}:
                rebuilt_failures.append(f"{gname}: {len(rem_f)} finding(s)")
            else:
                rebuilt_failures.append(
                    f"{gname}: {len(rem_f)} finding(s), {len(rem_u)} unknown(s)"
                )
        failures = rebuilt_failures
    critical_prefixes = (
        "SEC_",
        "DB_",
        "BE_AUTH_",
        "BE_SUBPROCESS_",
        "BE_HARDCODED_",
        "DIFF_ANTI_CHEAT",
        "HANDOFF_",
    )
    non_blocking_warnings: list[str] = []
    if eff_fail_on == "critical":
        crit_findings = [
            f
            for f in all_findings
            if str(f.get("rule_id", "")).upper().startswith(critical_prefixes)
        ]
        crit_failures = [
            item
            for item in failures
            if any(
                item.startswith(pfx)
                for pfx in (
                    "sec_gate:",
                    "db_gate:",
                    "diff_anti_cheat:",
                    "handoff_gate:",
                    "l3b_runner:",
                    "l3b_migration_replay:",
                    "no_scannable_files:",
                )
            )
            or "ERROR" in item
        ]
        crit_set = set(crit_failures)
        non_blocking_warnings = [item for item in failures if item not in crit_set]
        failures = crit_failures
        passed = len(crit_findings) == 0 and len(crit_failures) == 0
    else:
        passed = len(failures) == 0
    owners_summary: dict[str, int] = {}
    codeowners_rules = _load_codeowners(root)
    if codeowners_rules and all_findings:
        for item in all_findings:
            matched_owners = _match_codeowner(str(item.get("file", "")), codeowners_rules)
            if matched_owners:
                item["owners"] = matched_owners
                for own in matched_owners:
                    owners_summary[own] = owners_summary.get(own, 0) + 1
    _switch_phase("post_gates")
    semantic_summary: dict[str, Any] = {}
    if strict_semantic or isinstance(repo_cfg.get("semantic_providers"), dict):
        import semantic_providers

        sem_rep = semantic_providers.run_all_semantic_providers(
            root if not is_single else root.parent,
            repo_cfg,
            strict_semantic=strict_semantic,
        )
        semantic_summary = sem_rep.get("providers") or {}
        if semantic_summary:
            checked.append("semantic_providers")
        for sf in sem_rep.get("findings") or []:
            all_findings.append(sf)
        for sfail in sem_rep.get("failures") or []:
            failures.append(sfail)
            passed = False
        for spart in sem_rep.get("partial_engines") or []:
            if spart not in l3b_partial:
                l3b_partial.append(spart)
    vibecheck_summary: dict[str, Any] | None = None
    run_vibecheck = (
        (not is_single and (with_vibecheck or bool(repo_cfg.get("vibecheck", False))))
        or (is_single and with_vibecheck)
    )
    if run_vibecheck:
        _switch_phase("vibecheck")
        vc_kwargs: dict[str, Any] = {"profile": eff_profile}
        if diff_active and not is_single:
            base_spec = diff_base.strip() if diff_base is not None else ""
            if base_spec and base_spec.upper() != "HEAD":
                vc_kwargs["diff_base"] = base_spec
            else:
                vc_kwargs["changed_only"] = True
        vc_rep = _run_vibecheck_preflight(root, **vc_kwargs)
        if vc_rep is None or vc_rep.get("_error"):
            err_msg = (vc_rep or {}).get("_error") or "vibecheck unavailable"
            non_blocking_warnings.append(f"vibecheck skipped: {err_msg}")
            vibecheck_summary = {"passed": False, "error": err_msg}
        else:
            checked.append("vibecheck")
            existing_exact: set[tuple[str, int, str]] = set()
            existing_by_loc: dict[tuple[str, int], list[dict[str, Any]]] = {}
            for item in all_findings:
                i_file = _norm_rel_finding_path(str(item.get("file", "")), root)
                i_line = int(item.get("line", 0) or 0)
                i_rule = str(item.get("rule_id", ""))
                existing_exact.add((i_file, i_line, i_rule))
                existing_by_loc.setdefault((i_file, i_line), []).append(item)
            vc_added = 0
            vc_blocking_added = 0
            vc_deduped = 0
            for vcf in vc_rep.get("findings") or []:
                v_file = _norm_rel_finding_path(str(vcf.get("file", "")), root)
                v_line = int(vcf.get("line", 0) or 0)
                v_rule_id = str(vcf.get("rule_id", "VC_UNKNOWN"))
                v_prompt = str(vcf.get("fix_prompt", "")).strip()
                if (v_file, v_line, v_rule_id) in existing_exact:
                    vc_deduped += 1
                    continue
                aliases = _VIBECHECK_RULE_ALIASES.get(v_rule_id, frozenset())
                matched_existing = [
                    item
                    for item in existing_by_loc.get((v_file, v_line), [])
                    if str(item.get("rule_id", "")) in aliases
                ]
                if matched_existing:
                    for item in matched_existing:
                        if v_prompt and not item.get("fix_prompt"):
                            item["fix_prompt"] = v_prompt
                        if v_prompt and not item.get("detail"):
                            item["detail"] = v_prompt
                    vc_deduped += 1
                    continue
                existing_exact.add((v_file, v_line, v_rule_id))
                v_sev = str(vcf.get("severity", "high"))
                new_item: dict[str, Any] = {
                    "gate": "vibecheck",
                    "rule_id": v_rule_id,
                    "severity": v_sev,
                    "file": v_file,
                    "line": v_line,
                    "message": str(vcf.get("summary", "")),
                    "detail": v_prompt,
                }
                if v_prompt:
                    new_item["fix_prompt"] = v_prompt
                all_findings.append(new_item)
                existing_by_loc.setdefault((v_file, v_line), []).append(new_item)
                vc_added += 1
                if eff_fail_on != "critical" or v_sev.lower() in {"critical", "high"}:
                    vc_blocking_added += 1
            if vc_blocking_added:
                failures.append(f"vibecheck: {vc_blocking_added} finding(s)")
                passed = False
            if vc_added > vc_blocking_added:
                non_blocking_warnings.append(
                    f"vibecheck: {vc_added - vc_blocking_added} non-critical finding(s)"
                )
            vibecheck_summary = {
                "passed": (
                    (vc_blocking_added == 0)
                    if eff_fail_on == "critical"
                    else (bool(vc_rep.get("passed", True)) and vc_blocking_added == 0)
                ),
                "schema_version": vc_rep.get("schema_version"),
                "profile": vc_rep.get("profile", "fast"),
                "scanned_files": vc_rep.get("scanned_files", 0),
                "added_findings": vc_added,
                "deduped_findings": vc_deduped,
                "project_guards": vc_rep.get("project_guards", []),
            }
    guard_results: list[dict[str, Any]] = []
    if not is_single and (with_project_guards or bool(repo_cfg.get("run_project_guards", False))):
        guard_results = _run_configured_project_guards(root, repo_cfg)
        if guard_results:
            checked.append("project_guards")
            for gr in guard_results:
                if not gr.get("passed"):
                    failures.append(f"project_guards: {gr['name']} failed (exit {gr['exit_code']})")
                    passed = False
    ci_lint_results: list[dict[str, Any]] = []
    eff_ci_lint = with_ci_lint and bool(repo_cfg.get("ci_lint", True))
    if not is_single and eff_ci_lint:
        vc_ci_lints = [
            g
            for g in (vibecheck_summary or {}).get("project_guards", [])
            if isinstance(g, dict) and g.get("kind") == "ci-lint" and g.get("command")
        ]
        ci_lint_guards = vc_ci_lints or _detect_ci_lint_commands(root)
        if ci_lint_guards:
            ci_lint_results, ci_lint_warnings = _run_ci_lint_guards(root, ci_lint_guards)
            non_blocking_warnings.extend(ci_lint_warnings)
            if ci_lint_results:
                checked.append("ci_lint")
                for cr in ci_lint_results:
                    if not cr.get("passed"):
                        failures.append(
                            f"ci_lint: {cr['name']} failed (exit {cr['exit_code']})"
                        )
                        passed = False
    _switch_phase("finalize")
    all_findings = gate_common_mod.dedupe_finding_dicts(all_findings)
    out_status = "PARTIAL_PASS" if (passed and l3b_partial) else ("PASS" if passed else "FAIL")
    out: dict[str, Any] = {
        "status": out_status,
        "passed": passed,
        "fail_on": eff_fail_on,
        "scanned_files": total_scanned,
        "checked": checked,
        "failures": failures,
        "findings": all_findings,
        "unknowns": all_unknowns,
        "gate_timings_ms": gate_timings_ms,
        "total_ms": round((time.perf_counter() - run_t0) * 1000.0, 2),
    }
    if vibecheck_summary is not None:
        out["vibecheck"] = vibecheck_summary
    if guard_results:
        out["project_guards"] = guard_results
    if ci_lint_results:
        out["ci_lint"] = ci_lint_results
    if semantic_summary:
        out["semantic_providers"] = semantic_summary
    merged_warnings: list[Any] = []
    if all_warnings:
        merged_warnings.extend(all_warnings)
    if non_blocking_warnings:
        merged_warnings.extend(non_blocking_warnings)
    if merged_warnings:
        out["warnings"] = merged_warnings
    if l3b_partial:
        out["skipped_engines"] = l3b_partial
    if owners_summary:
        out["owners_summary"] = dict(sorted(owners_summary.items(), key=lambda kv: (-kv[1], kv[0])))
    if diff_active:
        out["diff_base"] = diff_base
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="deliver_gate",
        description="Unified pre-delivery gate and BND-01 host hook boundary.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    init_p = sub.add_parser(
        "init", help="One-command setup: host hooks, .dev-skills.json, and sealed baseline."
    )
    init_p.add_argument("target", nargs="?", default=".")
    init_p.add_argument(
        "--host", choices=["auto", "claude", "codex", "cursor", "all"], default="auto"
    )
    init_p.add_argument(
        "--local", action="store_true", help="Write local python hook path instead of uvx."
    )
    init_p.add_argument(
        "--no-baseline", action="store_true", help="Skip sealing existing findings."
    )
    init_p.add_argument(
        "--refresh",
        action="store_true",
        help="Refresh .dev-skills-baseline.json without rewriting host hooks.",
    )
    init_p.add_argument(
        "--daemon-port",
        type=int,
        default=None,
        help="Persist localhost deliver_daemon port into .dev-skills.json.",
    )
    ai_p = sub.add_parser("audit-ignores", help="Audit expiring gate-ignore exemptions.")
    ai_p.add_argument("target", nargs="?", default=Path("."), type=Path)
    ai_p.add_argument("--days", type=int, default=14)
    ai_p.add_argument("--format", choices=["text", "json"], default="text")
    doc_p = sub.add_parser(
        "doctor",
        help="Verify fail-closed hook guards, timeouts, and readiness.",
    )
    doc_p.add_argument("target", nargs="?", default=Path("."), type=Path)
    doc_p.add_argument("--format", choices=["text", "json"], default="text")
    serve_p = sub.add_parser("serve", help="Run localhost incremental scan daemon.")
    serve_p.add_argument("target", type=Path, nargs="?", default=Path("."))
    serve_p.add_argument("--port", type=int, default=0)
    serve_p.add_argument("--idle-ttl", type=float, default=1800.0)
    serve_p.add_argument("--state-file", type=Path, default=None)
    intake_p = sub.add_parser(
        "intake", help="Record semantic task intake and inject model-selected skills."
    )
    intake_p.add_argument("target", type=Path, nargs="?", default=Path("."))
    intake_p.add_argument("--session-id", required=True)
    intake_p.add_argument("--risk", choices=["low", "high"], default="low")
    intake_p.add_argument(
        "--mode",
        choices=["normal", "surgical", "rush", "strict", "overhaul"],
        default="normal",
    )
    intake_p.add_argument("--domains", default="", help="Comma-separated skill domains (max 2).")
    intake_p.add_argument("--awaiting-confirm", action="store_true")
    for name in ("check", "hook"):
        p = sub.add_parser(name)
        p.add_argument("target", type=Path, nargs="?", default=Path("."))
        p.add_argument("--lang", choices=["zh-CN", "en"], default="en")
        p.add_argument(
            "--format",
            choices=["text", "json", "sarif", "markdown", "agent"],
            default="text",
        )
        p.add_argument("--sarif-out", type=Path, default=None)
        p.add_argument("--summary-out", type=Path, default=None)
        p.add_argument(
            "--telemetry-out",
            type=Path,
            default=None,
            help="Append JSONL rule hit telemetry records to file.",
        )
        p.add_argument(
            "--output",
            type=Path,
            default=None,
            help="Write formatted output (--format) to file as UTF-8.",
        )
        p.add_argument("--diff-base", type=str, default=None)
        p.add_argument("--diff-tracked-only", action="store_true")
        p.add_argument("--allow-unknown", action="store_true")
        p.add_argument("--no-suppress", action="store_true")
        p.add_argument("--require-runtime", action="store_true")
        p.add_argument("--allow-skipped-engines", action="store_true")
        p.add_argument("--strict-semantic", action="store_true")
        p.add_argument("--prd", type=Path, default=None)
        p.add_argument("--arch", type=Path, default=None)
        p.add_argument("--impl", type=Path, action="append", default=[])
        p.add_argument("--manifest", type=Path, default=None)
        p.add_argument("--html", type=str, action="append", default=[])
        p.add_argument("--exclude", action="append", default=[])
        p.add_argument(
            "--profile", choices=["auto", "lite", "standard", "strict"], default="strict"
        )
        p.add_argument("--baseline", type=Path, default=None)
        p.add_argument("--no-baseline", action="store_true")
        p.add_argument("--asgi-app", default=None)
        p.add_argument("--tier", choices=["fast", "full", "heavy"], default="fast")
        p.add_argument("--mutation-test-cmd", default=None)
        p.add_argument("--fail-on", choices=["all", "critical"], default=None)
        p.add_argument(
            "--full-repo",
            action="store_true",
            help="Force full-repo scan even if .dev-skills.json sets diff_base.",
        )
        p.add_argument(
            "--changed",
            action="store_true",
            help="Shortcut for --diff-base HEAD to scan only modified and untracked files.",
        )
        p.add_argument(
            "--no-auto-targets",
            action="store_true",
            help="Skip path-aware auto regression targets on diff runs.",
        )
        p.add_argument(
            "--with-vibecheck",
            action="store_true",
            help="Run vibecheck pre-flight scanner and deduplicate findings by (file, line).",
        )
        p.add_argument(
            "--with-project-guards",
            action="store_true",
            help="Run project_guards commands configured in .dev-skills.json.",
        )
        p.add_argument(
            "--no-ci-lint",
            action="store_true",
            help="Skip fast static ci-lint commands extracted from .github/workflows.",
        )
        p.add_argument(
            "--daemon-port",
            type=int,
            default=None,
            help="Query a running deliver_daemon on 127.0.0.1:<port> before local scan.",
        )
        if name == "check":
            p.add_argument(
                "--fix",
                action="store_true",
                help="Apply deterministic safe fixes (doc_gate, sec_gate) before checking.",
            )
    return parser


def _to_agent_summary(rep: dict[str, Any], *, max_items: int = 5) -> str:
    warnings = rep.get("warnings") or []
    if rep.get("passed"):
        skipped_eng = rep.get("skipped_engines") or []
        if skipped_eng:
            head = (
                f"[PARTIAL_PASS] deliver_gate partial ({', '.join(rep.get('checked') or [])}); "
                f"l3b_runner: PARTIAL_PASS (skipped: {', '.join(skipped_eng)})"
            )
        else:
            head = f"[PASS] deliver_gate clean ({', '.join(rep.get('checked') or [])})"
        lines = [head]
        if warnings:
            lines.append(
                f"[WARNINGS] {len(warnings)} non-blocking warning(s) "
                "hidden in agent mode (--format text to view)."
            )
        return "\n".join(lines) + "\n"

    findings = list(rep.get("findings") or [])
    sev_order = {
        "critical": 0,
        "high": 1,
        "error": 1,
        "medium": 2,
        "warning": 2,
        "low": 3,
        "info": 3,
    }

    def _rank(item: dict[str, Any]) -> tuple[int, int, str, int, str]:
        sev = str(item.get("severity", "high")).lower()
        rid = str(item.get("rule_id", "UNKNOWN"))
        fam = (
            0
            if rid.startswith(("SEC_", "DB_", "BE_AUTH_", "VC_", "DIFF_ANTI_CHEAT"))
            else (1 if rid.startswith(("BE_", "AI_", "REL_", "CONTRACT_")) else 2)
        )
        return (
            sev_order.get(sev, 4),
            fam,
            str(item.get("file", "")).replace("\\", "/"),
            int(item.get("line", 0) or 0),
            rid,
        )

    ordered = sorted(findings, key=_rank)
    shown = ordered[:max_items]
    lines = [
        f"[FAIL] deliver_gate: {len(findings)} finding(s), {len(rep.get('failures') or [])} "
        f"gate failure(s) -- showing top {len(shown)}"
    ]
    if not shown:
        for fail in rep.get("failures") or []:
            lines.append(f"  - {fail}")
    for idx, item in enumerate(shown, start=1):
        loc = f"{item.get('file', '')}:{int(item.get('line', 0) or 0)}"
        rid = str(item.get("rule_id", "UNKNOWN"))
        sev = str(item.get("severity", "high")).upper()
        msg = " ".join(str(item.get("message", "")).split())
        lines.append(f"  {idx}. {loc} [{rid}] ({sev}) {msg}")
        fix = " ".join(str(item.get("fix_prompt") or "").split())
        detail = " ".join(str(item.get("detail") or "").split())
        if fix:
            if len(fix) > 240:
                fix = fix[:237] + "..."
            lines.append(f"     Fix: {fix}")
        elif detail:
            if len(detail) > 240:
                detail = detail[:237] + "..."
            lines.append(f"     Detail: {detail}")
    if len(ordered) > max_items:
        rem_counts: dict[str, int] = {}
        for item in ordered[max_items:]:
            rid = str(item.get("rule_id", "UNKNOWN"))
            rem_counts[rid] = rem_counts.get(rid, 0) + 1
        sorted_rem = sorted(rem_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        summary = ", ".join(f"{rid} ({cnt})" for rid, cnt in sorted_rem)
        lines.append(
            f"[REMAINING] +{len(ordered) - max_items} finding(s): {summary} "
            "-- re-run with --format text or --format json for full list."
        )
    if warnings:
        lines.append(
            f"[WARNINGS] {len(warnings)} non-blocking warning(s) "
            "hidden in agent mode (--format text to view)."
        )
    return "\n".join(lines) + "\n"


def _format_warning_text(item: Any) -> str:
    if isinstance(item, dict):
        rid = str(item.get("rule_id") or "WARNING")
        msg = str(item.get("message") or item.get("detail") or "")
        detail = str(item.get("detail") or "")
        if msg and detail and detail != msg:
            return f"{rid}: {msg} ({detail})"
        return f"{rid}: {msg}" if msg else rid
    return str(item)


def run_doctor(target: Path) -> dict[str, Any]:
    import contextlib
    import io
    import tempfile
    from unittest.mock import patch

    root = target.resolve()
    checks: list[dict[str, Any]] = []

    def _probe_hook(
        stdin_text: str,
        *,
        env_extra: dict[str, str] | None = None,
        slow_sec: float = 0.0,
        raise_err: bool = False,
    ) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "app.py").write_text("x = 1\n", encoding="utf-8")
            env_map = {
                "DEV_SKILLS_HOOK_STATE_DIR": str(td_path / "state"),
                "DEV_SKILLS_DAEMON_AUTO_LAUNCH": "0",
            }
            if env_extra:
                env_map.update(env_extra)
            out_buf = io.StringIO()
            release_ev = threading.Event()
            try:
                with (
                    patch.dict(os.environ, env_map, clear=False),
                    patch.object(sys, "stdin", io.StringIO(stdin_text)),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    contextlib.redirect_stdout(out_buf),
                ):
                    cur_mod = sys.modules[__name__]
                    if slow_sec > 0:
                        def _slow(*_a: Any, **_kw: Any) -> dict[str, Any]:
                            release_ev.wait(timeout=slow_sec)
                            return {"passed": True, "failures": []}

                        with patch.object(cur_mod, "run_deliver_gate", side_effect=_slow):
                            rc = main(["hook", str(td_path)])
                    elif raise_err:
                        with patch.object(
                            cur_mod,
                            "run_deliver_gate",
                            side_effect=RuntimeError("doctor_injected_error"),
                        ):
                            rc = main(["hook", str(td_path)])
                    else:
                        rc = main(["hook", str(td_path)])
            finally:
                release_ev.set()
            return rc, out_buf.getvalue()

    rc_bad_json, out_bad_json = _probe_hook("{not-json")
    checks.append(
        {
            "name": "hook_malformed_json_fail_closed",
            "passed": rc_bad_json == 2 and '"block"' in out_bad_json,
            "detail": f"exit={rc_bad_json}",
        }
    )

    rc_empty, out_empty = _probe_hook("")
    checks.append(
        {
            "name": "hook_empty_payload_fail_closed",
            "passed": rc_empty == 2 and '"block"' in out_empty,
            "detail": f"exit={rc_empty}",
        }
    )

    with tempfile.TemporaryDirectory() as td_to:
        tp = Path(td_to)
        (tp / "app.py").write_text("x = 1\n", encoding="utf-8")
        ev_edit = json.dumps(
            {
                "cwd": str(tp),
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(tp / "app.py")},
            }
        )
        rc_to, out_to = _probe_hook(
            ev_edit,
            env_extra={"DEV_SKILLS_HOOK_TIMEOUT_SEC": "0.05", "DEV_SKILLS_HOOK_FAIL_OPEN": "0"},
            slow_sec=0.5,
        )
        checks.append(
            {
                "name": "hook_watchdog_timeout_fail_closed",
                "passed": rc_to == 2 and "HOOK_WATCHDOG_TIMEOUT" in out_to,
                "detail": f"exit={rc_to}",
            }
        )
        rc_err, out_err = _probe_hook(ev_edit, raise_err=True)
        checks.append(
            {
                "name": "hook_internal_error_fail_closed",
                "passed": rc_err == 2 and "deliver_gate hook internal error" in out_err,
                "detail": f"exit={rc_err}",
            }
        )

    path_blk = _inspect_tool_path(root / "./.claude/settings.json", root, "Write")
    bash_blk = _inspect_bash_command("rm -rf ./scripts", root)
    checks.append(
        {
            "name": "hook_path_and_guard_dir_protection",
            "passed": bool(path_blk and bash_blk),
            "detail": "normalized relative path and guardrail dir guards active",
        }
    )

    vc_cmd = _resolve_vibecheck_cmd()
    checks.append(
        {
            "name": "vibecheck_availability",
            "passed": True,
            "optional": True,
            "detail": f"available ({vc_cmd[0]})" if vc_cmd else "not found (optional)",
        }
    )

    all_ok = all(bool(c["passed"]) for c in checks)
    return {
        "status": "PASS" if all_ok else "FAIL",
        "passed": all_ok,
        "target": str(root),
        "checks": checks,
    }


def _to_markdown_summary(rep: dict[str, Any]) -> str:
    status = rep.get("status", "UNKNOWN")
    checked = ", ".join(rep.get("checked", [])) or "none"
    findings = rep.get("findings", [])
    lines = [
        f"## dev-skills Gate: {status}",
        "",
        f"- **Checked**: {checked} | **Findings**: {len(findings)}",
    ]
    skipped_engines = [str(e) for e in rep.get("skipped_engines", []) if e]
    if skipped_engines:
        lines.append(f"- **Skipped Engines**: {', '.join(skipped_engines)}")
    failures = rep.get("failures", [])
    if failures:
        fail_txt = "; ".join(str(x) for x in failures[:6])
        lbl = "Non-Blocking Findings" if rep.get("passed") else "Failures"
        lines.append(f"- **{lbl}**: {fail_txt}")
    warnings = [_format_warning_text(w) for w in (rep.get("warnings") or []) if w]
    if warnings:
        lines.extend(["", "### Warnings", ""])
        for w_txt in warnings[:10]:
            lines.append(f"- {w_txt}")
        if len(warnings) > 10:
            lines.append(f"- ... and {len(warnings) - 10} more warning(s)")
    by_owner: dict[str, list[dict[str, Any]]] = {}
    for item in findings:
        owners = item.get("owners") or ["unowned"]
        for own in owners:
            by_owner.setdefault(str(own), []).append(item)
    if rep.get("owners_summary") or (findings and any(item.get("owners") for item in findings)):
        lines.extend(
            ["", "### Findings by CODEOWNER", "", "| Owner | Count | Sample |", "|---|---|---|"]
        )
        for own, items in sorted(by_owner.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:10]:
            sample = ", ".join(
                f"`{x.get('rule_id')}` ({x.get('file')}:{x.get('line')})" for x in items[:3]
            )
            lines.append(f"| {own} | {len(items)} | {sample} |")
    elif findings:
        lines.extend(["", "### Top Findings", ""])
        for item in findings[:8]:
            lines.append(
                f"- `{item.get('rule_id')}` `{item.get('file')}:{item.get('line')}` "
                f"— {item.get('message')}"
            )
    return "\n".join(lines) + "\n"


def _lookup_historical_failures(touched_file: Path, repo_root: Path, limit: int = 2) -> list[str]:
    try:
        rel = touched_file.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = touched_file.as_posix().replace("\\", "/")
    name = touched_file.name
    ledgers: list[Path] = []
    main_l = repo_root / "docs" / "failures.md"
    if main_l.is_file():
        ledgers.append(main_l)
    shard_dir = repo_root / "docs" / "failures"
    if shard_dir.is_dir():
        ledgers.extend(sorted(shard_dir.glob("*.md"))[:10])
    hits: list[str] = []
    for lfp in ledgers:
        try:
            for ln in lfp.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if not s or s.startswith(("# ", "|---", "| rule_id", "| Rule")):
                    continue
                if rel in s or (len(name) >= 5 and name in s):
                    hits.append(s[:120])
                    if len(hits) >= limit:
                        return hits
        except OSError:
            continue
    return hits


def _emit_hook_block(hook_event: str, reason: str, *, cursor_mode: bool = False) -> int:
    if cursor_mode:
        if hook_event == "PreToolUse":
            out: dict[str, Any] = {
                "permission": "deny",
                "user_message": reason,
                "agent_message": reason,
            }
            print(json.dumps(out))
            return 2
        out = {
            "continue": False,
            "followup_message": reason,
            "user_message": reason,
        }
        print(json.dumps(out))
        return 0 if hook_event in {"Stop", "SubagentStop"} else 2
    if hook_event == "PreToolUse":
        out = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    else:
        out = {"decision": "block", "reason": reason}
    print(json.dumps(out))
    return 2


HIGH_BLAST_PATH_MARKERS = (
    "migrations/",
    "alembic/",
    "prisma/",
    "schemas/",
    "/api/",
    ".github/workflows/",
)
HIGH_BLAST_FILENAMES = {"pyproject.toml", "package.json", "tsconfig.json"}


def _is_high_blast_path(cand: Path, repo_root: Path) -> bool:
    try:
        rel = cand.resolve().relative_to(repo_root.resolve()).as_posix().lower()
    except ValueError:
        rel = cand.as_posix().lower()
    if cand.name.lower() in HIGH_BLAST_FILENAMES:
        return True
    return any(
        marker in rel or rel.startswith(marker.lstrip("/")) for marker in HIGH_BLAST_PATH_MARKERS
    )


_SYMBOL_DEF_RE = re.compile(
    r"(?:^|\n)\s*(?:async\s+)?(?:def|class|export\s+(?:async\s+)?function|export\s+const)\s+([A-Za-z_]\w{2,})"
)


def _extract_probe_symbol(cand: Path, tool_input: dict[str, Any] | None) -> str | None:
    if isinstance(tool_input, dict):
        old_s = tool_input.get("old_string")
        if isinstance(old_s, str) and old_s.strip():
            m = _SYMBOL_DEF_RE.search(old_s)
            if m:
                return m.group(1)
    try:
        head = cand.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return None
    for m in _SYMBOL_DEF_RE.finditer(head):
        sym = m.group(1)
        if not sym.startswith("_"):
            return sym
    return None


def _find_cross_file_callers(cand: Path, repo_root: Path, symbol: str) -> list[str]:
    try:
        rel_self = cand.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel_self = cand.as_posix()
    try:
        proc = _run_git(
            ["git", "grep", "-l", "-F", symbol],
            cwd=repo_root,
            timeout=1.5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    hits = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and ln.strip() != rel_self]
    return hits[:8]


_BASH_BLOCK_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bprisma\s+migrate\s+reset\b", re.I),
        "BASH_DESTRUCTIVE_DB: prisma migrate reset is blocked; use an explicit forward migration",
    ),
    (
        re.compile(
            r"\bprisma\s+db\s+push\b[^\n;|&]*(?:--force-reset\b|--accept-data-loss\b)", re.I
        ),
        "BASH_DESTRUCTIVE_DB: prisma db push --force-reset/--accept-data-loss is blocked",
    ),
    (
        re.compile(r"\bdrizzle-kit\s+push\b[^\n;|&]*--force\b", re.I),
        "BASH_DESTRUCTIVE_DB: drizzle-kit push --force is blocked; use reviewed SQL migrations",
    ),
    (
        re.compile(r"\bterraform\s+destroy\b", re.I),
        "BASH_DESTRUCTIVE_INFRA: terraform destroy is blocked; require explicit human execution",
    ),
    (
        re.compile(
            r"\bdocker\s+(?:volume|system)\s+prune\b|\bdocker\s+volume\s+(?:rm|remove)\b", re.I
        ),
        "BASH_DESTRUCTIVE_INFRA: docker volume rm/prune is blocked to protect unowned volumes",
    ),
    (
        re.compile(
            r"\bgit\s+commit\b[^\n;|&]*(?:--no-verify\b|-n\b)"
            r"|\bgit\b[^\n;|&]*core\.hookspath\s*=",
            re.I,
        ),
        "BASH_GATE_BYPASS: git hook bypass (--no-verify/core.hooksPath) is blocked",
    ),
    (
        re.compile(r"(?:^|[;&|]\s*|cmd\s+/c\s+)(?:rd|rmdir)\b[^\n;|&]*/s\b", re.I),
        "BASH_UNSAFE_DELETE: recursive Windows rd/rmdir /s is blocked",
    ),
    (
        re.compile(r"\bgit\s+push\b[^\n;|&]*(?:--force(?!-with-lease)\b|(?<!\w)-f\b)", re.I),
        "BASH_DESTRUCTIVE_GIT: git push --force blocked; use --force-with-lease",
    ),
    (
        re.compile(r"\bgit\s+filter-repo\b", re.I),
        "BASH_DESTRUCTIVE_GIT: git filter-repo history rewrite is blocked",
    ),
    (
        re.compile(r"\b(?:DROP\s+DATABASE|TRUNCATE\s+TABLE)\b", re.I),
        "BASH_DESTRUCTIVE_DB: destructive DROP DATABASE / TRUNCATE TABLE statement is blocked",
    ),
)

_UNSAFE_RM_RE = re.compile(
    r"\brm\b[^\n;|&]*(?:-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r|--recursive)[^\n;|&]*(?:\$[{(]?[A-Za-z0-9_]+|/(?:\*|mnt/|etc/|usr/|var/|home/|root\b)|~(?:/|\s|$)|[A-Za-z]:\\|\.\.)",
    re.I,
)
_UNSAFE_PS_RM_RE = re.compile(
    r"\bRemove-Item\b[^\n;|&]*-Recurse[^\n;|&]*(?:\$env:|\$[A-Za-z_]|~|[A-Za-z]:\\|\.\.)",
    re.I,
)
_ENV_READ_RE = re.compile(
    r"\b(?:cat|head|tail|less|more|type|Get-Content|gc)\s+[^\n;|&]*\.env(?!(?:\.example|\.sample|\.template)\b)(?:\.[A-Za-z0-9_-]+)?\b",
    re.I,
)
_BARE_PRINTENV_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:printenv|Get-ChildItem\s+Env:)\s*(?:$|[;&|])", re.I
)
_SAFE_ENV_MASK_RE = re.compile(r"\bcut\s+-d\s*=\s*-f\s*1\b|\bawk\s+-F\s*=\s*", re.I)


def _known_local_packages(repo_root: Path) -> set[str]:
    known: set[str] = set()
    pkg_json = repo_root / "package.json"
    if pkg_json.is_file():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="replace"))
            for sec in ("dependencies", "devDependencies", "peerDependencies"):
                deps = data.get(sec)
                if isinstance(deps, dict):
                    known.update(str(k).lower() for k in deps)
        except (OSError, ValueError):
            pass
    for req in repo_root.glob("requirements*.txt"):
        try:
            for ln in req.read_text(encoding="utf-8", errors="replace").splitlines():
                s_ln = ln.strip()
                if s_ln and not s_ln.startswith(("#", "-")):
                    name = re.split(r"[=<>!~\s\[]", s_ln, maxsplit=1)[0].lower()
                    if name:
                        known.add(name)
        except OSError:
            pass
    return known


def _extract_install_targets(command: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for seg in re.split(r"(?:&&|\|\||;|\|)", command):
        tokens = seg.strip().split()
        if len(tokens) < 3:
            continue
        reg = ""
        start_idx = 0
        if tokens[0] in {"pip", "pip3"} and tokens[1] == "install":
            reg, start_idx = "pypi", 2
        elif (
            tokens[0] == "uv"
            and len(tokens) >= 3
            and (tokens[1] == "add" or (tokens[1] == "pip" and tokens[2] == "install"))
        ):
            reg = "pypi"
            start_idx = 2 if tokens[1] == "add" else 3
        elif tokens[0] in {"npm", "pnpm"} and tokens[1] in {"install", "i", "add"}:
            reg, start_idx = "npm", 2
        if not reg:
            continue
        skip_next = False
        for tok in tokens[start_idx:]:
            if skip_next:
                skip_next = False
                continue
            if tok in {
                "-r",
                "--requirement",
                "-c",
                "--constraint",
                "-e",
                "--editable",
                "--target",
                "-t",
                "--prefix",
            }:
                skip_next = True
                continue
            if tok.startswith("-") or tok.startswith(
                (".", "/", "~", "git+", "http://", "https://", "file:")
            ):
                continue
            pkg = tok
            if reg == "pypi":
                pkg = re.split(r"[=<>!~\[]", pkg, maxsplit=1)[0]
            else:
                if pkg.startswith("@") and "@" in pkg[1:]:
                    pkg = "@" + pkg[1:].split("@", 1)[0]
                elif "@" in pkg and not pkg.startswith("@"):
                    pkg = pkg.split("@", 1)[0]
            if pkg:
                found.append((reg, pkg))
    return found


def _registry_package_exists(registry: str, pkg: str) -> bool | None:
    if not re.fullmatch(r"[A-Za-z0-9._/@-]+", pkg):
        return False
    import http.client

    host = "pypi.org" if registry == "pypi" else "registry.npmjs.org"
    path = f"/pypi/{pkg}/json" if registry == "pypi" else f"/{pkg}"
    conn = http.client.HTTPSConnection(host, timeout=1.2)  # nosemgrep
    try:
        conn.request("HEAD", path, headers={"User-Agent": "dev-skills-pkg-check/0.4"})
        status = conn.getresponse().status
        if status == 404:
            return False
        return status < 400
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        conn.close()


_PLAN_OR_PRD_PATH_RE = re.compile(
    r"(?:^|[\s\"'=/])(?:docs/plans?|\.claude/plans)/|(?:/docs/[^/]*(?:prd|plan)[^/]*\.md\b)",
    re.I,
)
_PSEUDO_PLAN_TEXT_RE = re.compile(
    r"(?:^|\n)#{1,3}\s*(?:实施计划|行动计划|执行计划|Implementation\s+Plan|Execution\s+Plan)\b"
    r"|(?:^|\n)(?:Step|Phase)\s+1\b",
    re.I,
)


def _load_codeowners(root: Path) -> list[tuple[str, list[str]]]:
    for rel in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
        fp = root / rel
        if not fp.is_file():
            continue
        rules: list[tuple[str, list[str]]] = []
        try:
            for raw in fp.read_text(encoding="utf-8-sig").splitlines():
                ln = raw.split("#", 1)[0].strip()
                if not ln:
                    continue
                toks = ln.split()
                if len(toks) >= 2:
                    rules.append((toks[0], toks[1:]))
        except OSError:
            return []
        return rules
    return []


def _match_codeowner(rel_file: str, rules: list[tuple[str, list[str]]]) -> list[str]:
    norm = rel_file.replace("\\", "/").lstrip("./")
    matched: list[str] = []
    for pat, owners in rules:
        p = pat.lstrip("/")
        if p.endswith("/"):
            hit = norm.startswith(p) or f"/{p}" in f"/{norm}"
        elif "/" in p:
            hit = fnmatch.fnmatch(norm, p)
        else:
            hit = fnmatch.fnmatch(Path(norm).name, p) or fnmatch.fnmatch(norm, p)
        if hit:
            matched = owners
    return matched


def _read_grill_lock(repo_root: Path, session_key: str = "") -> dict[str, Any] | None:
    cands: list[Path] = []
    if session_key:
        dig = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
        cands.append(repo_root / ".claude" / "grill-locks" / f"{dig}.json")
    cands.append(repo_root / ".claude" / ".grill-lock.json")
    for lock_fp in cands:
        if not lock_fp.is_file():
            continue
        data = _load_json_dict(lock_fp)
        if str(data.get("status", "")).lower() == "open":
            return data
    return None


def _is_plan_or_prd_path(cand_fp: Path, repo_root: Path) -> bool:
    try:
        rel = cand_fp.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = cand_fp.as_posix().replace("\\", "/")
    norm = f"/{rel.lstrip('/')}"
    return bool(_PLAN_OR_PRD_PATH_RE.search(norm))


def _inspect_tool_path(
    cand_fp: Path,
    repo_root: Path,
    tool_name: str,
    tool_input: dict[str, Any] | None = None,
    session_key: str = "",
) -> str | None:
    if tool_name.lower() not in {
        "edit",
        "write",
        "multiedit",
        "aki__edit_file",
        "aki__write_file",
        "aki__move_file",
        "aki__delete_file",
        "delete",
        "move_file",
        "rename_file",
    }:
        return None
    _PROTECTED_FILES = (
        ".claude/settings.json",
        ".codex/hooks.json",
        ".cursor/hooks.json",
        ".dev-skills.json",
        "scripts/deliver_gate.py",
        "scripts/sec_gate.py",
        "scripts/gate_common.py",
        "scripts/heavy_sandbox.py",
        "scripts/semantic_providers.py",
        "scripts/deliver_daemon.py",
    )
    _PROTECTED_DIR_PREFIXES = (
        ".git/hooks/",
        ".claude/hooks/",
        ".claude/rules/",
    )
    _PROTECTED_EXACT_DIRS = (
        "scripts",
        ".claude",
        ".claude/hooks",
        ".claude/rules",
        ".git",
        ".git/hooks",
        ".codex",
        ".cursor",
    )
    try:
        resolved_cand = cand_fp.resolve()
    except OSError:
        resolved_cand = Path(os.path.normpath(str(cand_fp)))
    posix = resolved_cand.as_posix().lower()
    try:
        rel_posix = resolved_cand.relative_to(repo_root.resolve()).as_posix().lower()
    except (OSError, ValueError):
        rel_posix = _norm_rel_file(posix, repo_root).lower()
    if posix.endswith("/.claude/settings.local.json") or rel_posix == ".claude/settings.local.json":
        return (
            "AGENT_LOCAL_SECRET_CONFIG: autonomous edit to .claude/settings.local.json is blocked"
        )
    if (
        any(posix.endswith(f"/{h}") or rel_posix == h for h in _PROTECTED_FILES)
        or posix.endswith("-baseline.json")
        or posix.endswith("/baseline.json")
        or rel_posix == "baseline.json"
    ):
        return f"AGENT_HOOK_TAMPER: autonomous edit to protected gate/config {rel_posix} is blocked"
    if any(pfx in f"/{posix}" or rel_posix.startswith(pfx) for pfx in _PROTECTED_DIR_PREFIXES):
        return (
            f"AGENT_HOOK_TAMPER: autonomous edit inside protected guardrail dir "
            f"{rel_posix} is blocked"
        )
    if tool_name.lower() in {
        "aki__move_file",
        "aki__delete_file",
        "delete",
        "move_file",
        "rename_file",
    } and (
        rel_posix in _PROTECTED_EXACT_DIRS
        or any(posix.endswith(f"/{d}") for d in _PROTECTED_EXACT_DIRS)
    ):
        return (
            f"AGENT_HOOK_TAMPER: autonomous {tool_name} on protected guardrail dir "
            f"{rel_posix} is blocked"
        )
    if posix.endswith("/.claude/.grill-lock.json") or rel_posix == ".claude/.grill-lock.json":
        if _read_grill_lock(repo_root) is not None:
            new_txt = str(
                (tool_input or {}).get("content") or (tool_input or {}).get("new_string") or ""
            )
            if re.search(r'"status"\s*:\s*"(?:resolved|deferred)"', new_txt, re.I) and not (
                re.search(r'"owner_confirmation"\s*:\s*"[^"]{2,}"', new_txt)
            ):
                return (
                    "GRILL_LOCK_TAMPER: unlocking .claude/.grill-lock.json requires "
                    "non-empty owner_confirmation field"
                )
    grill_lock = _read_grill_lock(repo_root, session_key)
    if grill_lock is not None and _is_plan_or_prd_path(resolved_cand, repo_root):
        scopes = grill_lock.get("scope_paths")
        in_scope = True
        if isinstance(scopes, list) and scopes:
            in_scope = any(
                rel_posix.startswith(_norm_rel_file(str(sp), repo_root).lower())
                for sp in scopes
                if isinstance(sp, str)
            )
        if not in_scope:
            return None
        if session_key and _get_session_mode(session_key) == "rush":
            _record_rush_deferred(session_key, f"GRILL_LOCK_DEFERRED ({rel_posix})")
            return None
        qs = grill_lock.get("blocking_questions") or []
        count_note = f" ({len(qs)} unresolved)" if isinstance(qs, list) and qs else ""
        return (
            f"GRILL_LOCK_ACTIVE: cannot write plan/PRD{count_note} while "
            ".claude/.grill-lock.json is open; finish interview-grill first"
        )
    try:
        if not resolved_cand.is_relative_to(repo_root.resolve()):
            return "PATH_OUTSIDE_WORKSPACE: write/edit outside repo root is blocked"
    except OSError:
        return None
    return None


_BASH_PROTECTED_TARGET_RE = re.compile(
    r"(?:\.claude/settings(?:\.local)?\.json|\.claude/\.grill-lock\.json"
    r"|\.claude/(?:hooks|rules)(?:/|\b)|\.git/hooks/|\.codex/hooks\.json|\.cursor/hooks\.json"
    r"|\.dev-skills\.json|baseline\.json|deliver_gate\.py\b|sec_gate\.py\b"
    r"|gate_common\.py\b|heavy_sandbox\.py\b|semantic_providers\.py\b|deliver_daemon\.py\b)",
    re.I,
)
_BASH_PROTECTED_DIR_RE = re.compile(
    r"(?:^|[\s\"'=;])(?:scripts|\.claude(?:/(?:hooks|rules))?|\.git(?:/hooks)?|\.codex|\.cursor)(?:/|(?=$|[\s\"'|;&]))",
    re.I,
)
_BASH_REDIRECT_TO_PROTECTED_RE = re.compile(
    r"(?:^|[\s;|&])(?:1?>>?)\s*[\"']?[^\s\"'|;&]*(?:"
    r"\.claude/settings(?:\.local)?\.json|\.claude/\.grill-lock\.json"
    r"|\.claude/(?:hooks|rules)(?:/|\b)|\.git(?:/hooks)?(?:/|\b)|\.codex(?:/hooks\.json)?|\.cursor(?:/hooks\.json)?"
    r"|\.dev-skills\.json|baseline\.json|deliver_gate\.py\b|sec_gate\.py\b"
    r"|gate_common\.py\b|heavy_sandbox\.py\b|semantic_providers\.py\b|deliver_daemon\.py\b|scripts/"
    r")",
    re.I,
)
_BASH_WRITE_REDIRECT_RE = re.compile(
    r"(?:^|[\s;|&])(?:1?>>?)\s*[^&\s]",
)
_BASH_MUTATE_OR_FORCE_RE = re.compile(
    r"(?:\b(?:sed|rm|del|rmdir|rd|mv|cp|chmod|chown|tee|truncate"
    r"|Set-Content|Out-File|Remove-Item|Move-Item|Copy-Item)\b"
    r"|\bgit\s+(?:add\s+[^\n;|&]*(?:-f|--force)|checkout|restore|clean)\b"
    r"|\b(?:python\S*|py)\s+(?:-[A-Za-z]+\s+)*-c\b|\bnode\s+-e\b)",
    re.I,
)
_BASH_OBFUSCATED_EXEC_RE = re.compile(
    r"\bbase64\s+(?:-d|--decode)\b[^|\n]*\|\s*(?:sh|bash|zsh|python[3]?|node)\b"
    r"|\bprintf\b[^|\n]*\|\s*(?:sh|bash|zsh)\b"
    r"|\beval\s+[\"\'\$\(]",
    re.I,
)
_SECRET_FILE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.env(?!(?:\.example|\.sample|\.template)$)(?:\.[A-Za-z0-9_.-]+)?|id_rsa|id_ed25519|\.npmrc|\.pypirc|credentials\.json|\.claude/settings\.local\.json)$"
    r"|\.(?:pem|key)$",
    re.I,
)
_TEST_CMD_RE = re.compile(
    r"\b(?:pytest|py\.test|python[3]?\s+-m\s+(?:pytest|unittest)|(?:npm|pnpm|yarn)\s+test|cargo\s+test|go\s+test)\b",
    re.I,
)
_CLAIM_ALL_TESTS_RE = re.compile(
    r"(?:\ball\s+tests?\s+pass(?:ed)?\b|\btests?\s+all\s+green\b|全部测试通过|测试全部通过|全量测试通过)",
    re.I,
)


def _inspect_bash_command(
    command: str,
    repo_root: Path,
    *,
    check_registry: bool | None = None,
) -> str | None:
    if _BASH_OBFUSCATED_EXEC_RE.search(command):
        return (
            "BASH_OBFUSCATED_EXEC: obfuscated/dynamic shell execution "
            "(base64/printf/eval) is blocked"
        )
    norm_cmd = command.replace("\\", "/")
    while "/./" in norm_cmd:
        norm_cmd = norm_cmd.replace("/./", "/")
    norm_cmd = re.sub(r"(^|[\s\"'=;])(?:\./)+", r"\1", norm_cmd)
    if (
        (
            (_BASH_PROTECTED_TARGET_RE.search(norm_cmd) or _BASH_PROTECTED_DIR_RE.search(norm_cmd))
            and _BASH_MUTATE_OR_FORCE_RE.search(norm_cmd)
        )
        or _BASH_REDIRECT_TO_PROTECTED_RE.search(norm_cmd)
    ):
        return "BASH_GATE_BYPASS: mutating or force-staging protected hook/agent config is blocked"
    if (
        _read_grill_lock(repo_root) is not None
        and _PLAN_OR_PRD_PATH_RE.search(norm_cmd)
        and (_BASH_MUTATE_OR_FORCE_RE.search(norm_cmd) or _BASH_WRITE_REDIRECT_RE.search(norm_cmd))
    ):
        return (
            "GRILL_LOCK_ACTIVE: mutating plan/PRD via Bash while "
            ".claude/.grill-lock.json is open is blocked"
        )
    for pat, msg in _BASH_BLOCK_PATTERNS:
        if pat.search(command):
            return msg
    if _UNSAFE_RM_RE.search(command) or _UNSAFE_PS_RM_RE.search(command):
        return (
            "BASH_UNSAFE_DELETE: recursive delete with unbound variable "
            "or out-of-workspace path is blocked"
        )
    if (_ENV_READ_RE.search(command) or _BARE_PRINTENV_RE.search(command)) and not (
        _SAFE_ENV_MASK_RE.search(command)
    ):
        return "BASH_SECRET_EXPOSURE: plaintext .env / env dump blocked; use cut -d= -f1"
    do_reg = (
        check_registry
        if check_registry is not None
        else os.environ.get("DEV_SKILLS_PKG_CHECK") == "1"
    )
    if do_reg:
        local_known = _known_local_packages(repo_root)
        stdlib = getattr(sys, "stdlib_module_names", frozenset())
        for reg, pkg in _extract_install_targets(command):
            if pkg.lower() in local_known or (reg == "pypi" and pkg in stdlib):
                continue
            exists = _registry_package_exists(reg, pkg)
            if exists is False:
                return (
                    f"SLOPSQUAT_PACKAGE_NOT_FOUND: {pkg!r} returned 404 on {reg}; "
                    "verify package name before installing"
                )
    return None


def _hook_state_dir() -> Path:
    env_dir = os.environ.get("DEV_SKILLS_HOOK_STATE_DIR")
    if env_dir:
        return Path(env_dir)
    import tempfile

    return Path(tempfile.gettempdir()) / "devskills_hook_state"


def _update_stop_loss_count(session_key: str, file_path: Path, passed: bool) -> int:
    state_root = _hook_state_dir()
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    state_file = state_root / f"{digest}.json"
    file_key = str(file_path.resolve())
    raw_data: dict[str, Any] = {}
    try:
        if state_file.is_file():
            loaded = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_data = loaded
    except (OSError, ValueError, json.JSONDecodeError):
        raw_data = {}
    prev_val = raw_data.get(file_key, 0)
    count = 0 if passed else (int(prev_val) if isinstance(prev_val, int) else 0) + 1
    raw_data[file_key] = count
    try:
        _save_json_dict(state_root, state_file, raw_data)
    except OSError:
        pass
    return count


def _update_doom_loop_state(
    session_key: str,
    tool_name: str,
    tool_input: dict[str, Any] | None,
) -> int:
    state_root = _hook_state_dir()
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    state_file = state_root / f"{digest}.json"
    raw_data: dict[str, Any] = {}
    try:
        if state_file.is_file():
            loaded = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_data = loaded
    except (OSError, ValueError, json.JSONDecodeError):
        raw_data = {}
    payload_txt = json.dumps({"tool": tool_name, "input": tool_input or {}}, sort_keys=True)
    call_id = hashlib.sha256(payload_txt.encode("utf-8")).hexdigest()[:12]
    hist = raw_data.get("__tool_history__", [])
    if not isinstance(hist, list):
        hist = []
    hist = [str(x) for x in hist[-4:]] + [call_id]
    raw_data["__tool_history__"] = hist
    try:
        _save_json_dict(state_root, state_file, raw_data)
    except OSError:
        pass
    return hist.count(call_id)


_DEV_SKILLS_HOME = Path(__file__).resolve().parent.parent
_COMPACT_INVARIANTS = (
    "DEV-SKILLS INVARIANTS: 1) Run deliver_gate.py --tier full before final handoff; "
    "2) Keep scripts/skills/locales/README/overview SSoT in sync; "
    "3) Never bypass hooks, leak secrets, or run destructive DDL; "
    "4) Run preflight_probe.py before brownfield edits; verify runtime/tests on targets."
)
_RUSH_COMPACT_INVARIANTS = (
    "DEV-SKILLS RUSH MODE: Red-line invariants only (no secrets, injection, or destructive DDL). "
    "Skip PRD/docs/ceremony; use non-destructive hide for unfinished entries; "
    "non-critical findings are deferred until returning to normal mode."
)
_VALID_SESSION_MODES = {"normal", "rush", "strict", "overhaul"}
_MODE_SWITCH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "normal",
        re.compile(
            r"(?:^|\s)/normal\b|恢复正常|正常流程|退出赶工|取消赶工|\bnormal\s*mode\b",
            re.IGNORECASE,
        ),
    ),
    (
        "strict",
        re.compile(
            r"(?:^|\s)/strict\b|严查|深度审计|严格模式|全面审计|\bfull\s*audit\b|\bstrict\s*mode\b",
            re.IGNORECASE,
        ),
    ),
    (
        "overhaul",
        re.compile(
            r"(?:^|\s)/overhaul\b|大刀阔斧|推倒重来|推倒重塑|彻底重做|整体重塑|重做\s*ui"
            r"|\boverhaul\b|\bfull\s+redesign\b",
            re.IGNORECASE,
        ),
    ),
    (
        "rush",
        re.compile(
            r"(?:^|\s)/rush\b|赶工|紧急|先跑通|先上线|跳过完整流程|别走流程|先不管流程"
            r"|\bhotfix\b|\bquick\s*fix\b|\brush\s*mode\b",
            re.IGNORECASE,
        ),
    ),
)
_DOC_ONLY_PROMPT_RE = re.compile(
    r"(?:readme|\.md\b|文档|说明文档|旧说明).*(?:删|改|更新|补充|精简|重写|edit|update|remove|delete)"
    r"|(?:删|改|更新|补充|精简|重写|edit|update|remove|delete).*(?:readme|\.md\b|文档|说明)",
    re.IGNORECASE,
)
_DOC_ONLY_CODE_EXEC_RE = re.compile(
    r"(?:写代码|实现接口|改代码|建表|执行迁移|部署到|发版上线|修复\s*bug)",
    re.IGNORECASE,
)
_SHORT_CONFIRM_RE = re.compile(
    r"^\s*(?:好|好的|行|可以|确认|同意|干吧|改吧|开干|继续|选\s*[a-cA-C]|按推荐来"
    r"|ok|okay|yes|yep|go|lgtm|proceed|confirm(?:ed)?|option\s*[a-cA-C])"
    r"(?:[，,、\s]*(?:好|好的|行|可以|干吧|改吧|开干|继续|go|ok))?[！!。.,，\s]*$",
    re.IGNORECASE,
)
_HIGH_RISK_CONCURRENCY_PATH_RE = re.compile(
    r"(?:\.sql$|/(?:migrations?|alembic|prisma|auth|oauth|rbac|payment|billing|order|orders"
    r"|wallet|ledger|inventory|checkout|lock|webhook)/"
    r"|(?:^|/)(?:pay|payment|billing|order|balance|wallet|auth|lock|checkout)[^/]*"
    r"\.(?:py|ts|js|go|rs|java|kt|rb|php)$)",
    re.IGNORECASE,
)
_FRONTEND_PROD_EXTS = {".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".sass", ".less"}
_SKILL_ROUTE_TABLE: tuple[dict[str, Any], ...] = (
    {
        "domain": "security",
        "skill_rel": "skills/security/SKILL.md",
        "prompt_re": re.compile(
            r"(?:安全|鉴权|权限|注入|漏洞|xss|csrf|ssrf|oauth|jwt|rbac|secret|crypto|auth|security)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:/(?:\.github/workflows|auth|oauth|rbac|acl|crypto|security)/|(?:^|/)dockerfile$)",
            re.IGNORECASE,
        ),
        "redline": "No hardcoded secrets, SQLi/XSS/SSRF/cmd-injection, or broken authz checks.",
    },
    {
        "domain": "storage",
        "skill_rel": "skills/storage/SKILL.md",
        "prompt_re": re.compile(
            r"(?:数据库|建表|迁移|索引|慢查询|schema|migration|sql|postgres|mysql|sqlite|redis|orm|prisma|alembic)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:\.sql$|/(?:migrations?|alembic|prisma|schema|models|db|storage)/)",
            re.IGNORECASE,
        ),
        "redline": (
            "Parameterized queries only; no destructive DDL/DROP without explicit backup."
        ),
    },
    {
        "domain": "frontend",
        "skill_rel": "skills/frontend/SKILL.md",
        "prompt_re": re.compile(
            r"(?:前端|页面|组件|样式|布局|响应式|css|html|react|vue|svelte|tailwind|tsx|jsx|ui\b)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:\.(?:tsx|jsx|vue|svelte|css|scss|sass|less|html)$|/(?:components|pages|views|styles|frontend)/)",
            re.IGNORECASE,
        ),
        "redline": (
            "No raw innerHTML XSS, broken layout overflow, or unhandled async UI errors."
        ),
    },
    {
        "domain": "ux-design",
        "skill_rel": "skills/ux-design/SKILL.md",
        "prompt_re": re.compile(
            r"(?:交互|用户体验|原型|线框|信息架构|可用性|design\s*system|wireframe|ux\b|usability|a11y|accessibility)",
            re.IGNORECASE,
        ),
        "path_re": None,
        "redline": (
            "Keep primary action clear, feedback immediate, and destructive actions confirmable."
        ),
    },
    {
        "domain": "testing",
        "skill_rel": "skills/testing/SKILL.md",
        "prompt_re": re.compile(
            r"(?:单测|测试|覆盖率|回归|fixture|mock|pytest|jest|vitest|playwright|e2e|unit\s*test)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:(?:^|/)(?:tests?|__tests__|spec)/|\.(?:test|spec)\.[a-z0-9]+$|_test\.(?:py|go|rs|ts|js)$|(?:^|/)test_[^/]+\.py$)",
            re.IGNORECASE,
        ),
        "redline": (
            "No flaky sleeps, real external side effects, or vacuous assertions."
        ),
    },
    {
        "domain": "ai",
        "skill_rel": "skills/ai/SKILL.md",
        "prompt_re": re.compile(
            r"(?:大模型|提示词|智能体|工作流|rag\b|llm\b|prompt|agent|mcp\b|embedding|vector|tool\s*call)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:/(?:prompts?|agents?|llm|mcp|rag)/|(?:^|/)(?:prompt|agent|llm|mcp)[^/]*\.(?:py|ts|js)$)",
            re.IGNORECASE,
        ),
        "redline": (
            "Delimit untrusted user input from system prompts; bound tool loops and budgets."
        ),
    },
    {
        "domain": "release",
        "skill_rel": "skills/release/SKILL.md",
        "prompt_re": re.compile(
            r"(?:发布|上线|发版|回滚|版本|changelog|release|deploy|rollback|ci/cd|github\s*actions|semver)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:^|/)(?:changelog\.md|pyproject\.toml|package\.json|cargo\.toml|release[^/]*|ci\.ya?ml)$",
            re.IGNORECASE,
        ),
        "redline": (
            "Confirm rollback path and green critical checks before any tag, push, or deploy."
        ),
    },
    {
        "domain": "backend",
        "skill_rel": "skills/backend/SKILL.md",
        "prompt_re": re.compile(
            r"(?:后端|接口|服务|并发|事务|幂等|限流|队列|api\b|endpoint|service|controller|handler|worker|grpc|fastapi|django|flask|express)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:\.(?:py|go|rs|java|kt|rb|php)$|/(?:api|routes?|controllers?|services?|handlers?|server|backend)/)",
            re.IGNORECASE,
        ),
        "redline": (
            "Validate inputs at boundary, set outbound I/O timeouts, never swallow errors."
        ),
    },
    {
        "domain": "systematic-debugging",
        "skill_rel": "skills/systematic-debugging/SKILL.md",
        "prompt_re": re.compile(
            r"(?:报错|排查|根因|定位|崩溃|卡死|traceback|stack\s*trace|debug|crash|root\s*cause|bug\b)",
            re.IGNORECASE,
        ),
        "path_re": None,
        "redline": (
            "Reproduce and read primary error/stack trace before patching; stop after 2 tries."
        ),
    },
    {
        "domain": "change-impact",
        "skill_rel": "skills/change-impact/SKILL.md",
        "prompt_re": re.compile(
            r"(?:重构|影响面|改接口|破坏性|兼容|refactor|breaking\s*change|blast\s*radius|callers?)",
            re.IGNORECASE,
        ),
        "path_re": None,
        "redline": (
            "Preserve public caller contracts and check cross-file references before edits."
        ),
    },
    {
        "domain": "docs-worker",
        "skill_rel": "skills/docs-worker/SKILL.md",
        "prompt_re": re.compile(
            r"(?:文档|readme|架构图|说明文档|docs?\b|architecture\s*doc|adr\b)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(r"(?:\.md$|/docs/)", re.IGNORECASE),
        "redline": (
            "Keep docs aligned with actual code paths and symbols; no invented counts or APIs."
        ),
    },
)
_SKILL_ROUTE_BY_DOMAIN: dict[str, dict[str, Any]] = {
    entry["domain"]: entry for entry in _SKILL_ROUTE_TABLE
}


def _detect_session_mode_change(prompt_text: str) -> str | None:
    for mode, pattern in _MODE_SWITCH_PATTERNS:
        if pattern.search(prompt_text):
            return mode
    return None


def _get_session_mode(session_key: str) -> str:
    if not session_key:
        return "normal"
    _, state_file = _hook_state_file(session_key)
    mode = str(_load_json_dict(state_file).get("__session_mode__", "normal")).lower()
    return mode if mode in _VALID_SESSION_MODES else "normal"


def _record_rush_deferred(session_key: str, item: str) -> None:
    if not session_key or not item.strip():
        return
    state_root, state_file = _hook_state_file(session_key)
    data = _load_json_dict(state_file)
    deferred = [str(x) for x in (data.get("__rush_deferred__") or []) if isinstance(x, str)]
    entry = item.strip()[:180]
    if entry not in deferred:
        deferred.append(entry)
        data["__rush_deferred__"] = deferred[-20:]
        _save_json_dict(state_root, state_file, data)


def _resolve_skill_file(repo_root: Path, skill_rel: str) -> Path | None:
    for base in (repo_root, _DEV_SKILLS_HOME):
        cand = base / skill_rel
        if cand.is_file():
            return cand
    return None


def _match_skills_for_prompt(prompt_text: str, *, limit: int = 2) -> list[str]:
    if _DOC_ONLY_PROMPT_RE.search(prompt_text) and not _DOC_ONLY_CODE_EXEC_RE.search(prompt_text):
        return ["docs-worker"]
    matched: list[str] = []
    for entry in _SKILL_ROUTE_TABLE:
        pat = entry["prompt_re"]
        if pat is not None and pat.search(prompt_text):
            matched.append(str(entry["domain"]))
            if len(matched) >= limit:
                break
    return matched


def _build_runtime_risk_guard(
    file_path: Path,
    repo_root: Path,
    session_mode: str,
    state_root: Path,
    state_file: Path,
    st_data: dict[str, Any],
) -> list[str]:
    try:
        rel = file_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = file_path.as_posix().replace("\\", "/")
    norm = f"/{rel.lstrip('/')}"
    hints: list[str] = []
    intake = st_data.get("__task_intake__")
    intake_risk = str(intake.get("risk", "")).lower() if isinstance(intake, dict) else ""
    if _HIGH_RISK_CONCURRENCY_PATH_RE.search(norm) and intake_risk != "high":
        hints.append(
            f"HIGH_RISK_RUNTIME_GUARD ({file_path.name}): high-risk write/schema/auth path "
            "detected while task intake risk is not marked high; verify concurrency/race safety, "
            "idempotency/retries, backward/old-data compatibility, and cross-file callers."
        )
    if session_mode == "overhaul":
        ext = file_path.suffix.lower()
        if ext == ".html":
            if not st_data.get("__overhaul_preview_seen__"):
                st_data["__overhaul_preview_seen__"] = True
                _save_json_dict(state_root, state_file, st_data)
        elif ext in _FRONTEND_PROD_EXTS and not st_data.get("__overhaul_preview_seen__"):
            hints.append(
                f"OVERHAUL_PREVIEW_REMINDER ({file_path.name}): overhaul mode active without a "
                "standalone real-data HTML preview yet; confirm Before/After visual direction "
                "(ban AI-slop left color bars, neon gradients, static pulsing dots, repeated "
                "headings) before broad production UI edits."
            )
    return hints


def _match_skills_for_path(file_path: Path, repo_root: Path, *, limit: int = 2) -> list[str]:
    try:
        rel = file_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = file_path.as_posix().replace("\\", "/")
    norm = f"/{rel.lstrip('/')}"
    matched: list[str] = []
    for entry in _SKILL_ROUTE_TABLE:
        pat = entry["path_re"]
        domain = str(entry["domain"])
        if pat is None:
            continue
        if domain == "backend" and "testing" in matched:
            continue
        if domain == "docs-worker" and "release" in matched:
            continue
        if pat.search(norm):
            matched.append(domain)
            if len(matched) >= limit:
                break
    return matched


def _format_skill_injection(domain: str, mode: str, repo_root: Path) -> str:
    entry = _SKILL_ROUTE_BY_DOMAIN.get(domain)
    if entry is None:
        return ""
    redline = str(entry["redline"])
    if mode == "rush":
        return f"[SKILL_REDLINE:{domain}] {redline}"
    skill_rel = str(entry["skill_rel"])
    fp = _resolve_skill_file(repo_root, skill_rel)
    if fp is None:
        return f"[SKILL_REDLINE:{domain}] {redline}"
    try:
        raw = fp.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return f"[SKILL_REDLINE:{domain}] {redline}"
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            raw = parts[2].strip()
    if len(raw) > 3500:
        raw = raw[:3500].rstrip() + "\n...[truncated]"
    return f"[AUTO_SKILL:{domain} ({skill_rel})]\n{raw}"


def _inject_skills_for_domains(
    domains: list[str],
    mode: str,
    state_root: Path,
    state_file: Path,
    data: dict[str, Any],
    repo_root: Path,
) -> list[str]:
    if not domains:
        return []
    raw_injected = data.get("__injected_skills__")
    injected: dict[str, str] = {}
    if isinstance(raw_injected, dict):
        injected = {str(k): str(v) for k, v in raw_injected.items()}
    elif isinstance(raw_injected, list):
        injected = {str(k): "normal" for k in raw_injected}
    blocks: list[str] = []
    changed = False
    for domain in domains:
        prev_mode = injected.get(domain)
        if prev_mode is not None and not (prev_mode == "rush" and mode != "rush"):
            continue
        rendered = _format_skill_injection(domain, mode, repo_root)
        if rendered:
            blocks.append(rendered)
            injected[domain] = mode
            changed = True
    if changed:
        data["__injected_skills__"] = injected
        _save_json_dict(state_root, state_file, data)
    return blocks
_CONSTRAINT_CUE_RE = re.compile(
    r"(?:不要|不能|不可|禁止|别|必须|务必|只能|只改|只看|记住|保留|确保|先.{0,8}再"
    r"|don't|do not|must|never|always|only|avoid|keep|ensure|without)",
    re.IGNORECASE,
)


def _extract_user_constraints(prompt_text: str) -> list[str]:
    extracted: list[str] = []
    for raw_line in re.split(r"[\r\n]+|[。；;]+", prompt_text):
        clause = re.sub(r"\s+", " ", raw_line).strip()
        if len(clause) < 4:
            continue
        if _CONSTRAINT_CUE_RE.search(clause):
            extracted.append(clause[:180])
    return extracted


_SCENARIO_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "debugging",
        re.compile(
            r"(?:报错|失败|卡住|异常|traceback|error|bug|crash|debug|fix)",
            re.IGNORECASE,
        ),
        "SCENARIO_HINT [debugging]: Trace root cause & read primary error/code before patching.",
    ),
    (
        "decision",
        re.compile(
            r"(?:选型|权衡|对比|该不该|方案|tradeoff|which option|should we|compare)",
            re.IGNORECASE,
        ),
        "SCENARIO_HINT [decision]: Compare concrete tradeoffs and reversible steps before acting.",
    ),
    (
        "subtraction",
        re.compile(
            r"(?:精简|冗余|清理|死代码|dead code|bloat|simplify|cleanup|subtract)",
            re.IGNORECASE,
        ),
        "SCENARIO_HINT [subtraction]: Check consumers/failures read-only before deleting code.",
    ),
)


def _detect_scenario_hints(prompt_text: str) -> list[str]:
    hints: list[str] = []
    for _name, pattern, msg in _SCENARIO_RULES:
        if pattern.search(prompt_text):
            hints.append(msg)
    return hints


def _hook_state_file(session_key: str) -> tuple[Path, Path]:
    state_root = _hook_state_dir()
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    return state_root, state_root / f"{digest}.json"


def _load_json_dict(path: Path) -> dict[str, Any]:
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return {}


def _save_json_dict(state_root: Path, path: Path, data: dict[str, Any]) -> None:
    import tempfile

    try:
        state_root.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".hook_", suffix=".tmp", dir=str(state_root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(data))
            os.replace(tmp_name, path)
        except OSError:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    except OSError:
        pass


def _handle_lifecycle_context_hook(
    hook_event: str, payload: dict[str, Any], session_key: str, repo_root: Path
) -> int:
    source = str(payload.get("source", "")).lower()
    state_root, state_file = _hook_state_file(session_key)
    data = _load_json_dict(state_file)
    state_dirty = False
    if source == "compact":
        data["__injected_skills__"] = {}
        state_dirty = True
    current_mode = str(data.get("__session_mode__", "normal")).lower()
    if current_mode not in _VALID_SESSION_MODES:
        current_mode = "normal"
    mode_notes: list[str] = []
    skill_blocks: list[str] = []
    latched: list[str] = [
        str(x) for x in (data.get("__user_constraints__") or []) if isinstance(x, str) and x.strip()
    ]
    prompt_raw = (
        payload.get("prompt") or payload.get("user_prompt") or payload.get("message") or ""
    )
    prompt_text = prompt_raw if isinstance(prompt_raw, str) else ""
    skip_prompt_route = False
    if hook_event == "UserPromptSubmit" and prompt_text.strip():
        intake_rec = data.get("__task_intake__")
        if (
            isinstance(intake_rec, dict)
            and intake_rec.get("awaiting_confirm") is True
            and _SHORT_CONFIRM_RE.match(prompt_text)
        ):
            intake_rec["awaiting_confirm"] = False
            data["__task_intake__"] = intake_rec
            _save_json_dict(state_root, state_file, data)
            mode_notes.append(
                "INTAKE_CONFIRMED: proceeding with aligned scope, risk, and mode."
            )
            skip_prompt_route = True
        new_mode = None if skip_prompt_route else _detect_session_mode_change(prompt_text)
        if new_mode is not None and new_mode != current_mode:
            prev_mode = current_mode
            current_mode = new_mode
            data["__session_mode__"] = current_mode
            if current_mode == "overhaul":
                data["__overhaul_preview_seen__"] = False
            state_dirty = True
            if current_mode == "rush":
                mode_notes.append(
                    "SESSION_MODE [rush]: red-line-only guardrails active; "
                    "PRD/docs/ceremony skipped; use non-destructive hide for unfinished entries; "
                    "gates softened to fail_on=critical (non-critical findings deferred)."
                )
            elif current_mode == "strict":
                mode_notes.append(
                    "SESSION_MODE [strict]: full audit guardrails active (fail_on=all)."
                )
            elif current_mode == "overhaul":
                mode_notes.append(
                    "SESSION_MODE [overhaul]: minimal-diff restraint lifted; extract data/action "
                    "inventory first, build a standalone real-data HTML Before/After preview for "
                    "UI overhauls (ban AI-slop tells), and wait for visual sign-off before "
                    "editing production files."
                )
            else:
                mode_notes.append(
                    "SESSION_MODE [normal]: standard workflow and full skill guardrails restored."
                )
            if prev_mode == "rush" and current_mode != "rush":
                raw_inj = data.get("__injected_skills__")
                if isinstance(raw_inj, dict):
                    data["__injected_skills__"] = {
                        str(k): str(v) for k, v in raw_inj.items() if str(v) != "rush"
                    }
                deferred = [
                    str(x)
                    for x in (data.get("__rush_deferred__") or [])
                    if isinstance(x, str) and x.strip()
                ]
                if deferred:
                    mode_notes.append(
                        f"RUSH_DEFERRED_CLEANUP ({len(deferred)} item(s)): "
                        + " | ".join(deferred)
                    )
                    data["__rush_deferred__"] = []
        new_items = _extract_user_constraints(prompt_text)
        if not new_items and not latched and len(prompt_text.strip()) >= 8:
            new_items = ["GOAL: " + re.sub(r"\s+", " ", prompt_text.strip())[:180]]
        for item in new_items:
            if item not in latched:
                latched.append(item)
                state_dirty = True
        if len(latched) > 10:
            latched = latched[-10:]
            state_dirty = True
        if state_dirty:
            data["__user_constraints__"] = latched
            _save_json_dict(state_root, state_file, data)
            state_dirty = False
        if not skip_prompt_route:
            prompt_domains = _match_skills_for_prompt(prompt_text)
            skill_blocks = _inject_skills_for_domains(
                prompt_domains, current_mode, state_root, state_file, data, repo_root
            )
    elif state_dirty:
        _save_json_dict(state_root, state_file, data)
    already = bool(data.get("__invariants_injected__"))
    scenario_hints: list[str] = []
    if hook_event == "UserPromptSubmit" and prompt_text.strip():
        scenario_hints = _detect_scenario_hints(prompt_text)
    if hook_event == "SessionStart" or source == "compact" or not already:
        data["__invariants_injected__"] = True
        _save_json_dict(state_root, state_file, data)
        parts = [_RUSH_COMPACT_INVARIANTS if current_mode == "rush" else _COMPACT_INVARIANTS]
        if latched:
            parts.append("USER CONSTRAINTS (AUTO-LATCHED): " + " | ".join(latched))
        grill_lock = _read_grill_lock(repo_root)
        if grill_lock is not None and current_mode != "rush":
            qs = grill_lock.get("blocking_questions") or []
            parts.append(f"ACTIVE GRILL LOCK ({len(qs)} unresolved): {qs[:5]}")
        failures_md = repo_root / "docs" / "failures.md"
        if failures_md.is_file() and current_mode != "rush":
            try:
                f_rows = [
                    ln
                    for ln in failures_md.read_text(encoding="utf-8", errors="replace").splitlines()
                    if ln.startswith("| `")
                ]
                if f_rows:
                    parts.append(
                        f"ACTIVE FAILURE LEDGER: {len(f_rows)} item(s) in docs/failures.md."
                    )
            except OSError:
                pass
        try:
            st = _run_git(
                ["git", "status", "--porcelain"],
                cwd=repo_root,
                timeout=1.0,
            )
            if st.returncode == 0 and st.stdout.strip():
                dirty = [ln[3:].strip() for ln in st.stdout.splitlines() if len(ln) > 3]
                parts.append(f"DIRTY WORKING TREE ({len(dirty)} file(s)): {', '.join(dirty[:5])}")
        except (OSError, subprocess.TimeoutExpired):
            pass
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": hook_event,
                        "additionalContext": "\n".join(
                            parts + mode_notes + skill_blocks + scenario_hints
                        ),
                    }
                },
                ensure_ascii=False,
            )
        )
    elif mode_notes or skill_blocks or scenario_hints:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": hook_event,
                        "additionalContext": "\n".join(mode_notes + skill_blocks + scenario_hints),
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def _check_concurrent_writer_warning(
    session_key: str, touched_file: Path, repo_root: Path
) -> str | None:
    state_root = _hook_state_dir()
    repo_digest = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:16]
    writers_file = state_root / f"writers_{repo_digest}.json"
    data = _load_json_dict(writers_file)
    fkey = str(touched_file.resolve())
    now = time.time()
    warn: str | None = None
    prev = data.get(fkey)
    if isinstance(prev, dict):
        prev_sid = str(prev.get("session_id", ""))
        prev_ts = prev.get("ts")
        if prev_sid and prev_sid != session_key and isinstance(prev_ts, (int, float)):
            age = int(max(0, now - float(prev_ts)))
            if age <= 120:
                warn = (
                    f"CONCURRENT_SESSION_WARNING ({touched_file.name}): "
                    f"another session wrote this file {age}s ago; re-read before editing."
                )
    data = {
        k: v
        for k, v in data.items()
        if isinstance(v, dict)
        and isinstance(v.get("ts"), (int, float))
        and now - float(v["ts"]) <= 3600
    }
    data[fkey] = {"session_id": session_key, "ts": now}
    _save_json_dict(state_root, writers_file, data)
    return warn


def _run_diff_bound_stop_tests(repo_root: Path, session_key: str) -> str | None:
    try:
        st_proc = _run_git(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            timeout=2.0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if st_proc.returncode != 0 or not st_proc.stdout.strip():
        return None
    matched: list[str] = []
    seen: set[str] = set()
    for ln in st_proc.stdout.splitlines():
        if len(ln) < 4:
            continue
        rel_str = ln[3:].strip().split(" -> ")[-1].strip().strip('"')
        p = Path(rel_str)
        if p.suffix.lower() != ".py":
            continue
        if p.parts and p.parts[0] in {"tests", "test"} and p.name.startswith("test_"):
            cand = (repo_root / p).resolve()
        else:
            cand = (repo_root / "tests" / f"test_{p.stem}.py").resolve()
        if cand.is_file():
            try:
                rel_cand = cand.relative_to(repo_root.resolve()).as_posix()
            except ValueError:
                rel_cand = str(cand)
            if rel_cand not in seen:
                seen.add(rel_cand)
                matched.append(rel_cand)
    if not matched:
        return None
    try:
        df_proc = _run_git(
            ["git", "diff", "HEAD"],
            cwd=repo_root,
            timeout=2.0,
        )
        diff_blob = df_proc.stdout if df_proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        diff_blob = ""
    untracked_parts = []
    for ln in st_proc.stdout.splitlines():
        if ln.startswith("?? "):
            up = repo_root / ln[3:].strip().strip(chr(34))
            if up.is_file() and up.suffix.lower() == ".py":
                untracked_parts.append(
                    up.name + ":" + hashlib.sha256(up.read_bytes()).hexdigest()[:12]
                )
    diff_hash = hashlib.sha256(
        (st_proc.stdout + "\n" + diff_blob + "\n" + "|".join(untracked_parts)).encode("utf-8")
    ).hexdigest()[:16]
    state_root, state_file = _hook_state_file(session_key)
    data = _load_json_dict(state_file)
    if data.get("__stop_tests_passed_hash__") == diff_hash:
        return None
    try:
        t_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *matched],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8.0,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"STOP_ASSOCIATED_TESTS_FAILED ({len(matched)} file(s)): pytest timed out after 8s"
    except OSError as exc:
        return f"STOP_ASSOCIATED_TESTS_FAILED ({len(matched)} file(s)): {exc}"
    if t_proc.returncode != 0:
        tail = (t_proc.stdout or t_proc.stderr or "").strip().splitlines()
        summary = tail[-1][:180] if tail else f"exit {t_proc.returncode}"
        return f"STOP_ASSOCIATED_TESTS_FAILED ({', '.join(matched)}): {summary}"
    data["__stop_tests_passed_hash__"] = diff_hash
    _save_json_dict(state_root, state_file, data)
    return None


def _resolve_daemon_port(
    args: argparse.Namespace, target: Path, *, auto_launch: bool = False
) -> int | None:
    d_port = getattr(args, "daemon_port", None)
    if d_port is not None:
        return int(d_port)
    raw_dp = os.environ.get("DEV_SKILLS_DAEMON_PORT", "").strip()
    if raw_dp.isdigit():
        return int(raw_dp)
    cfg_dp = _ensure_gate("gate_common").load_repo_config(target).get("daemon_port")
    if isinstance(cfg_dp, int) and cfg_dp > 0:
        return cfg_dp
    import deliver_daemon  # noqa: E402

    running = deliver_daemon.resolve_running_daemon_port(target)
    if running is not None:
        return running
    if auto_launch and os.environ.get("DEV_SKILLS_DAEMON_AUTO_LAUNCH", "1") != "0":
        return deliver_daemon.ensure_daemon_background(target)
    return None


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    target = args.target
    hook_event = ""
    hook_tool_name = ""
    session_key = ""
    touched_file: Path | None = None
    hook_tool_input: dict[str, Any] | None = None
    repo_root = target
    stop_run_tests = False
    cursor_mode = False
    if args.command == "init":
        import install_skills

        root = Path(args.target).resolve()
        if args.host == "auto":
            hosts = [h for h in ("claude", "codex", "cursor") if (root / f".{h}").is_dir()]
            if not hosts:
                home = Path.home()
                hosts = [h for h in ("claude", "codex", "cursor") if (home / f".{h}").is_dir()]
            if not hosts:
                hosts = ["claude"]
        elif args.host == "all":
            hosts = ["claude", "codex", "cursor"]
        else:
            hosts = [args.host]
        if not getattr(args, "refresh", False):
            for h in hosts:
                install_skills.write_host_hooks(root, host=h, portable=not args.local)
        cfg_path = root / ".dev-skills.json"
        cfg_data: dict[str, Any] = {}
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg_data = loaded
            except (OSError, json.JSONDecodeError):
                cfg_data = {}
        cfg_data.setdefault("profile", "auto")
        cfg_data.setdefault("diff_base", "auto")
        cfg_data.setdefault("fail_on", "critical")
        cfg_data.setdefault("stop_tests", True)
        cfg_data.setdefault("vibecheck", True)
        if "project_guards" not in cfg_data:
            vc_init = _run_vibecheck_preflight(root, profile="fast")
            detected_cmds = [
                {"name": g["name"], "command": g["command"]}
                for g in (vc_init or {}).get("project_guards", [])
                if g.get("command")
            ]
            if detected_cmds:
                cfg_data["project_guards"] = detected_cmds
        if getattr(args, "daemon_port", None) is not None:
            cfg_data["daemon_port"] = int(args.daemon_port)
        sealed = 0
        if not args.no_baseline:
            rep_init = run_deliver_gate(
                root, profile=str(cfg_data["profile"]), full_repo=True, no_baseline=True
            )
            raw_findings = rep_init.get("findings", [])
            if raw_findings:
                bl_path = root / ".dev-skills-baseline.json"
                objs = [
                    type(
                        "_F",
                        (),
                        {"rule_id": f["rule_id"], "file": f["file"], "detail": f.get("detail", "")},
                    )()
                    for f in raw_findings
                ]
                gc_mod = _ensure_gate("gate_common")
                sealed = gc_mod.write_baseline(bl_path, objs, root_id=root.name)
                cfg_data["baseline"] = ".dev-skills-baseline.json"
        cfg_path.write_text(json.dumps(cfg_data, indent=2) + "\n", encoding="utf-8")
        print(f"[INIT] hosts={hosts} config={cfg_path.name} baseline_sealed={sealed}")
        return 0

    if args.command == "intake":
        root = Path(args.target).resolve()
        st_root_in, st_file_in = _hook_state_file(args.session_id)
        st_data_in = _load_json_dict(st_file_in)
        raw_mode = str(args.mode).lower()
        sess_mode = "normal" if raw_mode == "surgical" else raw_mode
        if sess_mode not in _VALID_SESSION_MODES:
            sess_mode = "normal"
        req_domains: list[str] = []
        for tok in str(args.domains or "").split(","):
            dom = tok.strip().lower()
            if dom and dom in _SKILL_ROUTE_BY_DOMAIN and dom not in req_domains:
                req_domains.append(dom)
                if len(req_domains) >= 2:
                    break
        st_data_in["__session_mode__"] = sess_mode
        if sess_mode == "overhaul":
            st_data_in["__overhaul_preview_seen__"] = False
        st_data_in["__task_intake__"] = {
            "risk": str(args.risk),
            "mode": raw_mode,
            "domains": req_domains,
            "awaiting_confirm": bool(args.awaiting_confirm),
        }
        _save_json_dict(st_root_in, st_file_in, st_data_in)
        injected_blocks = _inject_skills_for_domains(
            req_domains, sess_mode, st_root_in, st_file_in, st_data_in, root
        )
        print(
            json.dumps(
                {
                    "status": "recorded",
                    "session_mode": sess_mode,
                    "risk": str(args.risk),
                    "mode": raw_mode,
                    "domains": req_domains,
                    "awaiting_confirm": bool(args.awaiting_confirm),
                    "injected_skills": injected_blocks,
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.command == "serve":
        import deliver_daemon  # noqa: E402

        daemon = deliver_daemon.DeliverDaemon(
            port=args.port,
            idle_timeout_sec=args.idle_ttl,
            state_file=args.state_file,
            root=Path(args.target),
        )
        daemon.write_state()
        daemon._start_idle_watchdog()
        print(f"[SERVE] deliver_daemon listening on 127.0.0.1:{daemon.port}", flush=True)
        try:
            daemon.server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            daemon.stop()
        return 0
    if args.command == "doctor":
        doc_rep = run_doctor(target)
        if args.format == "json":
            print(json.dumps(doc_rep, ensure_ascii=False, indent=2))
        else:
            ok_cnt = sum(1 for c in doc_rep["checks"] if c["passed"])
            total_cnt = len(doc_rep["checks"])
            tag = "PASS" if doc_rep["passed"] else "FAIL"
            print(f"[{tag}] doctor: {ok_cnt}/{total_cnt} check(s) passed")
            for c in doc_rep["checks"]:
                c_tag = "OK" if c["passed"] else "FAIL"
                print(f"  - [{c_tag}] {c['name']}: {c['detail']}")
        return 0 if doc_rep["passed"] else 1
    if args.command == "audit-ignores":
        _load_gates()
        ign = gate_common.scan_expiring_ignores(target, within_days=args.days)
        if args.format == "json":
            print(json.dumps(ign, ensure_ascii=False, indent=2))
        else:
            exp, soon = ign["expired"], ign["expiring_soon"]
            print(f"[audit-ignores] expired={len(exp)} expiring_within_{args.days}d={len(soon)}")
            for rec in exp + soon:
                tag = "EXPIRED" if rec["days_left"] < 0 else "EXPIRING"
                print(f"  - {tag} {rec['file']}:{rec['line']} (expires={rec['expires']})")
        return 1 if ign["expired"] else 0
    if args.command == "hook":
        hook_t0 = time.monotonic()
        raw_budget = os.environ.get("DEV_SKILLS_HOOK_TIMEOUT_SEC", "").strip()
        custom_budget: float | None = None
        if raw_budget:
            try:
                parsed_budget = float(raw_budget)
                if parsed_budget > 0:
                    custom_budget = parsed_budget
            except ValueError:
                pass
        try:
            if not sys.stdin.isatty():
                raw = sys.stdin.read().strip()
                if not raw:
                    return _emit_hook_block(hook_event, "empty hook payload")
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    return _emit_hook_block(hook_event, "invalid hook JSON payload")
                if not isinstance(payload, dict):
                    return _emit_hook_block(hook_event, "hook payload must be a JSON object")
                raw_hook_event = str(payload.get("hook_event_name", ""))
                cursor_mode = bool(
                    payload.get("cursor_version") or raw_hook_event in _HOOK_EVENT_ALIASES
                )
                hook_event = _HOOK_EVENT_ALIASES.get(raw_hook_event, raw_hook_event)
                if hook_event and hook_event not in ALLOWED_HOOK_EVENTS:
                    return _emit_hook_block(
                        hook_event,
                        f"unsupported hook_event_name: {raw_hook_event}",
                        cursor_mode=cursor_mode,
                    )
                if raw_hook_event == "beforeShellExecution" and "tool_name" not in payload:
                    payload = dict(payload)
                    payload["tool_name"] = "Shell"
                    payload["tool_input"] = {"command": payload.get("command", "")}
                elif raw_hook_event == "beforeReadFile" and "tool_name" not in payload:
                    payload = dict(payload)
                    payload["tool_name"] = "Read"
                    payload["tool_input"] = {"file_path": payload.get("file_path", "")}
                if hook_event == "Stop" and payload.get("stop_hook_active") is True:
                    return 0
                _hook_cfg = (
                    _ensure_gate("gate_common").load_repo_config(repo_root)
                    if hook_event == "Stop"
                    else {}
                )
                stop_run_tests = hook_event == "Stop" and (
                    os.environ.get("DEV_SKILLS_STOP_TESTS") == "1"
                    or payload.get("run_affected_tests") is True
                    or _hook_cfg.get("stop_tests") is True
                )
                hook_tool_name = ""
                if hook_event in {"PreToolUse", "PostToolUse"}:
                    tname = payload.get("tool_name")
                    if isinstance(tname, str):
                        hook_tool_name = tname.strip()
                if hook_event == "PreToolUse":
                    if not hook_tool_name:
                        return _emit_hook_block(hook_event, "PreToolUse payload missing tool_name")
                    if hook_tool_name in READ_ONLY_TOOLS:
                        ti_ro = payload.get("tool_input")
                        if isinstance(ti_ro, dict) and hook_tool_name in {
                            "Read",
                            "View",
                            "Grep",
                            "aki__read_text_file",
                            "aki__search_content",
                        }:
                            ro_path = str(ti_ro.get("file_path") or ti_ro.get("path") or "").strip()
                            if ro_path and _SECRET_FILE_PATH_RE.search(ro_path.replace("\\", "/")):
                                return _emit_hook_block(
                                    hook_event,
                                    "SECRET_READ_BLOCKED: reading plaintext "
                                    ".env/secret/key file is blocked",
                                    cursor_mode=cursor_mode,
                                )
                        return 0
                cwd_val = payload.get("cwd")
                if cwd_val is None and isinstance(payload.get("workspace_roots"), list):
                    roots_list = payload["workspace_roots"]
                    if roots_list:
                        cwd_val = roots_list[0]
                if cwd_val is not None:
                    if (
                        not isinstance(cwd_val, str)
                        or not cwd_val.strip()
                        or "\x00" in cwd_val
                        or not Path(cwd_val).is_dir()
                    ):
                        return _emit_hook_block(hook_event, "invalid hook cwd")
                    target = Path(cwd_val)
                    repo_root = target
                session_key = str(
                    payload.get("session_id")
                    or payload.get("conversation_id")
                    or os.environ.get("CLAUDE_SESSION_ID")
                    or os.environ.get("CODEX_SESSION_ID")
                    or f"{repo_root.resolve()}::ppid={os.getppid()}"
                )
                if hook_event in {"SessionStart", "UserPromptSubmit"}:
                    return _handle_lifecycle_context_hook(
                        hook_event, payload, session_key, repo_root
                    )
                session_mode = _get_session_mode(session_key)
                effective_fail_on = (
                    "critical"
                    if session_mode == "rush"
                    else ("all" if session_mode == "strict" else args.fail_on)
                )
                if hook_event == "SubagentStop":
                    grill_lock = _read_grill_lock(repo_root)
                    if grill_lock is not None and session_mode != "rush":
                        qs = grill_lock.get("blocking_questions") or []
                        q_note = f" ({len(qs)} unresolved)" if isinstance(qs, list) and qs else ""
                        print(
                            json.dumps(
                                {
                                    "hookSpecificOutput": {
                                        "hookEventName": "SubagentStop",
                                        "additionalContext": (
                                            f"GRILL_LOCK_ACTIVE{q_note}: subagent returned while "
                                            "interview-grill has unanswered human questions. "
                                            "Do NOT output a plan/PRD/schedule; cross off "
                                            "repo-verified items and keep asking."
                                        ),
                                    }
                                }
                            )
                        )
                        return 0
                if hook_event == "Stop":
                    grill_lock = _read_grill_lock(repo_root)
                    last_msg = str(payload.get("last_assistant_message") or "")
                    if grill_lock is not None and _PSEUDO_PLAN_TEXT_RE.search(last_msg):
                        if session_mode == "rush":
                            _record_rush_deferred(session_key, "GRILL_LOCK_STOP_DEFERRED")
                        else:
                            return _emit_hook_block(
                                "Stop",
                                "GRILL_LOCK_ACTIVE: detected plan/step output in response while "
                                ".claude/.grill-lock.json is open; ask remaining questions instead",
                                cursor_mode=cursor_mode,
                            )
                    if _CLAIM_ALL_TESTS_RE.search(last_msg):
                        _, st_file = _hook_state_file(session_key)
                        st_data = _load_json_dict(st_file)
                        has_test = bool(st_data.get("__last_test_ts__"))
                        is_sub = bool(st_data.get("__last_test_subset__"))
                        if not has_test or is_sub:
                            return _emit_hook_block(
                                "Stop",
                                "CLAIM_WITHOUT_EVIDENCE: response claims all tests passed, "
                                "but no full test run was recorded (missing or subset)",
                                cursor_mode=cursor_mode,
                            )
                if hook_event in {"PreToolUse", "PostToolUse"}:
                    ti = payload.get("tool_input")
                    if isinstance(ti, dict):
                        hook_tool_input = ti
                        if hook_event == "PreToolUse" and hook_tool_name.lower() in {
                            "bash",
                            "shell",
                            "run_command",
                            "aki__run_cmd",
                        }:
                            cmd_str = ti.get("command")
                            if isinstance(cmd_str, str) and cmd_str.strip():
                                bash_err = _inspect_bash_command(cmd_str, repo_root)
                                if bash_err:
                                    return _emit_hook_block(
                                        hook_event, bash_err, cursor_mode=cursor_mode
                                    )
                                return 0
                        fp_val = ti.get("file_path") or ti.get("path") or ti.get("source")
                        if (
                            hook_event == "PreToolUse"
                            and isinstance(ti.get("destination"), str)
                            and ti.get("destination", "").strip()
                        ):
                            dst_fp = Path(ti["destination"])
                            if not dst_fp.is_absolute():
                                dst_fp = repo_root / dst_fp
                            dst_err = _inspect_tool_path(
                                dst_fp, repo_root, hook_tool_name, hook_tool_input, session_key
                            )
                            if dst_err:
                                return _emit_hook_block(
                                    hook_event, dst_err, cursor_mode=cursor_mode
                                )
                        if isinstance(fp_val, str) and fp_val.strip() and chr(0) not in fp_val:
                            cand_fp = Path(fp_val)
                            if not cand_fp.is_absolute():
                                cand_fp = target / cand_fp
                            if hook_event == "PreToolUse":
                                path_err = _inspect_tool_path(
                                    cand_fp,
                                    repo_root,
                                    hook_tool_name,
                                    hook_tool_input,
                                    session_key,
                                )
                                if path_err:
                                    return _emit_hook_block(
                                        hook_event, path_err, cursor_mode=cursor_mode
                                    )
                            if cand_fp.is_file():
                                target = cand_fp
                                touched_file = cand_fp
                            elif hook_event == "PreToolUse" and isinstance(ti.get("content"), str):
                                import tempfile
                                with tempfile.TemporaryDirectory() as _hk_tmp:
                                    _tmp_fp = Path(_hk_tmp) / cand_fp.name
                                    _tmp_fp.write_text(ti["content"], encoding="utf-8")
                                    _rep = run_deliver_gate(
                                        _tmp_fp,
                                        lang=args.lang,
                                        strict_unknown=not args.allow_unknown,
                                        no_suppress=args.no_suppress,
                                        profile=args.profile,
                                        tier=args.tier,
                                        fail_on=effective_fail_on,
                                    )
                                    failures_new = [
                                        f
                                        for f in (_rep.get("failures") or [])
                                        if not str(f).startswith("no_scannable_files")
                                    ]
                                    if not _rep["passed"] and failures_new:
                                        return _emit_hook_block(
                                            hook_event,
                                            "; ".join(failures_new),
                                            cursor_mode=cursor_mode,
                                        )
                                    if session_mode == "rush":
                                        for f_item in _rep.get("findings") or []:
                                            rid = f_item.get("rule_id", "FINDING")
                                            _record_rush_deferred(
                                                session_key, f"{rid} ({cand_fp.name})"
                                            )
                                st_root_new, st_file_new = _hook_state_file(session_key)
                                st_data_new = _load_json_dict(st_file_new)
                                new_ctx = _inject_skills_for_domains(
                                    _match_skills_for_path(cand_fp, repo_root),
                                    session_mode,
                                    st_root_new,
                                    st_file_new,
                                    st_data_new,
                                    repo_root,
                                )
                                new_ctx.extend(
                                    _build_runtime_risk_guard(
                                        cand_fp,
                                        repo_root,
                                        session_mode,
                                        st_root_new,
                                        st_file_new,
                                        st_data_new,
                                    )
                                )
                                if new_ctx:
                                    print(
                                        json.dumps(
                                            {
                                                "hookSpecificOutput": {
                                                    "hookEventName": "PreToolUse",
                                                    "additionalContext": "\n".join(new_ctx),
                                                }
                                            },
                                            ensure_ascii=False,
                                        )
                                    )
                                return 0
                            elif hook_event == "PreToolUse":
                                st_root_new, st_file_new = _hook_state_file(session_key)
                                st_data_new = _load_json_dict(st_file_new)
                                new_ctx = _inject_skills_for_domains(
                                    _match_skills_for_path(cand_fp, repo_root),
                                    session_mode,
                                    st_root_new,
                                    st_file_new,
                                    st_data_new,
                                    repo_root,
                                )
                                new_ctx.extend(
                                    _build_runtime_risk_guard(
                                        cand_fp,
                                        repo_root,
                                        session_mode,
                                        st_root_new,
                                        st_file_new,
                                        st_data_new,
                                    )
                                )
                                if new_ctx:
                                    print(
                                        json.dumps(
                                            {
                                                "hookSpecificOutput": {
                                                    "hookEventName": "PreToolUse",
                                                    "additionalContext": "\n".join(new_ctx),
                                                }
                                            },
                                            ensure_ascii=False,
                                        )
                                    )
                                return 0
            prd = args.prd
            arch = args.arch
            manifest = args.manifest
            if prd is None and arch is None:
                prd, arch, auto_manifest, auto_err = _auto_discover_handoff(target)
                if auto_err:
                    return _emit_hook_block(hook_event, f"handoff_gate: {auto_err}")
                if manifest is None:
                    manifest = auto_manifest
            budget_sec = (
                custom_budget if custom_budget is not None else (10.0 if stop_run_tests else 3.0)
            )
            remaining_sec = max(0.05, budget_sec - (time.monotonic() - hook_t0))
            gate_box: dict[str, Any] = {}

            session_mode = locals().get("session_mode", "normal")
            effective_fail_on = locals().get("effective_fail_on", args.fail_on)

            def _run_gate_worker() -> None:
                try:
                    if hook_event == "Stop" and touched_file is None:
                        hk_port = _resolve_daemon_port(args, target)
                        if hk_port is not None:
                            try:
                                import deliver_daemon  # noqa: E402

                                d_rep = deliver_daemon.query_daemon(
                                    hk_port,
                                    {
                                        "root": str(target),
                                        "lang": args.lang,
                                        "diff_base": "auto",
                                        "profile": args.profile,
                                        "tier": args.tier,
                                        "exclude": list(args.exclude or []),
                                        "fail_on": effective_fail_on,
                                        "strict_unknown": not args.allow_unknown,
                                        "no_suppress": args.no_suppress,
                                        "strict_semantic": getattr(args, "strict_semantic", False),
                                        "require_runtime": args.require_runtime,
                                        "allow_skipped_engines": args.allow_skipped_engines,
                                        "full_repo": getattr(args, "full_repo", False),
                                        "diff_tracked_only": args.diff_tracked_only,
                                        "baseline": str(args.baseline) if args.baseline else None,
                                    },
                                )
                                if (
                                    isinstance(d_rep, dict)
                                    and "status" in d_rep
                                    and "error" not in d_rep
                                ):
                                    gate_box["rep"] = d_rep
                                    return
                            except OSError:
                                pass
                    gate_box["rep"] = run_deliver_gate(
                        target,
                        lang=args.lang,
                        strict_unknown=not args.allow_unknown,
                        require_runtime=args.require_runtime,
                        no_suppress=args.no_suppress,
                        prd=prd,
                        arch=arch,
                        impl=args.impl,
                        manifest=manifest,
                        html_targets=args.html,
                        exclude_paths=args.exclude,
                        profile=args.profile,
                        baseline_path=args.baseline,
                        tier=args.tier,
                        diff_base=(
                            "auto" if hook_event == "Stop" and touched_file is None else None
                        ),
                        fail_on=effective_fail_on,
                        cache_only_index=(hook_event == "PreToolUse"),
                        auto_targets=False,
                    )
                except Exception as worker_exc:  # noqa: BLE001
                    gate_box["exc"] = worker_exc

            worker = threading.Thread(target=_run_gate_worker, daemon=True)
            worker.start()
            worker.join(timeout=remaining_sec)
            if worker.is_alive():
                msg = (
                    f"HOOK_WATCHDOG_TIMEOUT: deliver_gate exceeded {budget_sec:.1f}s "
                    f"hook budget for {hook_event}"
                )
                if os.environ.get("DEV_SKILLS_HOOK_FAIL_OPEN") != "1":
                    return _emit_hook_block(hook_event, msg, cursor_mode=cursor_mode)
                if hook_event in {"PreToolUse", "PostToolUse", "SubagentStop"}:
                    print(
                        json.dumps(
                            {
                                "hookSpecificOutput": {
                                    "hookEventName": hook_event,
                                    "additionalContext": msg,
                                }
                            }
                        )
                    )
                else:
                    print(msg, file=sys.stderr)
                return 0
            if "exc" in gate_box:
                raise gate_box["exc"]
            rep = gate_box["rep"]
            fail_count = 0
            doom_count = 0
            if hook_event == "PostToolUse":
                skey = session_key or str(repo_root.resolve())
                if touched_file is not None:
                    fail_count = _update_stop_loss_count(skey, touched_file, rep["passed"])
                if hook_tool_name:
                    doom_count = _update_doom_loop_state(skey, hook_tool_name, hook_tool_input)
                if hook_tool_name.lower() in {"bash", "shell", "run_command", "aki__run_cmd"}:
                    cmd_str = str((hook_tool_input or {}).get("command") or "")
                    if _TEST_CMD_RE.search(cmd_str):
                        st_root, st_file = _hook_state_file(skey)
                        st_data = _load_json_dict(st_file)
                        st_data["__last_test_cmd__"] = cmd_str[:160]
                        st_data["__last_test_ts__"] = time.time()
                        st_data["__last_test_subset__"] = bool(
                            re.search(r"(?:\s(?:-k|--grep|-t)\s|::)", cmd_str)
                        )
                        _save_json_dict(st_root, st_file, st_data)
            if rep["passed"]:
                if session_mode == "rush" and session_key:
                    for f_item in rep.get("findings") or []:
                        rid = f_item.get("rule_id", "FINDING")
                        fname = f_item.get("file", target.name)
                        _record_rush_deferred(session_key, f"{rid} ({fname})")
                if (
                    hook_event == "PostToolUse"
                    and doom_count >= 3
                    and hook_tool_name not in {"Edit", "Write", "MultiEdit"}
                ):
                    return _emit_hook_block(
                        hook_event,
                        f"DOOM_LOOP_DETECTED ({doom_count}x {hook_tool_name}): "
                        "load skills/systematic-debugging/references/root-cause-checklist.md",
                    )
                if hook_event == "Stop" and stop_run_tests:
                    if session_mode == "rush":
                        _record_rush_deferred(session_key, "STOP_TESTS_DEFERRED")
                    else:
                        test_err = _run_diff_bound_stop_tests(
                            repo_root, session_key or str(repo_root.resolve())
                        )
                        if test_err:
                            return _emit_hook_block(hook_event, test_err)
                if hook_event == "PreToolUse" and touched_file is not None:
                    ctx_parts: list[str] = []
                    skey_pre = session_key or str(repo_root.resolve())
                    st_root_pre, st_file_pre = _hook_state_file(skey_pre)
                    st_data_pre = _load_json_dict(st_file_pre)
                    ctx_parts.extend(
                        _inject_skills_for_domains(
                            _match_skills_for_path(touched_file, repo_root),
                            session_mode,
                            st_root_pre,
                            st_file_pre,
                            st_data_pre,
                            repo_root,
                        )
                    )
                    ctx_parts.extend(
                        _build_runtime_risk_guard(
                            touched_file,
                            repo_root,
                            session_mode,
                            st_root_pre,
                            st_file_pre,
                            st_data_pre,
                        )
                    )
                    conc_warn = _check_concurrent_writer_warning(
                        skey_pre, touched_file, repo_root
                    )
                    if conc_warn:
                        ctx_parts.append(conc_warn)
                    hist_hits = _lookup_historical_failures(touched_file, repo_root)
                    if hist_hits:
                        ctx_parts.append(
                            f"HISTORICAL_FAILURE_HINT ({touched_file.name}): "
                            + " | ".join(hist_hits)
                        )
                    high_blast = _is_high_blast_path(touched_file, repo_root)
                    sym = _extract_probe_symbol(touched_file, hook_tool_input)
                    within_budget = (time.monotonic() - hook_t0) < (budget_sec * 0.8)
                    callers: list[str] = []
                    if sym and within_budget:
                        hk_port = _resolve_daemon_port(args, repo_root, auto_launch=True)
                        if hk_port is not None:
                            try:
                                import deliver_daemon  # noqa: E402

                                rel_t = (
                                    touched_file.resolve()
                                    .relative_to(repo_root.resolve())
                                    .as_posix()
                                )
                                c_rep = deliver_daemon.query_daemon_callers(
                                    hk_port,
                                    {
                                        "root": str(repo_root),
                                        "symbol": sym,
                                        "touched_file": rel_t,
                                    },
                                )
                                callers = list(c_rep.get("callers") or [])
                            except (OSError, ValueError):
                                callers = []
                        if len(callers) < 2:
                            for gf in _find_cross_file_callers(touched_file, repo_root, sym):
                                if gf not in callers:
                                    callers.append(gf)
                    if high_blast or len(callers) >= 2:
                        caller_note = (
                            f" Callers/tests referencing `{sym}` ({len(callers)}): "
                            f"{', '.join(callers)}."
                            if callers
                            else ""
                        )
                        ctx_parts.append(
                            f"CHANGE_IMPACT_HINT ({touched_file.name}): "
                            + (
                                "high-blast-radius path; "
                                if high_blast
                                else f"shared symbol `{sym}` referenced across files; "
                            )
                            + "preserve caller contracts (prefer optional params/new helper), "
                            "skip opportunistic edits outside target slice, and confirm "
                            "reversibility per skills/change-impact/SKILL.md." + caller_note
                        )
                    if ctx_parts:
                        print(
                            json.dumps(
                                {
                                    "hookSpecificOutput": {
                                        "hookEventName": "PreToolUse",
                                        "additionalContext": "\n".join(ctx_parts),
                                    }
                                },
                                ensure_ascii=False,
                            )
                        )
                return 0
            reason = (
                _to_agent_summary(rep).strip()
                if rep.get("findings")
                else ", ".join(rep["failures"])
            )
            if hook_event == "PostToolUse" and touched_file is not None and fail_count >= 2:
                reason += (
                    f"\nSTOP_LOSS_TRIGGERED (2+ consecutive failures on {touched_file.name}): "
                    "stop patching the same symptom and load "
                    "skills/systematic-debugging/references/root-cause-checklist.md"
                )
            return _emit_hook_block(hook_event, reason, cursor_mode=cursor_mode)
        except Exception as exc:
            return _emit_hook_block(hook_event, f"deliver_gate hook internal error: {exc}")

    if getattr(args, "fix", False):
        _load_gates()
        import verified_autofix  # noqa: E402

        doc_fixed = doc_gate.sync_doc_counts(target) if target.is_dir() else 0
        sec_fixed = sec_gate.apply_safe_fixes(target, exclude_paths=args.exclude)
        af_res = verified_autofix.apply_verified_fixes(target, exclude_paths=args.exclude)
        af_fixed = int(af_res.get("fixed_count") or 0)
        if args.format == "text" and (doc_fixed or sec_fixed or af_fixed):
            print(
                f"[FIX] applied safe fixes (doc_counts={doc_fixed}, "
                f"sec_files={sec_fixed}, verified_autofix={af_fixed})"
            )
    if (
        getattr(args, "changed", False)
        and not args.diff_base
        and not getattr(args, "full_repo", False)
    ):
        args.diff_base = "HEAD"
    rep: dict[str, Any] | None = None
    d_port = _resolve_daemon_port(args, target)
    if (
        d_port is not None
        and not getattr(args, "fix", False)
        and not getattr(args, "with_vibecheck", False)
        and not getattr(args, "with_project_guards", False)
    ):
        try:
            import deliver_daemon  # noqa: E402

            d_rep = deliver_daemon.query_daemon(
                d_port,
                {
                    "root": str(target),
                    "lang": args.lang,
                    "diff_base": args.diff_base,
                    "diff_tracked_only": args.diff_tracked_only,
                    "profile": args.profile,
                    "tier": args.tier,
                    "exclude": list(args.exclude or []),
                    "fail_on": args.fail_on,
                    "strict_unknown": not args.allow_unknown,
                    "no_suppress": args.no_suppress,
                    "strict_semantic": getattr(args, "strict_semantic", False),
                    "require_runtime": args.require_runtime,
                    "allow_skipped_engines": args.allow_skipped_engines,
                    "full_repo": getattr(args, "full_repo", False),
                    "baseline": str(args.baseline) if args.baseline else None,
                },
            )
            if isinstance(d_rep, dict) and "status" in d_rep and "error" not in d_rep:
                rep = d_rep
        except OSError:
            rep = None
    if rep is None:
        rep = run_deliver_gate(
            target,
            lang=args.lang,
            strict_unknown=not args.allow_unknown,
            require_runtime=args.require_runtime,
            no_suppress=args.no_suppress,
            prd=args.prd,
            arch=args.arch,
            impl=args.impl,
            manifest=args.manifest,
            html_targets=args.html,
            exclude_paths=args.exclude,
            profile=args.profile,
            baseline_path=args.baseline,
            tier=args.tier,
            diff_base=args.diff_base,
            diff_tracked_only=args.diff_tracked_only,
            fail_on=args.fail_on,
            allow_skipped_engines=args.allow_skipped_engines,
            full_repo=getattr(args, "full_repo", False),
            mutation_test_cmd=getattr(args, "mutation_test_cmd", None),
            strict_semantic=getattr(args, "strict_semantic", False),
            no_baseline=getattr(args, "no_baseline", False),
            asgi_app_spec=getattr(args, "asgi_app", None),
            auto_targets=not getattr(args, "no_auto_targets", False),
            with_vibecheck=getattr(args, "with_vibecheck", False),
            with_project_guards=getattr(args, "with_project_guards", False),
            with_ci_lint=not getattr(args, "no_ci_lint", False),
        )
    if args.sarif_out is not None:
        args.sarif_out.parent.mkdir(parents=True, exist_ok=True)
        args.sarif_out.write_text(
            json.dumps(_to_sarif(rep), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.summary_out is not None:
        args.summary_out.parent.mkdir(parents=True, exist_ok=True)
        with args.summary_out.open("a", encoding="utf-8") as sf:
            sf.write(_to_markdown_summary(rep))
    if getattr(args, "telemetry_out", None) is not None:
        from datetime import datetime, timezone

        args.telemetry_out.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).isoformat()
        with args.telemetry_out.open("a", encoding="utf-8") as tf:
            for f in rep.get("findings", []):
                rec = {
                    "ts": ts,
                    "target": str(args.target),
                    "profile": rep.get("profile"),
                    "rule_id": f.get("rule_id"),
                    "gate": f.get("gate"),
                    "severity": f.get("severity"),
                    "file": f.get("file"),
                    "line": f.get("line"),
                }
                tf.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if args.format == "json":
        rendered = json.dumps(rep, ensure_ascii=False, indent=2) + "\n"
    elif args.format == "markdown":
        rendered = _to_markdown_summary(rep)
    elif args.format == "sarif":
        rendered = json.dumps(_to_sarif(rep), ensure_ascii=False, indent=2) + "\n"
    elif args.format == "agent":
        rendered = _to_agent_summary(rep)
    elif rep["passed"]:
        skipped_eng = rep.get("skipped_engines") or []
        if skipped_eng:
            rendered = (
                f"[PARTIAL_PASS] deliver_gate partial ({', '.join(rep['checked'])}); "
                f"l3b_runner: PARTIAL_PASS (skipped: {', '.join(skipped_eng)})\n"
            )
        else:
            rendered = f"[PASS] deliver_gate clean ({', '.join(rep['checked'])})\n"
        for w in rep.get("warnings") or []:
            rendered += f"[WARN] {_format_warning_text(w)}\n"
    else:
        lines: list[str] = [f"[FAIL] {item}" for item in rep["failures"]]
        by_rule: dict[str, list[dict[str, Any]]] = {}
        for f in rep.get("findings", []):
            by_rule.setdefault(str(f.get("rule_id", "UNKNOWN")), []).append(f)

        def _prio(rid: str) -> tuple[int, str]:
            if rid.startswith(("SEC_", "DB_", "BE_AUTH_", "DIFF_ANTI_CHEAT")):
                return (0, rid)
            if rid.startswith(("BE_", "AI_", "REL_", "CONTRACT_")):
                return (1, rid)
            return (2, rid)

        for rid in sorted(by_rule, key=_prio):
            items = by_rule[rid]
            locs = ", ".join(f"{x.get('file')}:{x.get('line')}" for x in items[:3])
            extra = f" (+{len(items) - 3} more)" if len(items) > 3 else ""
            lines.append(f"  - {rid} ({len(items)}): {locs}{extra}")
        owners_sum = rep.get("owners_summary")
        if isinstance(owners_sum, dict) and owners_sum:
            top_o = ", ".join(f"{k}: {v}" for k, v in list(owners_sum.items())[:5])
            lines.append(f"  [Owners] {top_o}")
        for w in rep.get("warnings") or []:
            lines.append(f"[WARN] {_format_warning_text(w)}")
        rendered = "\n".join(lines) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
