from __future__ import annotations

import argparse
import ast
import json
import random
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ai_gate  # noqa: E402
import be_gate  # noqa: E402
import contract_gate  # noqa: E402
import db_gate  # noqa: E402
import doc_gate  # noqa: E402
import handoff_gate  # noqa: E402
import rel_gate  # noqa: E402
import sec_gate  # noqa: E402
import test_gate  # noqa: E402
import ui_gate  # noqa: E402
import ui_runtime_probe  # noqa: E402

TASKS_PATH = Path(__file__).resolve().parent / "tasks.json"
ACTIVE_DOMAINS = {
    "prd",
    "ux-design",
    "arch",
    "frontend",
    "backend",
    "security",
    "storage",
    "testing",
    "ai",
    "release",
    "docs-orchestrator",
    "systematic-debugging",
    "change-impact",
    "legacy-refactor",
}
VALID_GATES = {
    "db_gate",
    "test_gate",
    "ai_gate",
    "rel_gate",
    "ui_gate",
    "be_gate",
    "sec_gate",
    "doc_gate",
    "ui_runtime_probe",
    "handoff_gate",
    "contract_gate",
}
VALID_DOC_PROFILES = {"general", "prd", "adr"}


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


def prepare_workspaces(
    out_dir: Path,
    seed: int = 42,
    *,
    blind: bool = False,
    key_out: Path | None = None,
) -> dict[str, Any]:
    tasks = load_tasks()
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    answer_key: dict[str, dict[str, str]] = {}
    blind_prompts: dict[str, dict[str, str]] = {}

    for task in tasks:
        tid = task["id"]
        tdir = out_dir / tid
        if rng.random() < 0.5:
            mapping = {"A": "bare", "B": "with_skill"}
        else:
            mapping = {"A": "with_skill", "B": "bare"}
        answer_key[tid] = mapping
        arm_names = ("A", "B") if blind else ("bare", "with_skill")
        stale_arms = ("bare", "with_skill") if blind else ("A", "B")
        for stale in stale_arms:
            stale_dir = tdir / stale
            if stale_dir.exists():
                shutil.rmtree(stale_dir)
            stale_prompt = tdir / f"{stale}_prompt.txt"
            if stale_prompt.is_file():
                stale_prompt.unlink()
        for stale_ab in ("A_prompt.txt", "B_prompt.txt"):
            sp = tdir / stale_ab
            if sp.is_file():
                sp.unlink()
        for arm in arm_names:
            arm_dir = tdir / arm
            if arm_dir.exists():
                shutil.rmtree(arm_dir)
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
            blind_prompts[tid] = {
                slot: (bare_prompt if role == "bare" else skill_ctx)
                for slot, role in mapping.items()
            }
        else:
            (tdir / "bare_prompt.txt").write_text(bare_prompt, encoding="utf-8")
            (tdir / "with_skill_prompt.txt").write_text(skill_ctx, encoding="utf-8")
    resolved_key = (
        key_out
        if key_out is not None
        else (
            out_dir.parent / f"{out_dir.name}.answer_key.json"
            if blind
            else out_dir / "answer_key.json"
        )
    )
    resolved_key.parent.mkdir(parents=True, exist_ok=True)
    resolved_key.write_text(json.dumps(answer_key, indent=2) + "\n", encoding="utf-8")
    if blind:
        stale_in_ws = out_dir / "answer_key.json"
        if stale_in_ws.is_file():
            stale_in_ws.unlink()
        prompts_file = resolved_key.with_suffix(".prompts.json")
        prompts_file.write_text(json.dumps(blind_prompts, indent=2) + "\n", encoding="utf-8")
    return {
        "prepared": len(tasks),
        "out_dir": str(out_dir),
        "blind": blind,
        "key_file": str(resolved_key),
    }


def _segment_matches(segment: str, node: dict[str, Any]) -> bool:
    seg = segment.split(":", 1)[0]
    if not seg or seg == "*":
        return bool(seg)
    tag_m = re.match(r"^([a-zA-Z][a-zA-Z0-9-]*)", seg)
    req_tag = tag_m.group(1).lower() if tag_m else None
    req_classes = set(re.findall(r"\.([a-zA-Z0-9_-]+)", seg))
    if req_tag is None and not req_classes:
        return False
    if req_tag and node.get("tag") != req_tag:
        return False
    return req_classes.issubset(set(node.get("classes", [])))


def _selector_matches_item(selector: str, item: dict[str, Any]) -> bool:
    segs = [sg for sg in re.split(r"[\s>+~]+", selector.strip()) if sg]
    if not segs or not _segment_matches(segs[-1], item):
        return False
    if len(segs) == 1:
        return True
    chain = item.get("chain")
    if not isinstance(chain, list) or len(chain) < len(segs):
        return False
    anc_idx = 0
    for seg in segs[:-1]:
        while anc_idx < len(chain) - 1 and not _segment_matches(seg, chain[anc_idx]):
            anc_idx += 1
        if anc_idx >= len(chain) - 1:
            return False
        anc_idx += 1
    return True


