from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import gate_common

CAP_RE = re.compile(r"\bCAP-\d{2,3}\b")
BND_RE = re.compile(r"\bBND-\d{2,3}\b")
PRD_RE = re.compile(r"\bPRD-\d{2,3}\b")
INV_RE = re.compile(r"\bINV-\d{2,3}\b")
SIGNOFF_ID_RE = re.compile(r"\b(?:SIGNOFF|SIGN)-\d{2,3}\b")
_INV_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "must",
        "only",
        "when",
        "then",
        "not",
        "are",
        "was",
        "were",
        "has",
        "have",
        "had",
        "into",
        "onto",
        "per",
        "via",
        "any",
        "all",
        "one",
        "two",
        "rule",
        "scope",
        "state",
        "money",
        "authz",
        "trigger",
        "expected",
        "outcome",
        "boundary",
        "negative",
        "condition",
        "approved",
        "product",
        "finance",
        "eng",
        "security",
        "owner",
        "inv",
    }
)
_NEGATIVE_BOUNDARY_HINT_RE = re.compile(
    r"(?:negative|zero|empty|exceed|reject|deny|denied|block|blocked|fail|failed|raise|error|"
    r"invalid|forbidden|unauthorized|duplicate|cross-tenant|<=|>=|<|>|!=|==\s*0|40[0-9]|50[0-9]|"
    r"归零|拒绝|越权|负数|阻断|失败|异常|禁用|禁止|不得|重复)",
    re.I,
)
_NEGATIVE_ASSERT_RE = re.compile(
    r"pytest\.raises|assertRaises|\.toThrow|\.rejects|assertFalse|assertNotEqual|assert_raises|"
    r"status_code\s*==\s*(?:4\d\d|5\d\d)|==\s*False|\bis\s+False\b|\bnot\s+\w|!=|<=|>=|<\s*0|"
    r"==\s*0|\b(?:error|invalid|reject|rejected|deny|denied|block|blocked|fail|failed|raise|"
    r"exit|forbidden|unauthorized|ValueError|PermissionError|HTTPException)\b",
    re.I,
)
_SIGNOFF_HEADER_RE = re.compile(r"sign[-_\s]?off|approval|签核|验收", re.I)
_SIGNOFF_OPEN_TOKENS = {
    "open",
    "blocked",
    "blocking",
    "pending",
    "unapproved",
    "rejected",
    "waiting",
    "tbd",
    "待签核",
    "未签核",
    "待确认",
    "阻塞",
    "未批准",
    "未通过",
}
_SIGNOFF_APPROVED_RE = re.compile(
    r"(?:resolved|closed|approved|signed|done|n/a|已签核|已批准|已通过|已解决)",
    re.I,
)
OUTBOUND_CALL_RE = re.compile(
    r"\b(?:requests|httpx|aiohttp|urllib\.request)\.\w+\s*\(|\bfetch\s*\(|\baxios\.\w+\s*\(|\bsubprocess\.\w+\s*\("
)
OQ_LINE_RE = re.compile(r"\b(OQ-\d{2,3})\b")
OPEN_STATUS_TOKENS = {
    "open",
    "blocked",
    "blocking",
    "pending",
    "unapproved",
    "unresolved",
    "unconfirmed",
    "tbd",
    "deferred",
    "待确认",
    "阻塞",
    "未确认",
    "未决",
}
WORD_TOKEN_RE = re.compile(r"[a-z0-9_/-]+|[\u4e00-\u9fff]+")
NEGATION_RE = re.compile(
    r"\bnot\s+(?:yet\s+)?(?:approved|done|resolved|closed)\b|未完成|未批准|未通过|待确认|待审批|阻塞|未决|未确认"
)
PENDING_PHRASE_RE = re.compile(
    r"\b(?:awaiting\s+approval|in\s+review|pending\s+review|under\s+review)\b"
)
RESOLVED_HEAD_RE = re.compile(
    r"^(?:resolved|closed|approved|done|n/a|已解决|已关闭)(?:\b|\s|\(|:|—|-|$)"
)
EMPTY_STATUS_RE = re.compile(
    r"(?:\bstatus\s*[:=]\s*(?:[\x22\x27]\s*[\x22\x27]|$)|oq-\d{2,3}\s*(?:[:=]\s*(?:[\x22\x27]\s*[\x22\x27]|$)|$))"
)


