from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import be_gate  # noqa: E402
import doc_gate  # noqa: E402
import handoff_gate  # noqa: E402
import ui_gate  # noqa: E402
import ui_runtime_probe  # noqa: E402

READ_ONLY_TOOLS = {"Read", "Glob", "Grep", "LS", "View", "Search", "WebFetch", "WebSearch"}


def run_deliver_gate(
    target: Path,
    *,
    lang: str = "en",
    strict_unknown: bool = True,
    require_runtime: bool = False,
    prd: Path | None = None,
    arch: Path | None = None,
    impl: list[Path] | None = None,
    manifest: Path | None = None,
    html_targets: list[Path] | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    root = target.resolve()
    failures: list[str] = []
    checked: list[str] = []

    if (root / "docs").is_dir():
        checked.append("doc_gate")
        doc_findings = doc_gate.check_repo(root, lang=lang, exclude_paths=exclude_paths)
        if doc_findings:
            failures.append(f"doc_gate: {len(doc_findings)} finding(s)")

    checked.append("ui_gate")
    ui_rep = ui_gate.check_path_report(root, lang=lang, exclude_paths=exclude_paths)
    no_ui = len(ui_rep.unknowns) == 1 and ui_rep.unknowns[0].rule_id == "UI_NO_SCANNED_FILES"
    if ui_rep.status == "ERROR":
        failures.append("ui_gate: ERROR")
    elif not no_ui and (ui_rep.findings or (strict_unknown and ui_rep.unknowns)):
        failures.append(
            f"ui_gate: {len(ui_rep.findings)} finding(s), {len(ui_rep.unknowns)} unknown(s)"
        )

    checked.append("be_gate")
    be_rep = be_gate.check_path_report(root, lang=lang, exclude_paths=exclude_paths)
    if be_rep.status == "ERROR":
        failures.append("be_gate: ERROR")
    elif be_rep.scanned_files > 0 and (be_rep.findings or (strict_unknown and be_rep.unknowns)):
        failures.append(
            f"be_gate: {len(be_rep.findings)} finding(s), {len(be_rep.unknowns)} unknown(s)"
        )

    if prd is not None and arch is not None:
        checked.append("handoff_gate")
        hf = handoff_gate.check_handoff(prd, arch, impl or [], manifest)
        if not hf.get("passed"):
            failures.append(
                f"handoff_gate: {hf.get('status')} ({len(hf.get('findings', []))} finding(s))"
            )

    if require_runtime and html_targets:
        checked.append("ui_runtime_probe")
        for html_p in html_targets:
            pr = ui_runtime_probe.probe_target(str(html_p))
            if pr.get("status") == "SKIPPED_MISSING_RUNTIME" or not pr.get("passed"):
                failures.append(f"ui_runtime_probe({html_p.name}): {pr.get('status')}")

    passed = len(failures) == 0
    return {
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "checked": checked,
        "failures": failures,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="deliver_gate",
        description="Unified pre-delivery gate and BND-01 host hook boundary.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "hook"):
        p = sub.add_parser(name)
        p.add_argument("target", type=Path, nargs="?", default=Path("."))
        p.add_argument("--lang", choices=["zh-CN", "en"], default="en")
        p.add_argument("--format", choices=["text", "json"], default="text")
        p.add_argument("--allow-unknown", action="store_true")
        p.add_argument("--require-runtime", action="store_true")
        p.add_argument("--prd", type=Path, default=None)
        p.add_argument("--arch", type=Path, default=None)
        p.add_argument("--impl", type=Path, action="append", default=[])
        p.add_argument("--manifest", type=Path, default=None)
        p.add_argument("--html", type=Path, action="append", default=[])
        p.add_argument("--exclude", action="append", default=[])
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    target = args.target
    hook_event = ""
    if args.command == "hook" and not sys.stdin.isatty():
        try:
            raw = sys.stdin.read().strip()
        except (OSError, UnicodeDecodeError):
            raw = ""
        if raw:
            try:
                payload = json.loads(raw)
                if isinstance(payload, dict):
                    if payload.get("stop_hook_active"):
                        return 0
                    hook_event = str(payload.get("hook_event_name", ""))
                    if hook_event == "PreToolUse" and payload.get("tool_name") in READ_ONLY_TOOLS:
                        return 0
                    if payload.get("cwd"):
                        target = Path(payload["cwd"])
            except json.JSONDecodeError:
                pass
    rep = run_deliver_gate(
        target,
        lang=args.lang,
        strict_unknown=not args.allow_unknown,
        require_runtime=args.require_runtime,
        prd=args.prd,
        arch=args.arch,
        impl=args.impl,
        manifest=args.manifest,
        html_targets=args.html,
        exclude_paths=args.exclude,
    )
    if args.command == "hook":
        if rep["passed"]:
            return 0
        reason = ", ".join(rep["failures"])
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
    if args.format == "json":
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif rep["passed"]:
        print(f"[PASS] deliver_gate clean ({', '.join(rep['checked'])})")
    else:
        for item in rep["failures"]:
            print(f"[FAIL] {item}")
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