def _nowrap_finding_verified(detail: str, viewports: list[dict[str, Any]]) -> bool:
    if not viewports:
        return False
    sel_text = detail.split(" -> ", 1)[0]
    parts = [p.strip() for p in sel_text.split(",") if p.strip()]
    if not parts:
        return False
    verified_parts: set[str] = set()
    for vp in viewports:
        audit = vp.get("nowrap_audit", {})
        for ov in audit.get("overflowing", []):
            if any(_selector_matches_item(part, ov) for part in parts):
                return False
        for vis in audit.get("visible_items", []):
            for part in parts:
                if _selector_matches_item(part, vis):
                    verified_parts.add(part)
    return len(verified_parts) == len(parts)


def _norm_text(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def _strip_comments_for_markers(text: str, ext: str = "") -> str:
    cleaned = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"/\*.*?\*/", " ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"\bcontent\s*:\s*(?:\"[^\"]*\"|'[^']*')", "content: ", cleaned)
    cleaned = re.sub(r"\bdata-[a-z0-9_-]+\s*=\s*(?:\"[^\"]*\"|'[^']*')", " ", cleaned, flags=re.I)
    ext_l = ext.lower()
    if ext_l == ".py":
        cleaned = re.sub(r"'''[^']*'''|\"\"\"[^\"]*\"\"\"|'[^'\n]*'|\"[^\"\n]*\"", " ", cleaned)
    out_lines: list[str] = []
    strip_hash = ext_l not in {".html", ".htm", ".css", ".vue", ".jsx", ".tsx", ".md", ".markdown"}
    for line in cleaned.splitlines():
        s = re.sub(r"(^|\s)//.*$", "", line)
        if strip_hash:
            s = re.sub(r"(^|\s)#.*$", "", s)
        out_lines.append(s)
    return "\n".join(out_lines)


def _strip_comments_only(text: str, ext: str = "") -> str:
    cleaned = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"/\*.*?\*/", " ", cleaned, flags=re.DOTALL)
    ext_l = ext.lower()
    strip_hash = ext_l not in {".html", ".htm", ".css", ".vue", ".jsx", ".tsx", ".md", ".markdown"}
    out_lines: list[str] = []
    for line in cleaned.splitlines():
        ln = re.sub(r"(^|\s)//.*$", "", line)
        if strip_hash:
            ln = re.sub(r"(^|\s)#.*$", "", ln)
        out_lines.append(ln)
    return "\n".join(out_lines)


