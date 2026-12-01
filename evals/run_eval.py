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
import ui_runtime_probe  # noqa: E402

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


def prepare_workspaces(out_dir: Path, seed: int = 42, *, blind: bool = False) -> dict[str, Any]:
    tasks = load_tasks()
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    answer_key: dict[str, dict[str, str]] = {}

    for task in tasks:
        tid = task["id"]
        tdir = out_dir / tid
        if rng.random() < 0.5:
            mapping = {"A": "bare", "B": "with_skill"}
        else:
            mapping = {"A": "with_skill", "B": "bare"}
        answer_key[tid] = mapping
        arm_names = ("A", "B") if blind else ("bare", "with_skill")
        for arm in arm_names:
            arm_dir = tdir / arm
            arm_dir.mkdir(parents=True, exist_ok=True)
            _write_fixtures(arm_dir, task.get("fixture_files", {}))
        skill_entry = ROOT / "skills" / task["domain"] / "SKILL.md"
        router_entry = ROOT / "skills" / "router" / "SKILL.md"
        bare_prompt = task["prompt"] + "\n"
        skill_ctx = (
            f"Read and follow:\n- {router_entry.as_posix()}\n"
            f"- {skill_entry.as_posix()}\n\nTask:\n{task['prompt']}\n"
        )
        if blind:
            for slot, role in mapping.items():
                txt = bare_prompt if role == "bare" else skill_ctx
                (tdir / f"{slot}_prompt.txt").write_text(txt, encoding="utf-8")
        else:
            (tdir / "bare_prompt.txt").write_text(bare_prompt, encoding="utf-8")
            (tdir / "with_skill_prompt.txt").write_text(skill_ctx, encoding="utf-8")
    (out_dir / "answer_key.json").write_text(
        json.dumps(answer_key, indent=2) + "\n", encoding="utf-8"
    )
    return {"prepared": len(tasks), "out_dir": str(out_dir), "blind": blind}


def _norm_text(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def grade_arm(
    task: dict[str, Any],
    arm_dir: Path,
    *,
    strict_unknown: bool = False,
    require_runtime: bool = False,
) -> dict[str, Any]:
    target = arm_dir / task["target_file"]
    if not target.is_file():
        return {
            "passed": False,
            "status": "FAIL",
            "reasons": [f"missing target: {task['target_file']}"],
        }
    text = target.read_text(encoding="utf-8-sig")
    fixtures = task.get("fixture_files", {})
    if task["target_file"] in fixtures and _norm_text(text) == _norm_text(
        fixtures[task["target_file"]]
    ):
        return {
            "passed": False,
            "status": "INCOMPLETE",
            "reasons": ["no-op: target matches initial fixture unchanged"],
        }
    checks = task.get("deterministic_checks", {})
    reasons: list[str] = []
    warnings: list[str] = []
    for marker in checks.get("required_markers", []):
        if marker.lower() not in text.lower():
            reasons.append(f"missing marker: {marker}")
    for pattern in checks.get("forbidden_regex", []):
        if re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
            reasons.append(f"matched forbidden pattern: {pattern}")
    gates = checks.get("gates", [])
    probe_passed = False
    if "ui_runtime_probe" in gates:
        probe_rep = ui_runtime_probe.probe_target(str(target))
        probe_status = probe_rep.get("status")
        if probe_status == "SKIPPED_MISSING_RUNTIME":
            if require_runtime:
                reasons.append("ui_runtime_probe=SKIPPED_MISSING_RUNTIME")
            else:
                warnings.append("ui_runtime_probe=SKIPPED_MISSING_RUNTIME")
        elif not probe_rep.get("passed"):
            reasons.append(f"ui_runtime_probe={probe_status}")
        else:
            probe_passed = True
    for gate_name in gates:
        if gate_name == "ui_gate":
            rep = ui_gate.check_path_report(target, lang="en")
            blocking = list(rep.findings)
            if probe_passed:
                downgraded = [f for f in blocking if f.rule_id == "UI_UNSAFE_NOWRAP"]
                if downgraded:
                    warnings.append(
                        f"downgraded {len(downgraded)} UI_UNSAFE_NOWRAP via runtime probe PASS"
                    )
                    blocking = [f for f in blocking if f.rule_id != "UI_UNSAFE_NOWRAP"]
            if blocking or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"ui_gate={rep.status} ({len(blocking)} findings, {len(rep.unknowns)} unknowns)"
                )
        elif gate_name == "be_gate":
            rep = be_gate.check_path_report(target, lang="en")
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"be_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)"
                )
        elif gate_name == "doc_gate" or gate_name.startswith("doc_gate:"):
            profile = gate_name.split(":", 1)[1] if ":" in gate_name else "general"
            findings = doc_gate.check_repo(arm_dir, lang="en", profile=profile)
            if findings:
                reasons.append(f"doc_gate({profile})=FAIL ({len(findings)} findings)")
    out: dict[str, Any] = {
        "passed": len(reasons) == 0,
        "status": "PASS" if not reasons else "FAIL",
        "reasons": reasons,
    }
    if warnings:
        out["warnings"] = warnings
    return out


