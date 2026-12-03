from __future__ import annotations

import argparse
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
) -> Path:
    gate_script = (deliver_gate_path or (SCRIPTS_DIR / "deliver_gate.py")).resolve()
    cmd = f"python {gate_script.as_posix()} hook"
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
    for ev in ("PreToolUse", "PostToolUse", "Stop", "SessionStart"):
        arr = hooks.get(ev)
        if not isinstance(arr, list):
            arr = []
        if not any(
            isinstance(item, dict)
            and any(
                isinstance(h, dict) and "deliver_gate.py hook" in str(h.get("command", ""))
                for h in item.get("hooks", [])
            )
            for item in arr
        ):
            arr.append(entry)
        hooks[ev] = arr
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return settings_path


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


def run_doctor(source_root: Path) -> dict[str, Any]:
    skills_dir = source_root / "skills"
    if not skills_dir.is_dir():
        raise FileNotFoundError(f"skills directory not found: {skills_dir}")

    errors: list[str] = []
    warnings: list[str] = []
    desc_tokens: dict[str, set[str]] = {}
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    refs_checked = 0

    for sm in skill_files:
        rel = sm.relative_to(source_root).as_posix()
        txt = sm.read_text(encoding="utf-8")
        lines = txt.splitlines()
        if len(lines) > 80:
            errors.append(f"{rel}: {len(lines)} lines > 80")
        if len(txt) > 4500:
            errors.append(f"{rel}: {len(txt)} chars > 4500")
        m_name = re.search(r"^name:\s*(.+)$", txt, re.MULTILINE)
        if not m_name or m_name.group(1).strip() != sm.parent.name:
            errors.append(f"{rel}: name frontmatter mismatch")
        m_desc = re.search(r"^description:\s*(.+)$", txt, re.MULTILINE)
        if m_desc:
            toks = {
                t
                for t in re.findall(r"[a-z0-9_+-]+", m_desc.group(1).lower())
                if len(t) > 1 and t not in _DOCTOR_STOPWORDS
            }
            desc_tokens[sm.parent.name] = toks

        refs_dir = sm.parent / "references"
        if refs_dir.is_dir():
            for ref in sorted(refs_dir.glob("*.md")):
                refs_checked += 1
                r_rel = ref.relative_to(source_root).as_posix()
                r_txt = ref.read_text(encoding="utf-8")
                r_lines = r_txt.splitlines()
                if len(r_lines) > 150:
                    errors.append(f"{r_rel}: {len(r_lines)} lines > 150")
                if len(r_txt) > 9000:
                    errors.append(f"{r_rel}: {len(r_txt)} chars > 9000")
                if "Load when" not in "\n".join(r_lines[:6]):
                    errors.append(f"{r_rel}: missing Load when header")
                if ref.name not in txt:
                    warnings.append(f"{r_rel}: orphan reference not linked from {rel}")

    names = sorted(desc_tokens)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            ta, tb = desc_tokens[a], desc_tokens[b]
            union = len(ta | tb)
            jacc = (len(ta & tb) / union) if union else 0.0
            if jacc >= 0.5:
                warnings.append(f"skills/{a} <-> skills/{b}: description overlap {jacc:.2f}")

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "passed": len(errors) == 0,
        "skills_checked": len(skill_files),
        "refs_checked": refs_checked,
        "errors": errors,
        "warnings": warnings,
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
        return 0 if doc["passed"] else 1
    if args.write_claude_hooks is not None:
        out = write_claude_hooks(args.write_claude_hooks)
        print(f"[PASS] wrote Claude hooks -> {out}")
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
