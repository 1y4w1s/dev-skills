from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

GATE_IGNORE_RE = re.compile(r"gate-ignore\s*:\s*([A-Za-z0-9_*,\s-]+)", re.IGNORECASE)


def finding_fingerprint(rule_id: str, file: str, detail: str) -> str:
    norm_file = file.strip().replace("\\", "/")
    while norm_file.startswith("./"):
        norm_file = norm_file[2:]
    raw = f"{rule_id}|{norm_file}|{detail.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def load_baseline(path: Path) -> set[str]:
    if not path.is_file():
        raise FileNotFoundError(f"Baseline file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("fingerprints"), list):
        raise ValueError("Baseline JSON must be an object with a 'fingerprints' list")
    return {str(fp) for fp in data["fingerprints"] if isinstance(fp, str)}


def write_baseline(path: Path, findings: Sequence[Any]) -> int:
    seen: dict[str, dict[str, str]] = {}
    for f in findings:
        fp = finding_fingerprint(f.rule_id, f.file, f.detail)
        if fp not in seen:
            seen[fp] = {
                "fingerprint": fp,
                "rule_id": f.rule_id,
                "file": f.file,
                "detail": f.detail,
            }
    payload = {
        "version": 1,
        "count": len(seen),
        "fingerprints": sorted(seen.keys()),
        "items": [seen[k] for k in sorted(seen.keys())],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(seen)


def filter_baseline(findings: Sequence[T], baseline_fps: set[str]) -> tuple[list[T], int]:
    kept: list[T] = []
    suppressed = 0
    for f in findings:
        fp = finding_fingerprint(f.rule_id, f.file, f.detail)
        if fp in baseline_fps:
            suppressed += 1
        else:
            kept.append(f)
    return kept, suppressed


def is_line_suppressed(lines: Sequence[str], line_no: int, rule_id: str) -> bool:
    if not lines:
        return False
    check_indices: list[int] = []
    if 1 <= line_no <= len(lines):
        check_indices.append(line_no - 1)
    if 2 <= line_no <= len(lines):
        check_indices.append(line_no - 2)
    target_rule = rule_id.upper()
    for idx in check_indices:
        for match in GATE_IGNORE_RE.finditer(lines[idx]):
            tokens = [t.strip().upper() for t in re.split(r"[\s,]+", match.group(1)) if t.strip()]
            if "*" in tokens or "ALL" in tokens or target_rule in tokens:
                return True
    return False


def filter_suppressed_findings(
    findings: Sequence[T],
    root: Path,
    is_single_file: bool = False,
) -> tuple[list[T], int]:
    cache: dict[str, list[str]] = {}
    kept: list[T] = []
    suppressed = 0
    for f in findings:
        file_key = f.file
        if file_key not in cache:
            target = root if is_single_file else (root / file_key)
            if target.is_file():
                try:
                    cache[file_key] = target.read_text(encoding="utf-8-sig").splitlines()
                except (OSError, UnicodeDecodeError):
                    cache[file_key] = []
            else:
                cache[file_key] = []
        if is_line_suppressed(cache[file_key], f.line, f.rule_id):
            suppressed += 1
        else:
            kept.append(f)
    return kept, suppressed