def grade_submission(
    sub_dir: Path,
    *,
    strict_unknown: bool = False,
    require_runtime: bool = False,
) -> dict[str, Any]:
    tasks = load_tasks()
    results: list[dict[str, Any]] = []
    bare_pass = 0
    skill_pass = 0
    key_path = sub_dir / "answer_key.json"
    answer_key: dict[str, dict[str, str]] = (
        json.loads(key_path.read_text(encoding="utf-8")) if key_path.is_file() else {}
    )
    used_answer_key = False
    for task in tasks:
        tid = task["id"]
        tdir = sub_dir / tid
        if (tdir / "A").is_dir() and (tdir / "B").is_dir() and tid in answer_key:
            rev = {role: slot for slot, role in answer_key[tid].items()}
            bare_dir = tdir / rev["bare"]
            skill_dir = tdir / rev["with_skill"]
            used_answer_key = True
        else:
            bare_dir = tdir / "bare"
            skill_dir = tdir / "with_skill"
        b_res = grade_arm(
            task, bare_dir, strict_unknown=strict_unknown, require_runtime=require_runtime
        )
        s_res = grade_arm(
            task, skill_dir, strict_unknown=strict_unknown, require_runtime=require_runtime
        )
        if b_res["passed"]:
            bare_pass += 1
        if s_res["passed"]:
            skill_pass += 1
        results.append({"id": tid, "domain": task["domain"], "bare": b_res, "with_skill": s_res})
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
        "metadata": {
            "strict_unknown": strict_unknown,
            "require_runtime": require_runtime,
            "used_answer_key": used_answer_key,
        },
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
    prep.add_argument("--blind", action="store_true", help="Use A/B dir names via answer_key.json.")
    grd = sub.add_parser("grade", help="Grade bare vs with_skill submission directory.")
    grd.add_argument("--submission", type=Path, required=True, help="Submission directory.")
    grd.add_argument("--format", choices=["text", "json"], default="text")
    grd.add_argument("--strict-unknown", action="store_true", help="Fail on UNKNOWN gate status.")
    grd.add_argument(
        "--require-runtime",
        action="store_true",
        help="Fail when ui_runtime_probe returns SKIPPED_MISSING_RUNTIME.",
    )
    grd.add_argument("--out", type=Path, default=None, help="Persist JSON report to file.")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "validate":
        return validate_suite()
    if args.command == "prepare":
        res = prepare_workspaces(args.out, seed=args.seed, blind=args.blind)
        print(f"[PASS] prepared {res['prepared']} task workspaces in {res['out_dir']}")
        return 0
    if args.command == "grade":
        report = grade_submission(
            args.submission,
            strict_unknown=args.strict_unknown,
            require_runtime=args.require_runtime,
        )
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        if args.format == "json":
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"Bare: {report['bare_passed']}/{report['total']} ({report['bare_rate_pct']}%) "
                f"| With-Skill: {report['with_skill_passed']}/{report['total']} "
                f"({report['with_skill_rate_pct']}%) | Delta: {report['delta_pp']:+.1f}pp"
            )
            for row in report["results"]:
                b_tag = row["bare"].get("status", "PASS" if row["bare"]["passed"] else "FAIL")
                s_tag = row["with_skill"].get(
                    "status", "PASS" if row["with_skill"]["passed"] else "FAIL"
                )
                print(f"  - {row['id']} ({row['domain']}): bare={b_tag} with_skill={s_tag}")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
