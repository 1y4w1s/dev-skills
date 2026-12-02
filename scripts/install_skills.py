from __future__ import annotations

import argparse
import hashlib
import json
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
    p.add_argument("--write-claude-hooks", type=Path, default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