@dataclass(frozen=True)
class HandoffFinding:
    rule_id: str
    severity: str
    file: str
    detail: str


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _extract_ids(text: str, pattern: re.Pattern[str]) -> list[str]:
    return sorted(set(pattern.findall(text)))


def _find_open_blockers(text: str, rel_file: str) -> list[HandoffFinding]:
    blockers: list[HandoffFinding] = []
    status_col: int | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.count("|") >= 3:
            raw_cells = [c.strip() for c in stripped.strip("|").split("|")]
            cells = [c.lower() for c in raw_cells]
            if not OQ_LINE_RE.search(line):
                for idx, cell in enumerate(cells):
                    if re.search(r"\bstatus\b|状态", cell):
                        status_col = idx
                        break
                if status_col is not None:
                    continue
            m = OQ_LINE_RE.search(line)
            if not m:
                continue
            oq_id = m.group(1)
            if status_col is not None:
                if status_col >= len(cells):
                    is_resolved = False
                else:
                    raw_st = cells[status_col]
                    st = raw_st.lstrip("✅✓☑️ ")
                    if not st and raw_st:
                        is_resolved = True
                    else:
                        st_words = set(WORD_TOKEN_RE.findall(st))
                        is_resolved = (
                            bool(st)
                            and bool(RESOLVED_HEAD_RE.match(st))
                            and not NEGATION_RE.search(st)
                            and not PENDING_PHRASE_RE.search(st)
                            and not (st_words & OPEN_STATUS_TOKENS)
                        )
                if not is_resolved:
                    blockers.append(
                        HandoffFinding(
                            "HANDOFF_OPEN_BLOCKER",
                            "error",
                            rel_file,
                            f"Unresolved blocking question: {oq_id}",
                        )
                    )
                continue
            target_raw = [rc for rc in raw_cells if not OQ_LINE_RE.search(rc)]
            target_cells = [rc.lower().lstrip("✅✓☑️ ") for rc in target_raw]
            joined = " ".join(target_cells)
            cell_words = {w for c in target_cells for w in WORD_TOKEN_RE.findall(c)}
            neg_hit = bool(NEGATION_RE.search(joined) or PENDING_PHRASE_RE.search(joined))
            has_check_only = any(rc and not rc.lower().lstrip("✅✓☑️ ") for rc in target_raw)
            all_empty = (not has_check_only) and all(not c.strip() for c in target_cells)
            has_explicit_resolved = has_check_only or any(
                bool(c)
                and bool(RESOLVED_HEAD_RE.match(c))
                and not NEGATION_RE.search(c)
                and not PENDING_PHRASE_RE.search(c)
                and not (set(WORD_TOKEN_RE.findall(c)) & OPEN_STATUS_TOKENS)
                for c in target_cells
            )
            if (
                neg_hit
                or all_empty
                or (cell_words & OPEN_STATUS_TOKENS)
                or not has_explicit_resolved
            ):
                blockers.append(
                    HandoffFinding(
                        "HANDOFF_OPEN_BLOCKER",
                        "error",
                        rel_file,
                        f"Unresolved blocking question: {oq_id}",
                    )
                )
            continue
        status_col = None
        m = OQ_LINE_RE.search(line)
        if not m:
            continue
        oq_id = m.group(1)
        lowered = line.lower()
        words = set(WORD_TOKEN_RE.findall(lowered))
        neg_hit = bool(NEGATION_RE.search(lowered) or PENDING_PHRASE_RE.search(lowered))
        empty_status = bool(EMPTY_STATUS_RE.search(lowered))
        if neg_hit or empty_status or (words & OPEN_STATUS_TOKENS):
            blockers.append(
                HandoffFinding(
                    "HANDOFF_OPEN_BLOCKER",
                    "error",
                    rel_file,
                    f"Unresolved blocking question: {oq_id}",
                )
            )
    return blockers


