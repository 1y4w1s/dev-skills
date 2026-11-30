from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import be_gate  # noqa: E402
import doc_gate  # noqa: E402
import ui_gate  # noqa: E402

TASKS_PATH = Path(__file__).resolve().parent / "tasks.json"
ACTIVE_DOMAINS = {"prd", "ux-design", "arch", "frontend", "backend", "docs-orchestrator"}


def load_tasks(path: Path = TASKS_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("tasks.json must contain a non-empty 'tasks' list")
    return tasks


def _write_fixtures(base: Path, fixtures: dict[str, str]) -> None:
    for rel, content in fixtures.items():
        dst = base / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(content, encoding="utf-8")


def prepare_workspaces(out_dir: Path, seed: int = 42) -> dict[str, Any]:
    tasks = load_tasks()
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    answer_key: dict[str, dict[str, str]] = {}

    for task in tasks:
        tid = task["id"]
        tdir = out_dir / tid
        for arm in ("bare", "with_skill"):
            arm_dir = tdir / arm
            arm_dir.mkdir(parents=True, exist_ok=True)
            _write_fixtures(arm_dir, task.get("fixture_files", {}))

        skill_entry = ROOT / "skills" / task["domain"] / "SKILL.md"
        router_entry = ROOT / "skills" / "router" / "SKILL.md"
        (tdir / "bare_prompt.txt").write_text(task["prompt"] + "\n", encoding="utf-8")
        skill_ctx = (
            f"Read and follow:\n- {router_entry.as_posix()}\n- {skill_entry.as_posix()}\n\n"
            f"Task:\n{task['prompt']}\n"
        )
        (tdir / "with_skill_prompt.txt").write_text(skill_ctx, encoding="utf-8")

        if rng.random() < 0.5:
            answer_key[tid] = {"A": "bare", "B": "with_skill"}
        else:
            answer_key[tid] = {"A": "with_skill", "B": "bare"}

    (out_dir / "answer_key.json").write_text(
        json.dumps(answer_key, indent=2) + "\n", encoding="utf-8"
    )
    return {"prepared": len(tasks), "out_dir": str(out_dir)}


def grade_arm(task: dict[str, Any], arm_dir: Path) -> dict[str, Any]:
    target = arm_dir / task["target_file"]
    if not target.is_file():
        return {"passed": False, "reasons": [f"missing target: {task['target_file']}"]}

    text = target.read_text(encoding="utf-8-sig")
    checks = task.get("deterministic_checks", {})
    reasons: list[str] = []

    for marker in checks.get("required_markers", []):
        if marker.lower() not in text.lower():
            reasons.append(f"missing marker: {marker}")

    for pattern in checks.get("forbidden_regex", []):
        if re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
            reasons.append(f"matched forbidden pattern: {pattern}")

    for gate_name in checks.get("gates", []):
        if gate_name == "ui_gate":
            rep = ui_gate.check_path_report(target, lang="en")
            if rep.status != "PASS":
                reasons.append(f"ui_gate={rep.status} ({len(rep.findings)} findings)")
        elif gate_name == "be_gate":
            rep = be_gate.check_path_report(target, lang="en")
            if rep.status != "PASS":
                reasons.append(f"be_gate={rep.status} ({len(rep.findings)} findings)")
        elif gate_name == "doc_gate":
            findings = doc_gate.check_repo(arm_dir, lang="en")
            if findings:
                reasons.append(f"doc_gate=FAIL ({len(findings)} findings)")

    return {"passed": len(reasons) == 0, "reasons": reasons}


def grade_submission(sub_dir: Path) -> dict[str, Any]:
    tasks = load_tasks()
    results: list[dict[str, Any]] = []
    bare_pass = 0
    skill_pass = 0

    for task in tasks:
        tid = task["id"]
        tdir = sub_dir / tid
        b_res = grade_arm(task, tdir / "bare")
        s_res = grade_arm(task, tdir / "with_skill")
        if b_res["passed"]:
            bare_pass += 1
        if s_res["passed"]:
            skill_pass += 1
        results.append(
            {
                "id": tid,
                "domain": task["domain"],
                "bare": b_res,
                "with_skill": s_res,
            }
        )

    total = len(tasks)
    bare_rate = round(100.0 * bare_pass / total, 1)
    skill_rate = round(100.0 * skill_pass / total, 1)
    return {
        "total": total,
        "bare_passed": bare_pass,
        "with_skill_passed": skill_pass,
        "bare_rate_pct": bare_rate,
        "with_skill_rate_pct": skill_rate,
        "delta_pp": round(skill_rate - bare_rate, 1),
        "results": results,
    }


def validate_suite() -> int:
    tasks = load_tasks()
    seen_ids: set[str] = set()
    domains: set[str] = set()
    for task in tasks:
        tid = task["id"]
        if tid in seen_ids:
            raise ValueError(f"Duplicate task id: {tid}")
        seen_ids.add(tid)
        dom = task["domain"]
        if dom not in ACTIVE_DOMAINS:
            raise ValueError(f"Task {tid} references non-active domain: {dom}")
        domains.add(dom)
        skill_path = ROOT / "skills" / dom / "SKILL.md"
        if not skill_path.is_file():
            raise ValueError(f"Missing skill entry for {dom}: {skill_path}")

    missing_domains = ACTIVE_DOMAINS - domains
    if missing_domains:
        raise ValueError(f"Eval suite missing active domains: {sorted(missing_domains)}")
    print(f"[PASS] eval suite valid: {len(tasks)} tasks across {len(domains)} active domains")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_eval", description="Blind A/B eval runner.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="Validate tasks.json schema and domain coverage.")
    prep = sub.add_parser("prepare", help="Prepare bare vs with_skill workspaces.")
    prep.add_argument("--out", type=Path, required=True, help="Output workspace directory.")
    prep.add_argument("--seed", type=int, default=42, help="Blind A/B shuffle seed.")
    grd = sub.add_parser("grade", help="Grade bare vs with_skill submission directory.")
    grd.add_argument("--submission", type=Path, required=True, help="Submission directory.")
    grd.add_argument("--format", choices=["text", "json"], default="text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "validate":
        return validate_suite()
    if args.command == "prepare":
        res = prepare_workspaces(args.out, seed=args.seed)
        print(f"[PASS] prepared {res['prepared']} task workspaces in {res['out_dir']}")
        return 0
    if args.command == "grade":
        report = grade_submission(args.submission)
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"Bare: {report['bare_passed']}/{report['total']} "
                f"({report['bare_rate_pct']}%) | "
                f"With-Skill: {report['with_skill_passed']}/{report['total']} "
                f"({report['with_skill_rate_pct']}%) | "
                f"Delta: {report['delta_pp']:+.1f}pp"
            )
            for row in report["results"]:
                b_tag = "PASS" if row["bare"]["passed"] else "FAIL"
                s_tag = "PASS" if row["with_skill"]["passed"] else "FAIL"
                print(f"  - {row['id']} ({row['domain']}): bare={b_tag} with_skill={s_tag}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
