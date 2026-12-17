from __future__ import annotations

from typing import Any

import gate_common


def format_warning_text(item: Any) -> str:
    if isinstance(item, dict):
        rid = str(item.get("rule_id") or "WARNING")
        msg = str(item.get("message") or item.get("detail") or "")
        detail = str(item.get("detail") or "")
        if msg and detail and detail != msg:
            return f"{rid}: {msg} ({detail})"
        return f"{rid}: {msg}" if msg else rid
    return str(item)


def to_sarif(rep: dict[str, Any]) -> dict[str, Any]:
    return gate_common.findings_to_sarif(
        rep.get("findings", []),
        tool_name="dev-skills",
        status=str(rep.get("status", "UNKNOWN")),
        skipped_engines=list(rep.get("skipped_engines") or []),
        warnings=list(rep.get("warnings") or []),
    )


def to_agent_summary(rep: dict[str, Any], *, max_items: int = 5) -> str:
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


def to_markdown_summary(rep: dict[str, Any]) -> str:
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
    warnings = [format_warning_text(w) for w in (rep.get("warnings") or []) if w]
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


def to_text_summary(rep: dict[str, Any]) -> str:
    if rep.get("passed"):
        skipped_eng = rep.get("skipped_engines") or []
        if skipped_eng:
            rendered = (
                f"[PARTIAL_PASS] deliver_gate partial ({', '.join(rep['checked'])}); "
                f"l3b_runner: PARTIAL_PASS (skipped: {', '.join(skipped_eng)})\n"
            )
        else:
            rendered = f"[PASS] deliver_gate clean ({', '.join(rep['checked'])})\n"
        for w in rep.get("warnings") or []:
            rendered += f"[WARN] {format_warning_text(w)}\n"
        return rendered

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
        lines.append(f"[WARN] {format_warning_text(w)}")
    return "\n".join(lines) + "\n"