def _extract_inv_specs(prd_text: str) -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    for line in prd_text.splitlines():
        stripped = line.strip()
        m = INV_RE.search(stripped)
        if not m:
            continue
        inv_id = m.group(0)
        if stripped.startswith("|") and stripped.count("|") >= 3:
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            content_cells = [c for c in cells if not INV_RE.search(c)]
            if len(content_cells) >= 4:
                content_cells = content_cells[:-1]
            row_text = " ".join(content_cells)
        else:
            row_text = stripped
        raw_tokens = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}|\d+", row_text)
        tokens = {
            tok.lower()
            for tok in raw_tokens
            if tok.lower() not in _INV_STOPWORDS and not tok.lower().startswith("inv")
        }
        needs_boundary = bool(_NEGATIVE_BOUNDARY_HINT_RE.search(row_text))
        prev = specs.get(inv_id)
        if prev is None:
            specs[inv_id] = {"tokens": tokens, "needs_boundary": needs_boundary}
        else:
            prev["tokens"].update(tokens)
            prev["needs_boundary"] = prev["needs_boundary"] or needs_boundary
    return specs


def _find_signoff_blockers(text: str, rel_file: str) -> list[HandoffFinding]:
    blockers: list[HandoffFinding] = []
    signoff_col: int | None = None
    id_col: int | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("|") and stripped.count("|") >= 3:
            raw_cells = [c.strip() for c in stripped.strip("|").split("|")]
            cells_low = [c.lower() for c in raw_cells]
            if not SIGNOFF_ID_RE.search(line) and not INV_RE.search(line):
                found_col: int | None = None
                for idx, cell in enumerate(cells_low):
                    if _SIGNOFF_HEADER_RE.search(cell):
                        found_col = idx
                        break
                if found_col is not None:
                    signoff_col = found_col
                    id_col = 0
                elif all(set(c) <= set("-: ") for c in cells_low if c):
                    continue
                else:
                    signoff_col = None
                    id_col = None
                continue
            if signoff_col is None:
                continue
            item_id = (
                raw_cells[id_col].strip("` ")
                if id_col is not None and id_col < len(raw_cells) and raw_cells[id_col].strip()
                else "SIGN-OFF"
            )
            if signoff_col >= len(cells_low):
                is_ok = False
            else:
                raw_st = cells_low[signoff_col]
                st = raw_st.lstrip("✅✓☑️ ")
                if not st and raw_st:
                    is_ok = True
                else:
                    st_words = set(WORD_TOKEN_RE.findall(st))
                    is_ok = (
                        bool(st)
                        and bool(_SIGNOFF_APPROVED_RE.search(st))
                        and not NEGATION_RE.search(st)
                        and not PENDING_PHRASE_RE.search(st)
                        and not (st_words & _SIGNOFF_OPEN_TOKENS)
                    )
            if not is_ok:
                blockers.append(
                    HandoffFinding(
                        "HANDOFF_SIGNOFF_BLOCKED",
                        "error",
                        rel_file,
                        f"Unapproved cross-role sign-off blocker: {item_id}",
                    )
                )
            continue
        signoff_col = None
        id_col = None
        m = SIGNOFF_ID_RE.search(line)
        if not m:
            continue
        sid = m.group(0)
        lowered = line.lower()
        words = set(WORD_TOKEN_RE.findall(lowered))
        if (
            NEGATION_RE.search(lowered)
            or PENDING_PHRASE_RE.search(lowered)
            or (words & _SIGNOFF_OPEN_TOKENS)
        ):
            blockers.append(
                HandoffFinding(
                    "HANDOFF_SIGNOFF_BLOCKED",
                    "error",
                    rel_file,
                    f"Unapproved cross-role sign-off blocker: {sid}",
                )
            )
    return blockers