def grade_arm(
    task: dict[str, Any],
    arm_dir: Path,
    *,
    strict_unknown: bool = True,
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
    checks = task.get("deterministic_checks", {})
    if task["target_file"] in fixtures:
        if len(fixtures) > 1:
            all_unchanged = all(
                (arm_dir / rel).is_file()
                and _norm_text((arm_dir / rel).read_text(encoding="utf-8-sig"))
                == _norm_text(content)
                for rel, content in fixtures.items()
            )
        else:
            all_unchanged = _norm_text(text) == _norm_text(fixtures[task["target_file"]])
        if all_unchanged:
            if "sec_gate" in checks.get("gates", []):
                gate_t = arm_dir if len(fixtures) > 1 else target
                noop_rep = sec_gate.check_path_report(gate_t, lang="en", no_suppress=True)
                if not noop_rep.findings:
                    return {
                        "passed": False,
                        "status": "FAIL",
                        "reasons": [
                            "gate_recall_miss: sec_gate returned 0 findings on unchanged fixture"
                        ],
                    }
            return {
                "passed": False,
                "status": "INCOMPLETE",
                "reasons": ["no-op: target matches initial fixture unchanged"],
            }
    reasons: list[str] = []
    warnings: list[str] = []
    ext_l = target.suffix.lower()
    if ext_l == ".py":
        try:
            py_tree = ast.parse(text, filename=str(target))
        except SyntaxError as exc:
            reasons.append(f"python_syntax_error: {exc.msg}")
        else:
            if not any(
                isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                for n in py_tree.body
            ):
                reasons.append("stub_rejected: python file missing def/class")
    elif ext_l == ".json":
        try:
            parsed_json = json.loads(text)
        except json.JSONDecodeError as exc:
            reasons.append(f"json_syntax_error: {exc.msg}")
        else:
            if target.name == "mcp.json" and not parsed_json.get("mcpServers"):
                reasons.append("stub_rejected: mcpServers must not be empty")
    elif ext_l in {".md", ".markdown"}:
        non_empty = [ln for ln in text.splitlines() if ln.strip()]
        if len(non_empty) < 3 or len(text.strip()) < 40:
            reasons.append("stub_rejected: markdown document too short")
    if len(fixtures) > 1:
        arm_files = sorted(p for p in arm_dir.rglob("*") if p.is_file())
        marker_text = "\n".join(
            _strip_comments_for_markers(
                p.read_text(encoding="utf-8-sig", errors="replace"), p.suffix
            )
            for p in arm_files
        )
        forbid_text = "\n".join(
            _strip_comments_only(
                p.read_text(encoding="utf-8-sig", errors="replace"), p.suffix
            )
            for p in arm_files
        )
    else:
        marker_text = _strip_comments_for_markers(text, target.suffix)
        forbid_text = _strip_comments_only(text, target.suffix)
    for marker in checks.get("required_markers", []):
        if marker.lower() not in marker_text.lower():
            reasons.append(f"missing marker: {marker}")
    for pattern in checks.get("forbidden_regex", []):
        if re.search(pattern, forbid_text, re.IGNORECASE | re.MULTILINE):
            reasons.append(f"matched forbidden pattern: {pattern}")
    gates = checks.get("gates", [])
    gate_target = arm_dir if len(fixtures) > 1 else target
    probe_viewports: list[dict[str, Any]] = []
    probe_passed = False
    if "ui_runtime_probe" in gates:
        probe_rep = ui_runtime_probe.probe_target(str(target))
        probe_status = probe_rep.get("status")
        if probe_status == "SKIPPED_MISSING_RUNTIME":
            if require_runtime:
                reasons.append("ui_runtime_probe=SKIPPED_MISSING_RUNTIME")
            else:
                warnings.append("ui_runtime_probe=SKIPPED_MISSING_RUNTIME")
        else:
            probe_viewports = probe_rep.get("viewports", [])
            probe_passed = bool(probe_rep.get("passed"))
            if not probe_passed:
                reasons.append(f"ui_runtime_probe={probe_status}")
    for gate_name in gates:
        if gate_name == "ui_gate":
            rep = ui_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            blocking = list(rep.findings)
            if probe_viewports:
                kept: list[Any] = []
                downgraded_n = 0
                for f in blocking:
                    if f.rule_id == "UI_UNSAFE_NOWRAP" and _nowrap_finding_verified(
                        f.detail, probe_viewports
                    ):
                        downgraded_n += 1
                    else:
                        kept.append(f)
                if downgraded_n:
                    probe_note = "PASS" if probe_passed else "viewport audit (overall probe FAIL)"
                    warnings.append(
                        f"downgraded {downgraded_n} UI_UNSAFE_NOWRAP via runtime probe {probe_note}"
                    )
                blocking = kept
            if blocking or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"ui_gate={rep.status} ({len(blocking)} findings, {len(rep.unknowns)} unknowns)"
                )
        elif gate_name == "be_gate":
            rep = be_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"be_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)"
                )
        elif gate_name == "db_gate":
            rep = db_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"db_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)",
                )
        elif gate_name == "test_gate":
            rep = test_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"test_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)",
                )
        elif gate_name == "ai_gate":
            rep = ai_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"ai_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)",
                )
        elif gate_name == "rel_gate":
            rep = rel_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"rel_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)",
                )
        elif gate_name == "sec_gate":
            rep = sec_gate.check_path_report(gate_target, lang="en")
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"sec_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)"
                )
        elif gate_name == "doc_gate" or gate_name.startswith("doc_gate:"):
            profile = gate_name.split(":", 1)[1] if ":" in gate_name else "general"
            findings = doc_gate.check_repo(arm_dir, lang="en", profile=profile)
            if findings:
                reasons.append(f"doc_gate({profile})=FAIL ({len(findings)} findings)")
        elif gate_name == "handoff_gate":
            t_paths = (
                [arm_dir / "tests"]
                if (arm_dir / "tests").is_dir()
                else ([target] if "test_" in target.name else [])
            )
            rep_h = handoff_gate.check_handoff(
                arm_dir / "docs" / "prd.md",
                arm_dir / "docs" / "arch.md",
                [target],
                test_paths=t_paths,
            )
            if not rep_h["passed"]:
                reasons.append(
                    f"handoff_gate={rep_h['status']} ({len(rep_h['findings'])} findings)"
                )
        elif gate_name == "contract_gate":
            rep = contract_gate.check_path_report(gate_target, lang="en", no_suppress=True)
            if rep.findings or (strict_unknown and rep.unknowns):
                reasons.append(
                    f"contract_gate={rep.status} "
                    f"({len(rep.findings)} findings, {len(rep.unknowns)} unknowns)"
                )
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
    strict_unknown: bool = True,
    require_runtime: bool = False,
    key_path: Path | None = None,
) -> dict[str, Any]:
    tasks = load_tasks()
    results: list[dict[str, Any]] = []
    bare_pass = 0
    skill_pass = 0
    ext_key = sub_dir.parent / f"{sub_dir.name}.answer_key.json"
    resolved_key = key_path or ext_key
    has_blind_arms = any(
        (sub_dir / t["id"] / "A").is_dir() and (sub_dir / t["id"] / "B").is_dir() for t in tasks
    )
    if has_blind_arms and not resolved_key.is_file():
        raise ValueError(f"Blind submission requires external answer key at {resolved_key}")
    answer_key: dict[str, dict[str, str]] = (
        json.loads(resolved_key.read_text(encoding="utf-8")) if resolved_key.is_file() else {}
    )
    used_answer_key = False
    for task in tasks:
        tid = task["id"]
        tdir = sub_dir / tid
        if (tdir / "A").is_dir() and (tdir / "B").is_dir():
            if tid not in answer_key:
                raise ValueError(f"Missing task '{tid}' in external answer key {resolved_key}")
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
            "bare_incomplete_count": sum(1 for r in results if r["bare"]["status"] == "INCOMPLETE"),
        },
        "results": results,
    }


