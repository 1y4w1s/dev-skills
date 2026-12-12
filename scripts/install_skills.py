from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import sec_gate  # noqa: E402

HOST_REL_DIRS = {
    "claude": Path(".claude") / "skills" / "dev-skills",
    "codex": Path(".codex") / "skills" / "dev-skills",
    "cursor": Path(".cursor") / "skills" / "dev-skills",
}


def resolve_host_dest(host: str, home_dir: Path | None = None) -> Path:
    if host not in HOST_REL_DIRS:
        raise ValueError(f"Unsupported host: {host}")
    base = home_dir if home_dir is not None else Path.home()
    return base / HOST_REL_DIRS[host]


def sync_skills(
    source_root: Path,
    dest_dir: Path,
    *,
    dry_run: bool = False,
    skip_audit: bool = False,
) -> dict[str, Any]:
    skills_dir = source_root / "skills"
    if not skills_dir.is_dir():
        raise FileNotFoundError(f"skills directory not found: {skills_dir}")

    if not skip_audit:
        rep = sec_gate.check_path_report(skills_dir, lang="en")
        if not rep.passed:
            return {
                "status": "BLOCKED_BY_SEC_GATE",
                "passed": False,
                "installed": [],
                "findings": len(rep.findings),
            }

    skill_dirs = sorted(
        p for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()
    )
    installed: list[str] = []
    if not dry_run:
        dest_dir.mkdir(parents=True, exist_ok=True)
    for sdir in skill_dirs:
        target = dest_dir / sdir.name
        if not dry_run:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(
                sdir,
                target,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        installed.append(sdir.name)
    return {
        "status": "DRY_RUN" if dry_run else "INSTALLED",
        "passed": True,
        "dest": str(dest_dir),
        "count": len(installed),
        "installed": installed,
    }


def _tree_hashes(root_dir: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    if not root_dir.is_dir():
        return hashes
    for fp in sorted(root_dir.rglob("*")):
        if not fp.is_file():
            continue
        if "__pycache__" in fp.parts or fp.suffix == ".pyc":
            continue
        rel = fp.relative_to(root_dir).as_posix()
        hashes[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()
    return hashes


def verify_sync(source_root: Path, dest_dir: Path) -> dict[str, Any]:
    skills_dir = source_root / "skills"
    src_skills = {
        p.name: _tree_hashes(p)
        for p in skills_dir.iterdir()
        if p.is_dir() and (p / "SKILL.md").is_file()
    }
    drifted: list[str] = []
    for name, src_map in sorted(src_skills.items()):
        dst_map = _tree_hashes(dest_dir / name)
        if dst_map != src_map:
            drifted.append(name)
    return {
        "status": "PASS" if not drifted else "DRIFTED",
        "passed": len(drifted) == 0,
        "dest": str(dest_dir),
        "checked": len(src_skills),
        "drifted": drifted,
    }


def write_claude_hooks(
    project_root: Path,
    deliver_gate_path: Path | None = None,
    *,
    portable: bool = False,
) -> Path:
    if portable:
        cmd = "uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate hook"
    else:
        gate_script = (deliver_gate_path or (SCRIPTS_DIR / "deliver_gate.py")).resolve()
        cmd = f'"{Path(sys.executable).as_posix()}" "{gate_script.as_posix()}" hook'
    settings_path = project_root / ".claude" / "settings.json"
    data: dict[str, Any] = {}
    if settings_path.is_file():
        loaded = json.loads(settings_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        data["hooks"] = hooks
    entry = {"matcher": "*", "hooks": [{"type": "command", "command": cmd}]}
    for ev in (
        "PreToolUse",
        "PostToolUse",
        "Stop",
        "SubagentStop",
        "SessionStart",
        "UserPromptSubmit",
    ):
        arr = hooks.get(ev)
        if not isinstance(arr, list):
            arr = []
        deduped: list[Any] = []
        seen_gate = False
        for item in arr:
            is_gate = isinstance(item, dict) and any(
                isinstance(h, dict)
                and "deliver-gate" in str(h.get("command", "")).replace("_", "-")
                for h in item.get("hooks", [])
            )
            if is_gate:
                if not seen_gate:
                    deduped.append(item)
                    seen_gate = True
            else:
                deduped.append(item)
        if not seen_gate:
            deduped.append(entry)
        hooks[ev] = deduped
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return settings_path


def _hook_command(deliver_gate_path: Path | None = None, *, portable: bool = False) -> str:
    if portable:
        return "uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate hook"
    gate_script = (deliver_gate_path or (SCRIPTS_DIR / "deliver_gate.py")).resolve()
    return f'"{Path(sys.executable).as_posix()}" "{gate_script.as_posix()}" hook'


def write_host_hooks(
    project_root: Path,
    host: str = "claude",
    deliver_gate_path: Path | None = None,
    *,
    portable: bool = False,
) -> Path:
    if host == "claude":
        return write_claude_hooks(project_root, deliver_gate_path, portable=portable)
    cmd = _hook_command(deliver_gate_path, portable=portable)
    if host == "codex":
        cfg_path = project_root / ".codex" / "hooks.json"
        data: dict[str, Any] = {}
        if cfg_path.is_file():
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        hooks = data.setdefault("hooks", {})
        if not isinstance(hooks, dict):
            hooks = {}
            data["hooks"] = hooks
        entry = {"matcher": "*", "hooks": [{"type": "command", "command": cmd}]}
        for ev in (
            "PreToolUse",
            "PostToolUse",
            "Stop",
            "SubagentStop",
            "SessionStart",
            "UserPromptSubmit",
        ):
            arr = hooks.get(ev)
            if not isinstance(arr, list):
                arr = []
            if not any(
                isinstance(item, dict)
                and any(
                    isinstance(h, dict) and "deliver-gate" in (
                        str(h.get("command", "")).replace("_", "-")
                    )
                    for h in item.get("hooks", [])
                )
                for item in arr
            ):
                arr.append(entry)
            hooks[ev] = arr
    elif host == "cursor":
        cfg_path = project_root / ".cursor" / "hooks.json"
        data = {"version": 1}
        if cfg_path.is_file():
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        data.setdefault("version", 1)
        hooks = data.setdefault("hooks", {})
        if not isinstance(hooks, dict):
            hooks = {}
            data["hooks"] = hooks
        event_entries = {
            "preToolUse": {"command": cmd, "matcher": "*"},
            "postToolUse": {"command": cmd, "matcher": "*"},
            "stop": {"command": cmd},
            "subagentStop": {"command": cmd},
            "sessionStart": {"command": cmd},
            "beforeSubmitPrompt": {"command": cmd},
        }
        for ev, item in event_entries.items():
            arr = hooks.get(ev)
            if not isinstance(arr, list):
                arr = []
            if not any(
                isinstance(h, dict) and "deliver-gate" in (
                        str(h.get("command", "")).replace("_", "-")
                    )
                for h in arr
            ):
                arr.append(item)
            hooks[ev] = arr
    else:
        raise ValueError(f"Unsupported hook host: {host}")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return cfg_path


_DOCTOR_STOPWORDS = {
    "and",
    "the",
    "for",
    "with",
    "when",
    "does",
    "not",
    "own",
    "all",
    "only",
    "from",
    "that",
    "this",
    "into",
    "skill",
    "skills",
    "md",
    "or",
}


def _collect_script_cli_flags(source_root: Path) -> dict[str, set[str]]:
    flag_map: dict[str, set[str]] = {}
    std_gate_users: list[tuple[str, str]] = []
    for folder in ("scripts", "evals"):
        d = source_root / folder
        if not d.is_dir():
            continue
        for py in sorted(d.glob("*.py")):
            rel = f"{folder}/{py.name}"
            flags: set[str] = {"--help", "--version"}
            try:
                src = py.read_text(encoding="utf-8-sig")
                if "build_standard_gate_parser" in src and py.name != "gate_common.py":
                    std_gate_users.append((rel, py.name))
                tree = ast.parse(src)
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "add_argument"
                    ):
                        for arg in node.args:
                            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                                if arg.value.startswith("--"):
                                    flags.add(arg.value)
            except (OSError, SyntaxError, UnicodeDecodeError):
                pass
            flag_map[rel] = flags
            flag_map[py.name] = flags
    common_flags = flag_map.get("scripts/gate_common.py", set())
    for rel, name in std_gate_users:
        flag_map[rel].update(common_flags)
        flag_map[name].update(common_flags)
    return flag_map


def _scan_skill_cli_flags(
    txt: str, rel_file: str, flag_map: dict[str, set[str]], errors: list[str]
) -> None:
    if not flag_map:
        return
    inv_re = re.compile(r"\b((?:scripts|evals)/[A-Za-z0-9_]+\.py)\b([^\n;|&`]*)")
    for line_no, line in enumerate(txt.splitlines(), start=1):
        for m in inv_re.finditer(line):
            script_ref = m.group(1)
            rest = m.group(2).split("#", 1)[0]
            if script_ref not in flag_map:
                errors.append(f"{rel_file}:{line_no}: missing script reference {script_ref}")
                continue
            valid = flag_map[script_ref]
            for fl in re.findall(r"(?<![A-Za-z0-9_-])(--[a-z0-9][a-z0-9-]*)", rest):
                if fl not in valid:
                    errors.append(
                        f"{rel_file}:{line_no}: stale/unknown CLI flag {fl} for {script_ref}"
                    )


def _norm_rule_bullet(line: str) -> str:
    s = line.strip()
    if not (s.startswith("- ") or s.startswith("* ")):
        return ""
    s = s[2:].strip()
    s = re.sub(r"[`*_]", "", s)
    s = re.sub(r"\s+", " ", s).lower()
    return s


def run_doctor(source_root: Path) -> dict[str, Any]:
    skills_dir = source_root / "skills"
    if not skills_dir.is_dir():
        raise FileNotFoundError(f"skills directory not found: {skills_dir}")

    errors: list[str] = []
    warnings: list[str] = []
    desc_tokens: dict[str, set[str]] = {}
    rule_owners: dict[str, list[tuple[str, str]]] = {}
    footprint: list[dict[str, Any]] = []
    flag_map = _collect_script_cli_flags(source_root)
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    refs_checked = 0

    for sm in skill_files:
        skill_name = sm.parent.name
        rel = sm.relative_to(source_root).as_posix()
        txt = sm.read_text(encoding="utf-8")
        lines = txt.splitlines()
        skill_chars = len(txt)
        if len(lines) > 80:
            errors.append(f"{rel}: {len(lines)} lines > 80")
        if skill_chars > 4500:
            errors.append(f"{rel}: {skill_chars} chars > 4500")
        m_name = re.search(r"^name:\s*(.+)$", txt, re.MULTILINE)
        if not m_name or m_name.group(1).strip() != skill_name:
            errors.append(f"{rel}: name frontmatter mismatch")
        m_desc = re.search(r"^description:\s*(.+)$", txt, re.MULTILINE)
        if m_desc:
            desc_text = m_desc.group(1).strip()
            if len(desc_text) > 400:
                errors.append(f"{rel}: description {len(desc_text)} chars > 400")
            elif len(desc_text) > 320:
                warnings.append(f"{rel}: description {len(desc_text)} chars > 320")
            toks = {
                t
                for t in re.findall(r"[a-z0-9_+-]+", desc_text.lower())
                if len(t) > 1 and t not in _DOCTOR_STOPWORDS
            }
            desc_tokens[skill_name] = toks
        _scan_skill_cli_flags(txt, rel, flag_map, errors)
        if skill_name != "router":
            for ln in lines:
                norm_b = _norm_rule_bullet(ln)
                if len(norm_b) >= 48:
                    rule_owners.setdefault(norm_b, []).append((skill_name, rel))

        refs_chars = 0
        refs_dir = sm.parent / "references"
        if refs_dir.is_dir():
            for ref in sorted(refs_dir.glob("*.md")):
                refs_checked += 1
                r_rel = ref.relative_to(source_root).as_posix()
                r_txt = ref.read_text(encoding="utf-8")
                refs_chars += len(r_txt)
                r_lines = r_txt.splitlines()
                if len(r_lines) > 150:
                    errors.append(f"{r_rel}: {len(r_lines)} lines > 150")
                if len(r_txt) > 9000:
                    errors.append(f"{r_rel}: {len(r_txt)} chars > 9000")
                if "Load when" not in "\n".join(r_lines[:6]):
                    errors.append(f"{r_rel}: missing Load when header")
                if ref.name not in txt:
                    warnings.append(f"{r_rel}: orphan reference not linked from {rel}")
                _scan_skill_cli_flags(r_txt, r_rel, flag_map, errors)
                if skill_name != "router":
                    for r_ln in r_lines:
                        norm_b = _norm_rule_bullet(r_ln)
                        if len(norm_b) >= 48:
                            rule_owners.setdefault(norm_b, []).append((skill_name, r_rel))

        if skill_chars > 3800:
            warnings.append(
                f"{rel}: high context footprint {skill_chars} chars (~{skill_chars // 4} tok)"
            )
        footprint.append(
            {
                "skill": skill_name,
                "skill_chars": skill_chars,
                "skill_est_tokens": max(1, skill_chars // 4),
                "refs_chars": refs_chars,
                "total_est_tokens": max(1, (skill_chars + refs_chars) // 4),
            }
        )

    for norm_b, owners in sorted(rule_owners.items()):
        distinct_skills = sorted({sk for sk, _ in owners})
        if len(distinct_skills) >= 2:
            warnings.append(
                f"duplicate rule across {', '.join(distinct_skills)}: {norm_b[:64]}"
            )

    names = sorted(desc_tokens)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            ta, tb = desc_tokens[a], desc_tokens[b]
            union = len(ta | tb)
            jacc = (len(ta & tb) / union) if union else 0.0
            if jacc >= 0.5:
                warnings.append(f"skills/{a} <-> skills/{b}: description overlap {jacc:.2f}")

    footprint.sort(key=lambda r: (-r["skill_chars"], -r["refs_chars"], r["skill"]))

    for h_rel in (".codex/hooks.json", ".cursor/hooks.json"):
        h_fp = source_root / h_rel
        if h_fp.is_file():
            try:
                parsed_h = json.loads(h_fp.read_text(encoding="utf-8-sig"))
                if not isinstance(parsed_h, dict):
                    errors.append(f"{h_rel} must be a JSON object")
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"{h_rel} invalid JSON (hooks silently disabled): {exc}")
    claude_dir = source_root / ".claude"
    if claude_dir.is_dir():
        settings_fp = claude_dir / "settings.json"
        if settings_fp.is_file():
            try:
                parsed_cfg = json.loads(settings_fp.read_text(encoding="utf-8-sig"))
                if not isinstance(parsed_cfg, dict):
                    errors.append(".claude/settings.json must be a JSON object")
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(
                    f".claude/settings.json invalid JSON (hooks silently disabled): {exc}"
                )
        gi_path = source_root / ".gitignore"
        gi_lines = (
            [
                ln.strip()
                for ln in gi_path.read_text(encoding="utf-8-sig").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            if gi_path.is_file()
            else []
        )
        ignore_pats = {
            ".claude/settings.local.json",
            ".claude/settings*.local.json",
            ".claude/*.local.json",
            ".claude/",
            ".claude",
        }
        has_local_ignore = any(pat in ignore_pats for pat in gi_lines)
        if not has_local_ignore:
            if (claude_dir / "settings.local.json").is_file():
                errors.append(
                    ".claude/settings.local.json exists and is not ignored in .gitignore"
                )
            else:
                warnings.append(
                    ".gitignore: missing .claude/settings.local.json entry while .claude/ exists"
                )
        grill_ignore_pats = {".claude/.grill-lock.json", ".claude/", ".claude"}
        if not any(pat in grill_ignore_pats for pat in gi_lines):
            if (claude_dir / ".grill-lock.json").is_file():
                errors.append(".claude/.grill-lock.json exists and is not ignored in .gitignore")
            else:
                warnings.append(
                    ".gitignore: missing .claude/.grill-lock.json entry while .claude/ exists"
                )

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "passed": len(errors) == 0,
        "skills_checked": len(skill_files),
        "refs_checked": refs_checked,
        "errors": errors,
        "warnings": warnings,
        "token_ranking": footprint,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="install_skills",
        description="Sync dev-skills into Claude Code, Codex, or Cursor with sec_gate pre-audit.",
    )
    p.add_argument("--host", choices=sorted(HOST_REL_DIRS) + ["all"], default="claude")
    p.add_argument("--dest", type=Path, default=None)
    p.add_argument("--source", type=Path, default=SCRIPTS_DIR.parent)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--skip-audit", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--doctor", action="store_true")
    p.add_argument("--write-claude-hooks", type=Path, default=None)
    p.add_argument("--portable", action="store_true")
    p.add_argument("--write-hooks", type=Path, default=None)
    p.add_argument("--hooks-host", choices=["claude", "codex", "cursor", "all"], default="all")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.doctor:
        doc = run_doctor(args.source)
        print(
            f"[{doc['status']}] doctor ({doc['skills_checked']} skills, "
            f"{doc['refs_checked']} refs, {len(doc['errors'])} errors, "
            f"{len(doc['warnings'])} warnings)"
        )
        for item in (*doc["errors"], *doc["warnings"]):
            print(f"  - {item}")
        top = doc.get("token_ranking", [])[:5]
        if top:
            summary = ", ".join(
                f"{r['skill']}={r['skill_chars']}c(~{r['skill_est_tokens']}t)" for r in top
            )
            print(f"  top context footprint: {summary}")
        return 0 if doc["passed"] else 1
    if args.write_claude_hooks is not None:
        out = write_claude_hooks(args.write_claude_hooks, portable=args.portable)
        print(f"[PASS] wrote Claude hooks -> {out}")
        return 0
    if args.write_hooks is not None:
        targets = ["claude", "codex", "cursor"] if args.hooks_host == "all" else [args.hooks_host]
        for hh in targets:
            out = write_host_hooks(args.write_hooks, host=hh, portable=args.portable)
            print(f"[PASS] wrote {hh} hooks -> {out}")
        return 0
    hosts = sorted(HOST_REL_DIRS) if args.host == 'all' else [args.host]
    if args.host == 'all' and args.dest is not None:
        print('[FAIL] --dest cannot be combined with --host all')
        return 2
    for h in hosts:
        dest = args.dest if args.dest is not None else resolve_host_dest(h)
        if args.check:
            chk = verify_sync(args.source, dest)
            if not chk['passed']:
                print(f"[FAIL] {h} DRIFTED ({len(chk['drifted'])}): {', '.join(chk['drifted'])}")
                return 1
            print(f"[PASS] {h} synced ({chk['checked']} skill(s)) -> {chk['dest']}")
            continue
        rep = sync_skills(args.source, dest, dry_run=args.dry_run, skip_audit=args.skip_audit)
        if not rep['passed']:
            print(f"[FAIL] {h} {rep['status']} ({rep.get('findings', 0)} finding(s))")
            return 1
        print(f"[{rep['status']}] {h} synced {rep['count']} skill(s) -> {rep['dest']}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