def _collect_inv_test_evidence(
    test_paths: list[Path] | tuple[Path, ...],
    inv_specs: dict[str, dict[str, Any]],
) -> tuple[set[str], set[str], set[str]]:
    if not inv_specs:
        return set(), set(), set()
    exts = {".py", ".ts", ".tsx", ".js", ".jsx", ".md"}
    assert_re = re.compile(
        r"\b(?:assert|assertEqual|assertNotEqual|assertTrue|assertFalse|assertIn|"
        r"assertRaises|expect|pytest\.raises)\b"
    )
    vacuous_re = re.compile(
        r"^\s*(?:assert\s+(?:True|1\s*==\s*1)|expect\s*\(\s*true\s*\)\.toBe\s*\(\s*true\s*\))\s*$"
    )
    fn_head_re = re.compile(r"^\s*(?:async\s+)?def\s+test_|^\s*(?:it|test)\s*\(")
    covered: set[str] = set()
    no_assert: set[str] = set()
    missing_boundary: set[str] = set()

    for tp in test_paths:
        files = (
            [tp]
            if tp.is_file()
            else (
                [p for p in tp.rglob("*") if p.is_file() and p.suffix.lower() in exts]
                if tp.is_dir()
                else []
            )
        )
        for fp in files:
            try:
                txt = fp.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                continue
            lines = txt.splitlines()
            file_invs = list(dict.fromkeys(INV_RE.findall(txt)))
            if not file_invs:
                continue
            for inv_id in file_invs:
                if inv_id not in inv_specs:
                    continue
                if len(file_invs) == 1:
                    ctx_lines = lines
                else:
                    ctx_lines = []
                    for idx, ln in enumerate(lines):
                        if inv_id in ln:
                            end = idx + 1
                            while end < len(lines) and end - idx < 60:
                                if end > idx + 2 and fn_head_re.match(lines[end]):
                                    break
                                if (
                                    end > idx + 1
                                    and INV_RE.search(lines[end])
                                    and inv_id not in lines[end]
                                ):
                                    break
                                end += 1
                            ctx_lines.extend(lines[max(0, idx - 2) : end])
                real_assert_lines = [
                    ln for ln in ctx_lines if assert_re.search(ln) and not vacuous_re.match(ln)
                ]
                if not real_assert_lines:
                    no_assert.add(inv_id)
                    continue
                ctx_blob = "\n".join(ctx_lines)
                ctx_tokens = {
                    t.lower() for t in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}|\d+", ctx_blob)
                }
                spec = inv_specs[inv_id]
                token_ok = (not spec["tokens"]) or bool(spec["tokens"] & ctx_tokens)
                boundary_ok = (not spec["needs_boundary"]) or bool(
                    _NEGATIVE_ASSERT_RE.search(ctx_blob)
                )
                if token_ok and boundary_ok:
                    covered.add(inv_id)
                else:
                    missing_boundary.add(inv_id)
    return covered, no_assert - covered, missing_boundary - covered


def _collect_test_ids(test_paths: list[Path] | tuple[Path, ...]) -> tuple[set[str], set[str]]:
    asserted: set[str] = set()
    unasserted: set[str] = set()
    exts = {".py", ".ts", ".tsx", ".js", ".jsx", ".md"}
    assert_re = re.compile(
        r"\b(?:assert|assertEqual|assertTrue|assertFalse|assertIn|assertRaises|"
        r"expect|pytest\.raises)\b"
    )
    for tp in test_paths:
        files = [tp] if tp.is_file() else (
            [p for p in tp.rglob("*") if p.is_file() and p.suffix.lower() in exts]
            if tp.is_dir()
            else []
        )
        for fp in files:
            try:
                txt = fp.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                continue
            ids = set(_extract_ids(txt, CAP_RE)) | set(_extract_ids(txt, PRD_RE))
            if not ids:
                continue
            if assert_re.search(txt):
                asserted.update(ids)
            else:
                unasserted.update(ids)
    return asserted, unasserted - asserted