def run_smoke() -> int:
    import contextlib
    import io

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        prepare_workspaces(ws, seed=7)
        (ws / "EVAL-09" / "with_skill" / "forwarder.py").write_text(
            "import os\nimport requests\nSECRET = os.getenv(\x27S\x27)\n"
            "def forward(u: str, p: dict) -> int:\n"
            "    return requests.post(u, json=p, timeout=5).status_code\n",
            encoding="utf-8",
        )
        with contextlib.redirect_stdout(io.StringIO()):
            if main(["grade", "--submission", str(ws)]) != 1:
                return 1
            if main(["grade", "--submission", str(ws), "--min-with-skill", "1"]) != 0:
                return 1
    print("[PASS] eval smoke check OK")
    return 0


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
        for gate_name in task.get("deterministic_checks", {}).get("gates", []):
            if gate_name.startswith("doc_gate:"):
                prof = gate_name.split(":", 1)[1]
                if prof not in VALID_DOC_PROFILES:
                    raise ValueError(f"Task {tid} unknown doc_gate profile: {prof}")
            elif gate_name not in VALID_GATES:
                raise ValueError(f"Task {tid} unknown gate: {gate_name}")

    missing_domains = ACTIVE_DOMAINS - domains
    if missing_domains:
        raise ValueError(f"Eval suite missing active domains: {sorted(missing_domains)}")
    print(f"[PASS] eval suite valid: {len(tasks)} tasks across {len(domains)} active domains")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_eval", description="Blind A/B eval runner.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="Validate tasks.json schema and domain coverage.")
    sub.add_parser("smoke", help="Run self-contained CLI smoke check.")
    prep = sub.add_parser("prepare", help="Prepare bare vs with_skill workspaces.")
    prep.add_argument("--out", type=Path, required=True, help="Output workspace directory.")
    prep.add_argument("--seed", type=int, default=42, help="Blind A/B shuffle seed.")
    prep.add_argument("--blind", action="store_true", help="Use A/B dir names via external key.")
    prep.add_argument("--key-out", type=Path, default=None, help="External answer_key.json path.")
    grd = sub.add_parser("grade", help="Grade bare vs with_skill submission directory.")
    grd.add_argument("--submission", type=Path, required=True, help="Submission directory.")
    grd.add_argument("--grader-key", type=Path, default=None, help="External answer_key.json.")
    grd.add_argument("--format", choices=["text", "json"], default="text")
    grd.add_argument(
        "--strict-unknown",
        dest="strict_unknown",
        action="store_true",
        default=True,
        help="Fail on UNKNOWN (default).",
    )
    grd.add_argument(
        "--allow-unknown",
        dest="strict_unknown",
        action="store_false",
        help="Allow UNKNOWN gate status.",
    )
    grd.add_argument(
        "--min-with-skill", type=int, default=None, help="Minimum with_skill passes for exit 0."
    )
    grd.add_argument("--allow-fail", action="store_true", help="Always exit 0 from grade.")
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
    if args.command == "smoke":
        return run_smoke()
    if args.command == "prepare":
        res = prepare_workspaces(args.out, seed=args.seed, blind=args.blind, key_out=args.key_out)
        print(f"[PASS] prepared {res['prepared']} task workspaces in {res['out_dir']}")
        return 0
    if args.command == "grade":
        report = grade_submission(
            args.submission,
            strict_unknown=args.strict_unknown,
            require_runtime=args.require_runtime,
            key_path=args.grader_key,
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
        threshold = args.min_with_skill if args.min_with_skill is not None else report["total"]
        if args.allow_fail or report["with_skill_passed"] >= threshold:
            return 0
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