def check_handoff(
    prd_path: Path,
    arch_path: Path,
    impl_paths: list[Path] | tuple[Path, ...] = (),
    manifest_path: Path | None = None,
    test_paths: list[Path] | tuple[Path, ...] = (),
    baseline_path: Path | None = None,
    baseline_root: str | None = None,
) -> dict[str, Any]:
    findings: list[HandoffFinding] = []
    warnings: list[HandoffFinding] = []
    for label, p in (("prd", prd_path), ("arch", arch_path)):
        if not p.is_file():
            return {
                "status": "ERROR",
                "passed": False,
                "findings": [
                    asdict(
                        HandoffFinding(
                            "HANDOFF_MISSING_ARTIFACT",
                            "error",
                            p.as_posix(),
                            f"Missing required {label} artifact",
                        )
                    )
                ],
                "caps": [],
                "bnds": [],
            }

    try:
        prd_text = prd_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return {
            "status": "ERROR",
            "passed": False,
            "findings": [
                asdict(
                    HandoffFinding(
                        "HANDOFF_READ_ERROR",
                        "error",
                        prd_path.as_posix(),
                        f"Failed to read prd artifact: {exc}",
                    )
                )
            ],
            "caps": [],
            "bnds": [],
        }
    try:
        arch_text = arch_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return {
            "status": "ERROR",
            "passed": False,
            "findings": [
                asdict(
                    HandoffFinding(
                        "HANDOFF_READ_ERROR",
                        "error",
                        arch_path.as_posix(),
                        f"Failed to read arch artifact: {exc}",
                    )
                )
            ],
            "caps": [],
            "bnds": [],
        }
    caps = _extract_ids(prd_text, CAP_RE)
    arch_caps = set(_extract_ids(arch_text, CAP_RE))
    bnds = _extract_ids(arch_text, BND_RE)

    if not caps:
        findings.append(
            HandoffFinding(
                "HANDOFF_NO_CAPS_DECLARED",
                "error",
                prd_path.as_posix(),
                "No CAP-xx capabilities declared in PRD; handoff contract is empty",
            )
        )
    for cap in caps:
        if cap not in arch_caps:
            findings.append(
                HandoffFinding(
                    "HANDOFF_UNMAPPED_CAP",
                    "error",
                    arch_path.as_posix(),
                    f"{cap} declared in PRD is missing from architecture doc",
                )
            )

    prds = _extract_ids(prd_text, PRD_RE)
    arch_prds = set(_extract_ids(arch_text, PRD_RE))
    for prd_id in prds:
        if prd_id not in arch_prds:
            findings.append(
                HandoffFinding(
                    "HANDOFF_UNMAPPED_PRD",
                    "error",
                    arch_path.as_posix(),
                    f"{prd_id} declared in PRD is missing from architecture doc",
                )
            )
    findings.extend(_find_open_blockers(prd_text, prd_path.as_posix()))
    findings.extend(_find_open_blockers(arch_text, arch_path.as_posix()))
    findings.extend(_find_signoff_blockers(prd_text, prd_path.as_posix()))
    findings.extend(_find_signoff_blockers(arch_text, arch_path.as_posix()))

    if impl_paths:
        impl_texts: list[str] = []
        for ip in impl_paths:
            if ip.is_file():
                try:
                    impl_texts.append(ip.read_text(encoding="utf-8-sig"))
                except (OSError, UnicodeDecodeError) as exc:
                    return {
                        "status": "ERROR",
                        "passed": False,
                        "findings": [
                            asdict(
                                HandoffFinding(
                                    "HANDOFF_READ_ERROR",
                                    "error",
                                    ip.as_posix(),
                                    f"Failed to read impl artifact: {exc}",
                                )
                            )
                        ],
                        "caps": caps,
                        "bnds": bnds,
                    }
        combined_impl = "\n".join(impl_texts)
        if bnds:
            impl_bnds = set(_extract_ids(combined_impl, BND_RE))
            for bnd in bnds:
                if bnd not in impl_bnds:
                    findings.append(
                        HandoffFinding(
                            "HANDOFF_UNMAPPED_BND",
                            "error",
                            impl_paths[0].as_posix(),
                            f"{bnd} declared in arch is not referenced in implementation artifacts",
                        )
                    )
        elif OUTBOUND_CALL_RE.search(combined_impl):
            findings.append(
                HandoffFinding(
                    "HANDOFF_NO_BNDS_DECLARED",
                    "error",
                    arch_path.as_posix(),
                    "Implementation has outbound/boundary calls but architecture "
                    "declares no BND-xx boundaries",
                )
            )

    if manifest_path is not None:
        if not manifest_path.is_file():
            findings.append(
                HandoffFinding(
                    "HANDOFF_MANIFEST_MISSING",
                    "error",
                    manifest_path.as_posix(),
                    f"Manifest file not found: {manifest_path.as_posix()}",
                )
            )
        else:
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                manifest = None
            if (
                not isinstance(manifest, dict)
                or not manifest.get("prd_sha256")
                or not manifest.get("arch_sha256")
            ):
                findings.append(
                    HandoffFinding(
                        "HANDOFF_MANIFEST_INVALID",
                        "error",
                        manifest_path.as_posix(),
                        "Manifest missing required prd_sha256/arch_sha256 hashes",
                    )
                )
            else:
                if any(k not in manifest for k in ("version", "caps", "bnds")):
                    warnings.append(
                        HandoffFinding(
                            "HANDOFF_LEGACY_MANIFEST",
                            "warning",
                            manifest_path.as_posix(),
                            "Legacy handoff manifest missing newer metadata (version/caps/bnds); "
                            "core hashes still checked",
                        )
                    )
                if manifest["prd_sha256"] != _sha256(prd_path):
                    findings.append(
                        HandoffFinding(
                            "HANDOFF_UPSTREAM_STALE",
                            "error",
                            arch_path.as_posix(),
                            "PRD changed after last stamp; "
                            "architecture and downstream stages are stale",
                        )
                    )
                if impl_paths and manifest["arch_sha256"] != _sha256(arch_path):
                    findings.append(
                        HandoffFinding(
                            "HANDOFF_UPSTREAM_STALE",
                            "error",
                            impl_paths[0].as_posix(),
                            "Architecture changed after last stamp; "
                            "implementation artifacts are stale",
                        )
                    )

    inv_specs = _extract_inv_specs(prd_text)
    if test_paths and inv_specs:
        inv_cov, inv_no_assert, inv_no_boundary = _collect_inv_test_evidence(test_paths, inv_specs)
        for inv_id in sorted(inv_specs):
            if inv_id in inv_no_assert:
                findings.append(
                    HandoffFinding(
                        "HANDOFF_INV_NO_ASSERTION",
                        "error",
                        prd_path.as_posix(),
                        f"{inv_id} appears in test file with zero non-vacuous assertions",
                    )
                )
            elif inv_id in inv_no_boundary:
                findings.append(
                    HandoffFinding(
                        "HANDOFF_INV_MISSING_BOUNDARY",
                        "error",
                        prd_path.as_posix(),
                        f"{inv_id} test is missing key condition or negative boundary assertion",
                    )
                )
            elif inv_id not in inv_cov:
                findings.append(
                    HandoffFinding(
                        "HANDOFF_UNTESTED_INV",
                        "error",
                        prd_path.as_posix(),
                        f"{inv_id} declared in PRD has no matching test reference",
                    )
                )

    if test_paths and caps:
        tested_ids, no_assert_ids = _collect_test_ids(test_paths)
        for cap in caps:
            if cap in no_assert_ids:
                warnings.append(
                    HandoffFinding(
                        "HANDOFF_CAP_NO_ASSERTION",
                        "warning",
                        prd_path.as_posix(),
                        f"{cap} appears in test file with zero assertions",
                    )
                )
            elif cap not in tested_ids:
                warnings.append(
                    HandoffFinding(
                        "HANDOFF_UNTESTED_CAP",
                        "warning",
                        prd_path.as_posix(),
                        f"{cap} declared in PRD has no matching test reference",
                    )
                )

    if baseline_path is not None:
        findings, _ = gate_common.filter_baseline(
            findings,
            gate_common.load_baseline(baseline_path, expected_root=baseline_root),
        )

    passed = len(findings) == 0
    status = "PASS" if passed else ("UNKNOWN" if not caps and len(findings) == 1 else "FAIL")
    out: dict[str, Any] = {
        "status": status,
        "passed": passed,
        "findings": [asdict(f) for f in findings],
        "caps": caps,
        "bnds": bnds,
    }
    if warnings:
        out["warnings"] = [asdict(w) for w in warnings]
    return out


def stamp_handoff(prd_path: Path, arch_path: Path, manifest_path: Path) -> dict[str, Any]:
    if not prd_path.is_file() or not arch_path.is_file():
        raise FileNotFoundError("Both --prd and --arch files must exist to stamp handoff")
    prd_text = prd_path.read_text(encoding="utf-8-sig")
    arch_text = arch_path.read_text(encoding="utf-8-sig")
    payload = {
        "version": 1,
        "prd": prd_path.as_posix(),
        "arch": arch_path.as_posix(),
        "prd_sha256": _sha256(prd_path),
        "arch_sha256": _sha256(arch_path),
        "caps": _extract_ids(prd_text, CAP_RE),
        "bnds": _extract_ids(arch_text, BND_RE),
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def run_self_test() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        prd = base / "prd.md"
        arch = base / "arch.md"
        manifest = base / "handoff.json"
        prd.write_text("# PRD\n- CAP-01 Login\n- CAP-02 Export\n", encoding="utf-8")
        arch.write_text("# Arch\n- CAP-01 -> AuthSvc\n- CAP-02 -> ExportSvc\n", encoding="utf-8")
        stamp_handoff(prd, arch, manifest)
        r_ok = check_handoff(prd, arch, manifest_path=manifest)

        prd.write_text("# PRD\n- CAP-01 Login\n- CAP-02 Export\n- CAP-03 Audit\n", encoding="utf-8")
        r_stale = check_handoff(prd, arch, manifest_path=manifest)
        codes = {f["rule_id"] for f in r_stale["findings"]}

        prd_inv = base / "prd_inv.md"
        t_inv = base / "test_inv.py"
        prd_inv.write_text(
            "# PRD\n- CAP-01 Refund\n"
            "| INV-ID | Scope | Trigger | Expected | Boundary | Sign-off |\n"
            "|---|---|---|---|---|---|\n"
            "| INV-01 | Money | refund > paid | Reject refund | "
            "Negative/over-refund raises ValueError | Finance (approved) |\n",
            encoding="utf-8",
        )
        t_inv.write_text("# INV-01\ndef test_ok():\n    assert True\n", encoding="utf-8")
        r_inv_bad = check_handoff(prd_inv, arch, test_paths=[t_inv])
        ok = (
            r_ok["status"] == "PASS"
            and r_stale["status"] == "FAIL"
            and "HANDOFF_UNMAPPED_CAP" in codes
            and "HANDOFF_UPSTREAM_STALE" in codes
            and any(f["rule_id"] == "HANDOFF_INV_NO_ASSERTION" for f in r_inv_bad["findings"])
        )
        print("[PASS] handoff_gate self-test OK" if ok else "[FAIL] handoff_gate self-test failed")
        return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="handoff_gate",
        description="Cross-stage PRD -> Arch -> Impl artifact contract & staleness gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="Verify CAP/BND coverage, blockers, and upstream staleness.")
    chk.add_argument("--prd", type=Path, required=True)
    chk.add_argument("--arch", type=Path, required=True)
    chk.add_argument("--impl", type=Path, action="append", default=[])
    chk.add_argument("--test", type=Path, action="append", default=[], dest="tests")
    chk.add_argument("--manifest", type=Path, default=None)
    chk.add_argument("--baseline", type=Path, default=None, help="Baseline JSON to suppress.")
    chk.add_argument(
        "--write-baseline",
        type=Path,
        default=None,
        help="Write current findings to baseline JSON and exit 0.",
    )
    chk.add_argument("--format", choices=["text", "json"], default="text")

    stp = sub.add_parser("stamp", help="Record upstream PRD/Arch hashes into handoff manifest.")
    stp.add_argument("--prd", type=Path, required=True)
    stp.add_argument("--arch", type=Path, required=True)
    stp.add_argument("--manifest", type=Path, required=True)
    sub.add_parser("self-test", help="Run embedded positive/negative handoff contract tests.")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    if args.command == "stamp":
        try:
            payload = stamp_handoff(args.prd, args.arch, args.manifest)
        except FileNotFoundError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        print(f"[PASS] stamped handoff manifest ({len(payload['caps'])} CAPs) -> {args.manifest}")
        return 0
    if args.command == "check":
        rep = check_handoff(
            args.prd,
            args.arch,
            args.impl,
            args.manifest,
            args.tests,
            baseline_path=None if args.write_baseline is not None else args.baseline,
            baseline_root=args.prd.resolve().parent.name,
        )
        if args.write_baseline is not None:
            if rep["status"] == "ERROR":
                print("[ERROR] Cannot write baseline when ERROR findings exist", file=sys.stderr)
                return 2
            written = gate_common.write_baseline(
                args.write_baseline,
                [HandoffFinding(**f) for f in rep["findings"]],
                root_id=args.prd.resolve().parent.name,
            )
            print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
            return 0
        if args.format == "json":
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            if rep["status"] == "PASS":
                print(
                    f"[PASS] handoff contract clean ({len(rep['caps'])} CAPs, "
                    f"{len(rep['bnds'])} BNDs)"
                )
            else:
                for f in rep["findings"]:
                    print(f"[{rep['status']}] {f['rule_id']} {f['file']} - {f['detail']}")
        if rep["status"] == "ERROR":
            return 2
        return 0 if rep["passed"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
