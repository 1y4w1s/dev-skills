from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import gate_common
import repo_index

ALLOWED_DOC_TYPES = {"architecture", "guide", "decision", "plan", "reference"}
ALLOWED_STATUSES = {"draft", "proposed", "accepted", "active", "deprecated", "superseded"}
CURRENT_STATE_DOC_TYPES = {"architecture", "guide", "reference"}
EXEMPT_LEAF_NAMES = {"index.md", "failures.md"}
UPDATED_STAMP_RE = re.compile(r"(?i)^\s*>\s*updated\s+20\d{2}-\d{2}-\d{2}\b")
NEGATED_PLACEHOLDER_PREFIX_RE = re.compile(
    r"(?i)(?:(?:非|不得(?:再列)?|不再|禁止|无)\s*|\b(?:no|not|never|without)\s+)"
    r"(?:(?:active|open|remaining)\s+)?$"
)
REF_DEF_RE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*<?([^\s>]+)>?")
REF_USE_RE = re.compile(r"(!?)\[([^\]]*)\]\[([^\]]*)\]")
FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
LEDGER_ROW_RE = re.compile(
    r"^\|\s*`(?P<fp>[a-f0-9]{8})`\s*\|\s*`(?P<rule>[A-Z0-9_]+)`\s*\|"
    r"\s*(?P<file>[^|]+?)\s*\|\s*(?P<count>\d+)\s*\|\s*(?P<detail>[^|]+?)\s*\|$"
)
DOC_RULE_IDS = (
    "INDEX_MISSING",
    "INDEX_TOO_LONG",
    "FRONTMATTER_MISSING",
    "INVALID_DOC_TYPE",
    "INVALID_STATUS",
    "BROKEN_SOURCE_FILE",
    "BROKEN_LINK",
    "ORPHAN_DOC",
    "PLACEHOLDER_LEFT",
    "CHRONICLE_LOG",
    "DOC_DECODE_ERROR",
    "DOC_PROFILE_MISSING",
    "DOC_BROKEN_SYMBOL_REF",
)


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str


def normalize_rel_path(raw: str) -> str:
    norm = raw.strip().strip('"').strip("'").replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    while "//" in norm:
        norm = norm.replace("//", "/")
    return norm


def load_locale(lang: str, locales_dir: Path | None = None) -> dict[str, Any]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    return json.loads(target.read_text(encoding="utf-8"))


def parse_frontmatter(text: str) -> tuple[dict[str, Any], int]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, 0
    end_idx = -1
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx == -1:
        return {}, 0

    meta: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw_line in lines[1:end_idx]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key is not None:
            meta[current_list_key].append(stripped[2:].strip().strip('"').strip("'"))
            continue
        current_list_key = None
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip()
        if not value:
            meta[key] = []
            current_list_key = key
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            meta[key] = [
                item.strip().strip('"').strip("'") for item in inner.split(",") if item.strip()
            ]
        else:
            if (value.startswith('"') and (len(value) < 2 or not value.endswith('"'))) or (
                value.startswith("'") and (len(value) < 2 or not value.endswith("'"))
            ):
                meta["_frontmatter_error"] = f"unclosed quote in frontmatter key {key}"
            meta[key] = value.strip('"').strip("'")
    return meta, end_idx + 1


def strip_inline_code(line: str) -> str:
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            tick_len = j - i
            close_pos = line.find("`" * tick_len, j)
            if close_pos != -1:
                i = close_pos + tick_len
                continue
        out.append(line[i])
        i += 1
    return "".join(out)


def strip_code_fences(lines: list[str]) -> list[tuple[int, str]]:
    visible: list[tuple[int, str]] = []
    fence_char: str | None = None
    fence_len = 0
    in_html_comment = False

    for idx, raw_line in enumerate(lines, start=1):
        if fence_char is not None:
            stripped = raw_line.lstrip()
            if stripped.startswith(fence_char * fence_len):
                rest = stripped.lstrip(fence_char).strip()
                if not rest:
                    fence_char = None
                    fence_len = 0
            continue

        if not in_html_comment:
            open_match = FENCE_OPEN_RE.match(raw_line)
            if open_match:
                marker = open_match.group(1)
                if marker[0] == "~" or "`" not in raw_line[open_match.end() :]:
                    fence_char = marker[0]
                    fence_len = len(marker)
                    continue

        cleaned_chars: list[str] = []
        i = 0
        n = len(raw_line)
        while i < n:
            if in_html_comment:
                end_pos = raw_line.find("-->", i)
                if end_pos == -1:
                    i = n
                else:
                    in_html_comment = False
                    i = end_pos + 3
            else:
                if raw_line.startswith("<!--", i):
                    in_html_comment = True
                    i += 4
                else:
                    cleaned_chars.append(raw_line[i])
                    i += 1

        cleaned_line = "".join(cleaned_chars)
        if cleaned_line or not in_html_comment:
            visible.append((idx, cleaned_line))
    return visible


def _parse_link_destination(text: str, start: int) -> tuple[str | None, int]:
    n = len(text)
    i = start
    while i < n and text[i] in " \t":
        i += 1
    if i >= n:
        return None, start

    if text[i] == "<":
        end = text.find(">", i + 1)
        if end == -1:
            return None, start
        dest = text[i + 1 : end].strip()
        close_paren = text.find(")", end + 1)
        if close_paren == -1:
            return None, start
        return dest, close_paren + 1

    dest_chars: list[str] = []
    depth = 0
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            dest_chars.append(text[i + 1])
            i += 2
            continue
        if ch == "(":
            depth += 1
            dest_chars.append(ch)
            i += 1
            continue
        if ch == ")":
            if depth == 0:
                return "".join(dest_chars).strip(), i + 1
            depth -= 1
            dest_chars.append(ch)
            i += 1
            continue
        if ch in " \t":
            close_paren = text.find(")", i)
            if close_paren == -1:
                return None, start
            return "".join(dest_chars).strip(), close_paren + 1
        dest_chars.append(ch)
        i += 1
    return None, start


def extract_relative_links(visible_lines: list[tuple[int, str]]) -> list[tuple[int, str, bool]]:
    links: list[tuple[int, str, bool]] = []
    ref_defs: dict[str, str] = {}
    for _, raw_line in visible_lines:
        rm = REF_DEF_RE.match(raw_line)
        if rm:
            ref_defs[rm.group(1).strip().lower()] = rm.group(2).strip()
    for line_no, line in visible_lines:
        cleaned = strip_inline_code(line)
        i = 0
        n = len(cleaned)
        while i < n:
            is_image = False
            if cleaned[i] == "!" and i + 1 < n and cleaned[i + 1] == "[":
                is_image = True
                bracket_start = i + 1
            elif cleaned[i] == "[":
                bracket_start = i
            else:
                i += 1
                continue

            close_bracket = cleaned.find("]", bracket_start + 1)
            if close_bracket == -1 or close_bracket + 1 >= n or cleaned[close_bracket + 1] != "(":
                i = bracket_start + 1
                continue

            dest, next_idx = _parse_link_destination(cleaned, close_bracket + 2)
            if dest is None:
                i = close_bracket + 1
                continue

            i = next_idx
            if not dest or dest.startswith(("http://", "https://", "mailto:", "data:", "#")):
                continue
            target_path = dest.split("#", 1)[0].split("?", 1)[0].strip()
            if target_path:
                links.append((line_no, target_path, is_image))
        for um in REF_USE_RE.finditer(cleaned):
            ref_key = (um.group(3) or um.group(2)).strip().lower()
            dest = ref_defs.get(ref_key)
            if not dest or dest.startswith(("http://", "https://", "mailto:", "data:", "#")):
                continue
            target_path = dest.split("#", 1)[0].split("?", 1)[0].strip()
            if target_path:
                links.append((line_no, target_path, bool(um.group(1))))
    return links


def is_anti_pattern_doc(rel_path: Path) -> bool:
    return "anti-patterns" in rel_path.parts


def _resolve_link_target(doc_dir: Path, raw_target: str) -> Path:
    return Path(os.path.normpath(doc_dir / unquote(raw_target)))


def _resolve_index_path(docs_root: Path) -> Path | None:
    if not docs_root.is_dir():
        return None
    entries = {entry.name: entry for entry in docs_root.iterdir() if entry.is_file()}
    for candidate in ("INDEX.md", "index.md"):
        if candidate in entries:
            return entries[candidate]
    for name, entry in entries.items():
        if name.lower() == "index.md":
            return entry
    return None


def _is_excluded(rel_to_docs: str, rel_to_repo: str, exclude_prefixes: list[str]) -> bool:
    for prefix in exclude_prefixes:
        if (
            rel_to_docs == prefix
            or rel_to_docs.startswith(prefix + "/")
            or rel_to_repo == prefix
            or rel_to_repo.startswith(prefix + "/")
        ):
            return True
    return False


def _read_text_safely(path: Path) -> tuple[str | None, str | None]:
    last_err = ""
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return path.read_text(encoding=enc), None
        except UnicodeDecodeError as exc:
            last_err = str(exc)[:120]
        except OSError as exc:
            return None, str(exc)[:120]
    return None, last_err


def _has_updated_stamp(lines: list[str], body_start: int = 0) -> bool:
    window_end = max(20, body_start + 10)
    return any(UPDATED_STAMP_RE.search(line) for line in lines[:window_end])


def _is_negated_placeholder_mention(text: str, match: re.Match[str]) -> bool:
    return bool(NEGATED_PLACEHOLDER_PREFIX_RE.search(text[: match.start()]))


def _git_tracked_files(repo_root: Path) -> set[str]:
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", "ls-files"],
        cwd=repo_root,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return set()
    return {normalize_rel_path(line.strip()) for line in proc.stdout.splitlines() if line.strip()}


def _git_ignored_paths(repo_root: Path, candidates: set[str]) -> set[str]:
    if not candidates:
        return set()
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", "check-ignore", "--no-index", "-z", "--stdin"],
        cwd=repo_root,
        input="\0".join(sorted(candidates)),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if proc.returncode not in (0, 1):
        return set()
    return {normalize_rel_path(item) for item in proc.stdout.split("\0") if item}


def _collect_tracked_dirs(tracked_files: set[str]) -> set[str]:
    dirs: set[str] = set()
    for rel in tracked_files:
        parts = rel.split("/")
        for idx in range(1, len(parts)):
            dirs.add("/".join(parts[:idx]))
    return dirs


def _prewarm_ignored_cache(
    repo_root: Path,
    resolved_paths: list[Path],
    *,
    tracked_only: bool,
    tracked_files: set[str],
    tracked_dirs: set[str],
    ignore_link_prefixes: list[str],
    ignored_cache: dict[str, bool],
) -> None:
    if not tracked_only or not resolved_paths:
        return
    to_check: set[str] = set()
    for resolved in resolved_paths:
        try:
            target_rel = normalize_rel_path(resolved.relative_to(repo_root).as_posix())
        except ValueError:
            continue
        if any(
            target_rel == pref or target_rel.startswith(pref + "/")
            for pref in ignore_link_prefixes
        ):
            continue
        if target_rel in tracked_files or target_rel in tracked_dirs:
            continue
        if target_rel not in ignored_cache:
            to_check.add(target_rel)
    if to_check:
        ignored = _git_ignored_paths(repo_root, to_check)
        for target_rel in to_check:
            ignored_cache[target_rel] = target_rel in ignored


def _is_link_valid(
    repo_root: Path,
    resolved: Path,
    *,
    tracked_only: bool,
    tracked_files: set[str],
    tracked_dirs: set[str],
    ignore_link_prefixes: list[str],
    ignored_cache: dict[str, bool],
) -> bool:
    try:
        target_rel = normalize_rel_path(resolved.relative_to(repo_root).as_posix())
    except ValueError:
        # Link points outside repository root.
        return resolved.exists()
    if any(
        target_rel == pref or target_rel.startswith(pref + "/") for pref in ignore_link_prefixes
    ):
        return True
    if not tracked_only:
        return resolved.exists()
    if target_rel in tracked_files or target_rel in tracked_dirs:
        return True
    if target_rel not in ignored_cache:
        ignored = _git_ignored_paths(repo_root, {target_rel})
        ignored_cache[target_rel] = target_rel in ignored
    return ignored_cache[target_rel]


def check_repo(
    repo_root: Path,
    docs_dir: str = "docs",
    lang: str = "zh-CN",
    max_index_lines: int = 120,
    max_index_chars: int = 12000,
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    frontmatter_mode: str = "strict",
    tracked_only: bool = False,
    ignore_link_prefixes: list[str] | tuple[str, ...] = (),
    profile: str = "general",
    baseline_path: Path | None = None,
    no_suppress: bool = False,
    only_files: set[str] | None = None,
) -> list[Finding]:
    repo_root = repo_root.resolve()
    docs_root = repo_root / docs_dir
    locale = load_locale(lang, locales_dir=locales_dir)
    messages: dict[str, str] = locale["messages"]
    findings: list[Finding] = []
    repo_cfg = gate_common.load_repo_config(repo_root)
    merged_excludes = list(exclude_paths)
    cfg_excludes = repo_cfg.get("exclude")
    if isinstance(cfg_excludes, list):
        merged_excludes.extend(str(x) for x in cfg_excludes if isinstance(x, str))
    exclude_prefixes = [
        normalize_rel_path(p).rstrip("/") for p in merged_excludes if p and p.strip()
    ]
    norm_ignore_links = [
        normalize_rel_path(p).rstrip("/") for p in ignore_link_prefixes if p and p.strip()
    ]
    tracked_files = _git_tracked_files(repo_root) if tracked_only else set()
    tracked_dirs = _collect_tracked_dirs(tracked_files) if tracked_only else set()
    ignored_cache: dict[str, bool] = {}
    norm_only_files = (
        {normalize_rel_path(f) for f in only_files} if only_files is not None else None
    )

    index_path = _resolve_index_path(docs_root)
    index_resolved = index_path.resolve() if index_path is not None else None
    indexed_targets: set[Path] = set()
    if index_path is None:
        if norm_only_files is None:
            findings.append(
                Finding(
                    "INDEX_MISSING",
                    "error",
                    f"{docs_dir}/INDEX.md",
                    1,
                    messages["INDEX_MISSING"],
                    "docs/INDEX.md",
                )
            )
    else:
        index_rel = index_path.relative_to(repo_root).as_posix()
        report_index = norm_only_files is None or index_rel in norm_only_files
        index_text, index_err = _read_text_safely(index_path)
        if index_text is None:
            if report_index:
                findings.append(
                    Finding(
                        "DOC_DECODE_ERROR",
                        "error",
                        index_rel,
                        1,
                        messages["DOC_DECODE_ERROR"],
                        index_err or "decode error",
                    )
                )
            return findings
        index_lines = index_text.splitlines()
        if report_index and (
            len(index_lines) > max_index_lines or len(index_text) > max_index_chars
        ):
            detail_len = (
                f"{len(index_lines)} > {max_index_lines}"
                if len(index_lines) > max_index_lines
                else f"{len(index_text)} chars > {max_index_chars}"
            )
            findings.append(
                Finding(
                    "INDEX_TOO_LONG",
                    "error",
                    index_rel,
                    len(index_lines),
                    messages["INDEX_TOO_LONG"],
                    detail_len,
                )
            )
        index_links_extracted = extract_relative_links(strip_code_fences(index_lines))
        _prewarm_ignored_cache(
            repo_root,
            [_resolve_link_target(index_path.parent, lt) for _, lt, _ in index_links_extracted],
            tracked_only=tracked_only,
            tracked_files=tracked_files,
            tracked_dirs=tracked_dirs,
            ignore_link_prefixes=norm_ignore_links,
            ignored_cache=ignored_cache,
        )
        for line_no, link_target, is_image in index_links_extracted:
            resolved = _resolve_link_target(index_path.parent, link_target)
            if _is_link_valid(
                repo_root,
                resolved,
                tracked_only=tracked_only,
                tracked_files=tracked_files,
                tracked_dirs=tracked_dirs,
                ignore_link_prefixes=norm_ignore_links,
                ignored_cache=ignored_cache,
            ):
                if not is_image and not resolved.is_dir():
                    indexed_targets.add(resolved)
            elif report_index:
                findings.append(
                    Finding(
                        "BROKEN_LINK",
                        "error",
                        index_rel,
                        line_no,
                        messages["BROKEN_LINK"],
                        link_target,
                    )
                )

    if norm_only_files is None and not docs_root.is_dir():
        return findings

    profile_matched_count = 0
    pending_link_checks: list[tuple[str, int, str, Path]] = []
    placeholder_res = [re.compile(p, re.IGNORECASE) for p in locale.get("placeholder_patterns", [])]
    heading_res = [
        re.compile(p, re.IGNORECASE) for p in locale.get("chronicle_heading_patterns", [])
    ]
    phrase_res = [re.compile(p, re.IGNORECASE) for p in locale.get("chronicle_phrase_patterns", [])]

    if norm_only_files is not None:
        md_candidates = sorted(
            repo_root / rel
            for rel in norm_only_files
            if (repo_root / rel).is_file() and rel.lower().endswith(".md")
        )
    elif tracked_only:
        docs_prefix = normalize_rel_path(docs_dir).strip("/")
        md_candidates = sorted(
            repo_root / rel
            for rel in tracked_files
            if rel.lower().endswith(".md")
            and (docs_prefix in ("", ".") or rel.startswith(docs_prefix + "/"))
            and (repo_root / rel).is_file()
        )
    else:
        docs_prefix = normalize_rel_path(docs_dir).strip("/")
        docs_exclude_prefixes: list[str] = []
        for p in exclude_prefixes:
            if docs_prefix and docs_prefix != "." and p.startswith(docs_prefix + "/"):
                docs_exclude_prefixes.append(p[len(docs_prefix) + 1 :])
            else:
                docs_exclude_prefixes.append(p)
        md_candidates = [
            p
            for p in gate_common.walk_files_pruned(
                docs_root,
                {".git", "node_modules", "__pycache__", "target", ".venv", "venv"},
                exclude_paths=docs_exclude_prefixes,
            )
            if p.suffix.lower() == ".md"
        ]
    doc_idx_cache: dict[tuple[str, ...], Any] = {}
    for md_path in md_candidates:
        md_resolved = Path(os.path.normpath(md_path))
        if index_resolved is not None and md_resolved == Path(os.path.normpath(index_resolved)):
            continue
        rel_to_repo = md_path.relative_to(repo_root)
        rel_str = rel_to_repo.as_posix()
        if tracked_only and rel_str not in tracked_files:
            continue
        try:
            rel_to_docs = md_path.relative_to(docs_root).as_posix()
            in_docs_dir = True
        except ValueError:
            rel_to_docs = rel_str
            in_docs_dir = False
        if _is_excluded(rel_to_docs, rel_str, exclude_prefixes):
            continue

        if (
            in_docs_dir
            and index_resolved is not None
            and md_resolved not in indexed_targets
            and "failures" not in rel_to_repo.parts[:-1]
        ):
            orphan_msg = messages["ORPHAN_DOC"].replace("docs/INDEX.md", index_rel)
            findings.append(
                Finding("ORPHAN_DOC", "error", rel_str, 1, orphan_msg, rel_str)
            )

        content, dec_err = _read_text_safely(md_path)
        if content is None:
            findings.append(
                Finding(
                    "DOC_DECODE_ERROR",
                    "error",
                    rel_str,
                    1,
                    messages["DOC_DECODE_ERROR"],
                    dec_err or "decode error",
                )
            )
            continue
        lines = content.splitlines()
        meta, body_start = parse_frontmatter(content)
        visible_lines = strip_code_fences(lines)

        rel_links = extract_relative_links(visible_lines)
        for line_no, link_target, _is_image in rel_links:
            resolved = _resolve_link_target(md_path.parent, link_target)
            pending_link_checks.append((rel_str, line_no, link_target, resolved))

        is_exempt_doc = (
            md_path.name.lower() in EXEMPT_LEAF_NAMES
            or "failures" in rel_to_repo.parts[:-1]
            or is_anti_pattern_doc(
            rel_to_repo
        ))
        skip_meta = is_exempt_doc or frontmatter_mode in ("off", "none")
        if "_frontmatter_error" in meta:
            findings.append(
                Finding(
                    "FRONTMATTER_MISSING",
                    "error",
                    rel_str,
                    1,
                    messages["FRONTMATTER_MISSING"],
                    str(meta["_frontmatter_error"]),
                )
            )
        if not skip_meta:
            missing = [k for k in ("doc_type", "status", "source_files") if k not in meta]
            if missing:
                require_frontmatter = frontmatter_mode == "strict" or (
                    frontmatter_mode == "compat" and not _has_updated_stamp(lines, body_start)
                )
                if require_frontmatter:
                    findings.append(
                        Finding(
                            "FRONTMATTER_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["FRONTMATTER_MISSING"],
                            ",".join(missing),
                        )
                    )
            else:
                doc_type = str(meta["doc_type"]).strip()
                if doc_type not in ALLOWED_DOC_TYPES:
                    findings.append(
                        Finding(
                            "INVALID_DOC_TYPE",
                            "error",
                            rel_str,
                            1,
                            messages["INVALID_DOC_TYPE"],
                            doc_type,
                        )
                    )
                status_val = str(meta["status"]).strip()
                if status_val not in ALLOWED_STATUSES:
                    findings.append(
                        Finding(
                            "INVALID_STATUS",
                            "error",
                            rel_str,
                            1,
                            messages["INVALID_STATUS"],
                            status_val,
                        )
                    )
                if "lang" in meta and str(meta["lang"]).strip() not in ("en", "zh-CN"):
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            f"invalid lang={meta['lang']}",
                        )
                    )
                raw_srcs = meta["source_files"]
                if status_val == "active" and doc_type in CURRENT_STATE_DOC_TYPES and not raw_srcs:
                    findings.append(
                        Finding(
                            "BROKEN_SOURCE_FILE",
                            "error",
                            rel_str,
                            1,
                            messages["BROKEN_SOURCE_FILE"],
                            "empty source_files for active doc",
                        )
                    )
                src_files = raw_srcs if isinstance(raw_srcs, list) else [raw_srcs]
                for raw_src in src_files:
                    norm_src = normalize_rel_path(str(raw_src))
                    exists = (
                        norm_src in tracked_files
                        if tracked_only
                        else (repo_root / norm_src).is_file()
                    )
                    if not exists:
                        findings.append(
                            Finding(
                                "BROKEN_SOURCE_FILE",
                                "error",
                                rel_str,
                                1,
                                messages["BROKEN_SOURCE_FILE"],
                                norm_src,
                            )
                        )

        if (
            str(meta.get("status", "")).strip() == "active"
            and str(meta.get("doc_type", "")).strip() in CURRENT_STATE_DOC_TYPES
            and isinstance(meta.get("source_files"), list)
        ):
            code_srcs = [
                repo_root / normalize_rel_path(str(x))
                for x in meta["source_files"]
                if (repo_root / normalize_rel_path(str(x))).is_file()
                and Path(str(x)).suffix.lower() in (repo_index.PY_EXTS | repo_index.JS_TS_EXTS)
            ]
            if code_srcs:
                src_key = tuple(sorted(str(p) for p in code_srcs))
                idx = doc_idx_cache.get(src_key)
                if idx is None:
                    idx = repo_index.build_repo_index(repo_root, only_files=code_srcs)
                    doc_idx_cache[src_key] = idx
                for line_no, txt in visible_lines:
                    if line_no <= body_start or _DOC_PROPOSAL_SYMBOL_RE.search(txt):
                        continue
                    for m_sym in _DOC_SYMBOL_RE.finditer(txt):
                        sym = m_sym.group(1)
                        if (
                            ("_" in sym or len(sym) >= 8)
                            and sym not in _DOC_SYMBOL_BUILTINS
                            and sym not in idx.all_symbols
                        ):
                            findings.append(
                                Finding(
                                    "DOC_BROKEN_SYMBOL_REF",
                                    "error",
                                    rel_str,
                                    line_no,
                                    messages.get("DOC_BROKEN_SYMBOL_REF", "DOC_BROKEN_SYMBOL_REF"),
                                    f"{sym}()",
                                )
                            )
        if (
            is_anti_pattern_doc(rel_to_repo)
            or md_path.name == "failures.md"
            or "failures" in rel_to_repo.parts[:-1]
        ):
            continue

        body_visible = [
            (ln, strip_inline_code(txt)) for ln, txt in visible_lines if ln > body_start
        ]
        for line_no, txt in body_visible:
            for pattern in placeholder_res:
                match = pattern.search(txt)
                if match and not _is_negated_placeholder_mention(txt, match):
                    findings.append(
                        Finding(
                            "PLACEHOLDER_LEFT",
                            "error",
                            rel_str,
                            line_no,
                            messages["PLACEHOLDER_LEFT"],
                            txt.strip()[:80],
                        )
                    )
                    break

        doc_type_val = str(meta.get("doc_type", "")).strip()
        if doc_type_val in CURRENT_STATE_DOC_TYPES:
            for line_no, txt in body_visible:
                if any(p.search(txt) for p in heading_res) or any(
                    p.search(txt) for p in phrase_res
                ):
                    findings.append(
                        Finding(
                            "CHRONICLE_LOG",
                            "error",
                            rel_str,
                            line_no,
                            messages["CHRONICLE_LOG"],
                            txt.strip()[:80],
                        )
                    )

        is_prd_doc = (
            doc_type_val == "prd"
            or "prd" in rel_str.lower()
            or (
                (doc_type_val == "plan" or rel_str.startswith("docs/plans/"))
                and any(re.search(r"^#\s+.*\bPRD\b", ln) for _, ln in visible_lines[:15])
            )
        )
        is_adr_doc = (
            doc_type_val == "decision"
            or "adr" in rel_str.lower()
            or rel_str.startswith("docs/decisions/")
        )
        is_arch_doc = doc_type_val == "architecture" or rel_str.startswith("docs/architecture/")
        if profile == "prd" and not is_exempt_doc and is_prd_doc:
            profile_matched_count += 1
            if doc_type_val not in ("", "plan"):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        f"profile=prd requires doc_type=plan (got {doc_type_val})",
                    )
                )
            body_text = chr(10).join(txt for _, txt in body_visible)
            has_3col = any(
                len([c for c in ln.split(chr(124)) if c.strip()]) >= 3
                for _, ln in body_visible
                if chr(124) in ln
            )
            if not has_3col:
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=prd requires >=3-column markdown table",
                    )
                )
            for marker in ("Non-Goals", "CAP-", "PRD-", "INV-", "Open Questions"):
                if marker.lower() not in body_text.lower():
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            f"profile=prd missing={marker}",
                        )
                    )
            if (
                not re.search(r"\bCAP-\d{2,}\b", body_text)
                or not re.search(r"\bPRD-\d{2,}\b", body_text)
                or not re.search(r"\bINV-\d{2,}\b", body_text)
            ):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=prd requires numbered CAP-xx, PRD-xx, and INV-xx IDs",
                    )
                )
            inv_rows = [
                ln
                for _, ln in body_visible
                if chr(124) in ln and re.search(r"\bINV-\d{2,}\b", ln)
            ]
            if inv_rows and not any(
                len([c for c in ln.split(chr(124)) if c.strip()]) >= 4 for ln in inv_rows
            ):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=prd requires >=4-column INV-xx table row",
                    )
                )
            if re.search(r"\|\s*OQ-\d+[^|]*\|[^|]*\|\s*(?:pending|open|tbd)\s*\|", body_text, re.I):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=prd has unresolved OQ-xx row (pending/open)",
                    )
                )
            if re.search(
                r"\|\s*(?:SIGNOFF|INV)-\d+[^|]*\|.*\|\s*(?:pending|open|blocked|unapproved|rejected|待签核|未签核)\s*\|",
                body_text,
                re.I,
            ):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=prd has blocked cross-role sign-off row",
                    )
                )
        elif profile == "adr" and not is_exempt_doc and is_adr_doc:
            profile_matched_count += 1
            if doc_type_val not in ("", "decision"):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        f"profile=adr requires doc_type=decision (got {doc_type_val})",
                    )
                )
            body_text = chr(10).join(txt for _, txt in body_visible)
            for marker in ("Context", "Decision", "Alternatives", "Reopen Trigger"):
                if marker.lower() not in body_text.lower():
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            f"profile=adr missing={marker}",
                        )
                    )
            list_items = sum(
                1 for _, ln in body_visible if re.match(r"^\s*(?:[-*]|\d+\.|\|)\s+", ln)
            )
            if list_items < 2:
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=adr requires >=2 structured alternatives/items",
                    )
                )
        elif profile == "architecture" and not is_exempt_doc and is_arch_doc:
            profile_matched_count += 1
            if doc_type_val not in ("", "architecture"):
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        f"profile=architecture requires doc_type=architecture (got {doc_type_val})",
                    )
                )
            body_text = "".join(txt + chr(10) for _, txt in body_visible)
            if "bnd-" not in body_text.lower() and "boundar" not in body_text.lower():
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=architecture missing=Boundaries",
                    )
                )
            if "module" not in body_text.lower() and "component" not in body_text.lower():
                findings.append(
                    Finding(
                        "DOC_PROFILE_MISSING",
                        "error",
                        rel_str,
                        1,
                        messages["DOC_PROFILE_MISSING"],
                        "profile=architecture missing=Modules",
                    )
                )

        elif profile == "ux" and not is_exempt_doc:
            body_text = chr(10).join(txt for _, txt in body_visible)
            low_ux = body_text.lower()
            is_ux_doc = (
                "ux" in rel_str.lower()
                or "design" in rel_str.lower()
                or "surface mode" in low_ux
                or "sm-0" in low_ux
            )
            if is_ux_doc:
                profile_matched_count += 1
                if "surface" not in low_ux:
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            "profile=ux missing=Surface Mode",
                        )
                    )
                if "oklch" not in low_ux and "contrast" not in low_ux and "对比度" not in body_text:
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            "profile=ux missing=OKLCH/Contrast",
                        )
                    )
                if (
                    "6-state" not in low_ux
                    and "六态" not in body_text
                    and not all(k in low_ux for k in ("loading", "empty", "error"))
                ):
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            "profile=ux missing=6-state matrix",
                        )
                    )
                if chr(124) not in body_text:
                    findings.append(
                        Finding(
                            "DOC_PROFILE_MISSING",
                            "error",
                            rel_str,
                            1,
                            messages["DOC_PROFILE_MISSING"],
                            "profile=ux missing markdown table",
                        )
                    )

    _prewarm_ignored_cache(
        repo_root,
        [resolved for _, _, _, resolved in pending_link_checks],
        tracked_only=tracked_only,
        tracked_files=tracked_files,
        tracked_dirs=tracked_dirs,
        ignore_link_prefixes=norm_ignore_links,
        ignored_cache=ignored_cache,
    )
    for rel_str, line_no, link_target, resolved in pending_link_checks:
        if not _is_link_valid(
            repo_root,
            resolved,
            tracked_only=tracked_only,
            tracked_files=tracked_files,
            tracked_dirs=tracked_dirs,
            ignore_link_prefixes=norm_ignore_links,
            ignored_cache=ignored_cache,
        ):
            findings.append(
                Finding(
                    "BROKEN_LINK",
                    "error",
                    rel_str,
                    line_no,
                    messages["BROKEN_LINK"],
                    link_target,
                )
            )

    if profile in ("prd", "adr", "architecture", "ux") and profile_matched_count == 0:
        findings.append(
            Finding(
                "DOC_PROFILE_MISSING",
                "error",
                docs_dir,
                1,
                messages["DOC_PROFILE_MISSING"],
                f"profile={profile} matched 0 documents",
            )
        )
    findings, _ = gate_common.filter_suppressed_findings(
        findings, repo_root, is_single_file=False, no_suppress=no_suppress
    )
    if baseline_path is not None:
        findings, _ = gate_common.filter_baseline(
            findings, gate_common.load_baseline(baseline_path, expected_root=repo_root.name)
        )
    return findings


def find_affected_docs(
    repo_root: Path,
    changed_files: list[str],
    docs_dir: str = "docs",
) -> list[str]:
    repo_root = repo_root.resolve()
    docs_root = repo_root / docs_dir
    if not docs_root.is_dir():
        return []
    changed_norm = {normalize_rel_path(p) for p in changed_files if p.strip()}
    affected: list[str] = []
    for md_path in [
        p
        for p in gate_common.walk_files_pruned(docs_root, {".git", "node_modules", "__pycache__"})
        if p.suffix.lower() == ".md"
    ]:
        text, err = _read_text_safely(md_path)
        if text is None:
            print(f"[WARN] skipped unreadable doc {md_path}: {err}", file=sys.stderr)
            continue
        meta, _ = parse_frontmatter(text)
        rel_posix = md_path.relative_to(repo_root).as_posix()
        status_val = str(meta.get("status", "")).strip().lower()
        if "/done/" in rel_posix or status_val in {"archived", "done", "superseded"}:
            continue
        src_files = meta.get("source_files")
        if not src_files:
            continue
        entries = src_files if isinstance(src_files, list) else [src_files]
        norm_entries = {normalize_rel_path(str(item)) for item in entries}
        if norm_entries & changed_norm:
            affected.append(md_path.relative_to(repo_root).as_posix())
    return affected


def fingerprint_finding(item: dict[str, Any]) -> str:
    key = f"{item['rule_id']}|{item['file']}|{item['detail']}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def record_failures(
    ledger_path: Path,
    findings: list[dict[str, Any]],
    max_retries: int = 2,
) -> dict[str, Any]:
    if ledger_path.exists() and not ledger_path.is_file():
        raise ValueError(f"Ledger path is not a regular file: {ledger_path}")
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = ledger_path.with_suffix(".lock")
    lock_fd = None
    for _ in range(100):
        try:
            lock_fd = os.open(lock_path, os.O_CREAT + os.O_EXCL + os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 10.0:
                    lock_path.unlink(missing_ok=True)
            except OSError:
                pass
            time.sleep(0.02)
    if lock_fd is None:
        raise TimeoutError(f"Could not acquire lock for {ledger_path}")
    try:
        return _record_failures_locked(ledger_path, findings, max_retries=max_retries)
    finally:
        try:
            os.close(lock_fd)
        except OSError:
            pass
        lock_path.unlink(missing_ok=True)


def _record_failures_locked(
    ledger_path: Path, findings: list[dict[str, Any]], max_retries: int = 2
) -> dict[str, Any]:
    rows: dict[str, dict[str, Any]] = {}
    existing_events: list[str] = []
    preserved_notes: list[str] = []
    in_events = False
    if ledger_path.is_file():
        ledger_text, ledger_err = _read_text_safely(ledger_path)
        if ledger_text is None:
            raise ValueError(f"Unreadable ledger {ledger_path}: {ledger_err}")
        for line in ledger_text.splitlines():
            stripped = line.strip()
            if stripped == "## Event History":
                in_events = True
                continue
            if in_events:
                if stripped.startswith("- "):
                    existing_events.append(stripped)
                elif stripped:
                    preserved_notes.append(line)
                continue
            match = LEDGER_ROW_RE.match(stripped)
            if match:
                fp = match.group("fp")
                rows[fp] = {
                    "fp": fp,
                    "rule_id": match.group("rule"),
                    "file": match.group("file").strip(),
                    "count": int(match.group("count")),
                    "detail": match.group("detail").strip(),
                }
            elif (
                stripped
                and not stripped.startswith("# Failure Ledger")
                and not stripped.startswith("Deduplicated gate failures")
                and not stripped.startswith("| Fingerprint |")
                and not stripped.startswith("|---|")
            ):
                preserved_notes.append(line)

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated = 0
    tripped: list[dict[str, Any]] = []
    for item in findings:
        fp = fingerprint_finding(item)
        raw_detail = str(item.get("detail", ""))
        safe_detail = raw_detail.replace("|", "/").replace("\n", " ").strip()[:100]
        if fp in rows:
            rows[fp]["count"] += 1
        else:
            rows[fp] = {
                "fp": fp,
                "rule_id": item["rule_id"],
                "file": item["file"],
                "count": 1,
                "detail": safe_detail,
            }
        hit_n = rows[fp]["count"]
        existing_events.append(
            f"- `{ts}` `{fp}` `{item['rule_id']}` {item['file']} (hit #{hit_n}): {safe_detail}"
        )
        if hit_n > max_retries:
            tripped.append(rows[fp])
        updated += 1

    header = [
        "# Failure Ledger / 门禁失败教训库",
        "",
        "Deduplicated gate failures recorded by `scripts/doc_gate.py record-failure`.",
        "",
        "| Fingerprint | Rule | File | Hits | Detail |",
        "|---|---|---|---|---|",
    ]
    sorted_rows = sorted(rows.values(), key=lambda r: (-r["count"], r["rule_id"], r["file"]))
    body = [
        f"| `{r['fp']}` | `{r['rule_id']}` | {r['file']} | {r['count']} | {r['detail']} |"
        for r in sorted_rows
    ]
    notes_section = ["", *preserved_notes] if preserved_notes else []
    events_section = ["", "## Event History", ""] + existing_events if existing_events else []
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    full_lines = header + body + notes_section + events_section
    fd, tmp_name = tempfile.mkstemp(prefix=".ledger_", suffix=".tmp", dir=str(ledger_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(chr(10).join(full_lines) + chr(10))
        os.replace(tmp_name, ledger_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return {
        "recorded": updated,
        "max_retries": max_retries,
        "circuit_breaker_tripped": len(tripped) > 0,
        "tripped": tripped,
    }


_DOC_SYMBOL_RE = re.compile(
    r"`(?:[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_]{3,})\([^`\n]*\)`"
)
_DOC_PROPOSAL_SYMBOL_RE = re.compile(r"(?i)\bproposal\s+name\b|\u65b9\u6848\u540d")
_DOC_SYMBOL_BUILTINS = {
    "main", "open", "print", "len", "str", "int", "dict", "list", "set", "tuple",
    "super", "isinstance", "sorted", "ip_address", "HTMLParser", "getattr", "setattr", "hasattr",
    "is_file", "drop_all", "extractall", "is_relative_to", "realpath",
    "startswith", "endswith", "includes", "fromstring", "execute",
}


def sync_doc_counts(repo_root: Path, locales_dir: Path | None = None) -> int:
    loc_fp = (locales_dir or (repo_root / "locales")) / "en.json"
    ov_fp = repo_root / "docs" / "architecture" / "overview.md"
    if not loc_fp.is_file() or not ov_fp.is_file():
        return 0
    msgs = json.loads(loc_fp.read_text(encoding="utf-8")).get("messages", {})
    total = len(msgs)
    doc_cnt = sum(1 for k in msgs if k in DOC_RULE_IDS)
    ui_cnt = sum(1 for k in msgs if k.startswith("UI_"))
    be_cnt = sum(1 for k in msgs if k.startswith("BE_"))
    sec_cnt = sum(1 for k in msgs if k.startswith("SEC_"))
    db_cnt = sum(1 for k in msgs if k.startswith("DB_"))
    test_cnt = sum(1 for k in msgs if k.startswith("TEST_"))
    ai_cnt = sum(1 for k in msgs if k.startswith("AI_"))
    rel_cnt = sum(1 for k in msgs if k.startswith("REL_"))
    con_cnt = sum(1 for k in msgs if k.startswith("CONTRACT_"))
    raw = ov_fp.read_text(encoding="utf-8")
    summary = (
        f"\u8986\u76d6\u5168\u90e8 {total} \u6761\u5df2\u58f0\u660e"
        f"\u9759\u6001\u95e8\u7981\uff08{doc_cnt} \u6761\u6587\u6863 + {ui_cnt} \u6761 UI + "
        f"{be_cnt} \u6761\u540e\u7aef + {sec_cnt} \u6761\u5b89\u5168 + "
        f"{db_cnt} \u6761\u5b58\u50a8 + {test_cnt} \u6761\u6d4b\u8bd5 + "
        f"{ai_cnt} \u6761 AI/RAG + {rel_cnt} \u6761\u53d1\u5e03 + "
        f"{con_cnt} \u6761\u5951\u7ea6\uff09"
    )
    ov_pat = (
        r"\u8986\u76d6\u5168\u90e8 \d+ \u6761\u5df2\u58f0\u660e"
        r"\u9759\u6001\u95e8\u7981\uff08[^\uff09]+\uff09"
    )
    new = re.sub(ov_pat, summary, raw)
    sec_p = r"(\| `scripts/sec_gate\.py` \|[^\|]*\u6821\u9a8c )\d+( \u6761 CI/CD)"
    doc_p = (
        r"(\| `scripts/doc_gate\.py` \|[^\|]*\u6821\u9a8c )\d+"
        r"( \u6761\u7ed3\u6784\u4e0e\u5143\u6570\u636e\u4e0d\u53d8\u91cf)"
    )
    ui_p = (
        r"(\| `scripts/ui_gate\.py` \|[^\|]*\u6821\u9a8c )\d+"
        r"( \u6761\u7eaf\u8bed\u6cd5/\u7ed3\u6784\u786c\u4e0d\u53d8\u91cf)"
    )
    new = re.sub(sec_p, rf"\g<1>{sec_cnt}\g<2>", new)
    new = re.sub(doc_p, rf"\g<1>{doc_cnt}\g<2>", new)
    new = re.sub(ui_p, rf"\g<1>{ui_cnt}\g<2>", new)
    changed = 0
    if new != raw:
        ov_fp.write_text(new, encoding="utf-8")
        changed += 1
    rd_zh = repo_root / "README.md"
    if rd_zh.is_file():
        rz = rd_zh.read_text(encoding="utf-8")
        zh_line = (
            f"locales/ \u5171 {total} \u6761\u5df2\u58f0\u660e\u89c4\u5219\uff1a"
            f"{doc_cnt} \u6761\u6587\u6863 + {ui_cnt} \u6761 UI + {be_cnt} \u6761\u540e\u7aef + "
            f"{sec_cnt} \u6761\u5b89\u5168 + {db_cnt} \u6761\u5b58\u50a8 + "
            f"{test_cnt} \u6761\u6d4b\u8bd5 + {ai_cnt} \u6761 AI/RAG + "
            f"{rel_cnt} \u6761\u53d1\u5e03 + {con_cnt} \u6761\u5951\u7ea6"
        )
        zh_pat = r"locales/ \u5171 \d+ \u6761\u5df2\u58f0\u660e\u89c4\u5219[\uff1a:][^\uff09\n]+"
        rz2 = re.sub(zh_pat, zh_line, rz)
        ui_r = r"(`scripts/ui_gate\.py`\uff08)\d+( \u6761\uff09)"
        sec_r = r"(`scripts/sec_gate\.py`\uff08)\d+( \u6761)"
        doc_r = r"(`scripts/doc_gate\.py`\uff08)\d+( \u6761)"
        rz2 = re.sub(ui_r, rf"\g<1>{ui_cnt}\g<2>", rz2)
        rz2 = re.sub(sec_r, rf"\g<1>{sec_cnt}\g<2>", rz2)
        rz2 = re.sub(doc_r, rf"\g<1>{doc_cnt}\g<2>", rz2)
        if rz2 != rz:
            rd_zh.write_text(rz2, encoding="utf-8")
            changed += 1
    rd_en = repo_root / "README.en.md"
    if rd_en.is_file():
        re_txt = rd_en.read_text(encoding="utf-8")
        en_line = (
            f"{total} declared rules in locales/: {doc_cnt} docs + {ui_cnt} UI + "
            f"{be_cnt} Python backend + {sec_cnt} security + {db_cnt} storage + "
            f"{test_cnt} testing + {ai_cnt} AI/RAG + {rel_cnt} release + {con_cnt} contract"
        )
        re2 = re.sub(r"\d+ declared rules in locales/: [^)\n]+", en_line, re_txt)
        if re2 != re_txt:
            rd_en.write_text(re2, encoding="utf-8")
            changed += 1
    return changed

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doc_gate",
        description="Deterministic documentation quality gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check_p = sub.add_parser("check", help="Validate repository docs against structural rules.")
    check_p.add_argument("repo_root", nargs="?", default=".", help="Path to repository root.")
    check_p.add_argument("--docs-dir", default="docs", help="Docs directory relative to repo_root.")
    check_p.add_argument("--lang", default="zh-CN", help="Locale pack name in locales/.")
    check_p.add_argument("--max-index-lines", type=int, default=120, help="Max lines in INDEX.md.")
    check_p.add_argument(
        "--max-index-chars", type=int, default=12000, help="Max chars in INDEX.md."
    )
    check_p.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Repeatable archive/frozen path prefix relative to docs_dir or repo_root to exclude.",
    )
    check_p.add_argument(
        "--frontmatter-mode",
        choices=["strict", "compat", "none", "off"],
        default="strict",
        help="Frontmatter mode: strict, compat, or none (skip metadata checks).",
    )
    check_p.add_argument(
        "--profile",
        choices=["general", "prd", "adr", "architecture", "ux"],
        default="general",
        help="Optional structural profile check: general, prd, or adr.",
    )
    check_p.add_argument(
        "--tracked-only",
        action="store_true",
        help="Validate docs and links strictly against git ls-files for CI parity.",
    )
    check_p.add_argument(
        "--ignore-link-prefix",
        action="append",
        default=[],
        help="Repeatable repo-relative path prefix (e.g. tmp, research) skipped in link checks.",
    )
    check_p.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format.",
    )
    check_p.add_argument("--no-suppress", action="store_true", help="Ignore gate-ignore comments.")
    check_p.add_argument(
        "--fix", action="store_true", help="Auto-sync rule counts in overview.md."
    )
    check_p.add_argument("--baseline", type=Path, default=None, help="Baseline JSON to suppress.")
    check_p.add_argument(
        "--write-baseline",
        type=Path,
        default=None,
        help="Write current findings to baseline JSON and exit 0.",
    )

    aff_p = sub.add_parser("affected", help="Find docs affected by changed source files.")
    aff_p.add_argument("repo_root", nargs="?", default=".", help="Path to repository root.")
    aff_p.add_argument("--docs-dir", default="docs", help="Docs directory relative to repo_root.")
    aff_p.add_argument("--changed", nargs="+", required=True, help="Changed source file paths.")
    aff_p.add_argument("--format", choices=["text", "json"], default="text", help="Output format.")

    rec_p = sub.add_parser(
        "record-failure",
        help="Deduplicate and record gate failures with retry circuit breaker.",
    )
    rec_p.add_argument("repo_root", nargs="?", default=".", help="Path to repository root.")
    rec_p.add_argument("--input", required=True, help="JSON report from `doc_gate check`.")
    rec_p.add_argument("--ledger", default="docs/failures.md", help="Failure ledger path.")
    rec_p.add_argument(
        "--shard",
        default=None,
        help="Shard name (or auto) under docs/failures/<shard>.md.",
    )
    rec_p.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="Trip circuit breaker (exit 2) when hits exceed this limit.",
    )
    rec_p.add_argument("--format", choices=["text", "json"], default="text", help="Output format.")
    sub.add_parser("self-test", help="Run embedded negative/positive self-tests.")
    return parser


def run_self_test(lang: str = "zh-CN") -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        docs = base / "docs"
        docs.mkdir()
        (base / "src.py").write_text("x = 1\n", encoding="utf-8")
        (docs / "INDEX.md").write_text("- [A](a.md)\n", encoding="utf-8")
        (docs / "a.md").write_text(
            "---\ndoc_type: guide\nstatus: active\nsource_files: [src.py]\n---\n# A\n",
            encoding="utf-8",
        )
        ok_res = check_repo(base, lang=lang)
        (docs / "bad_gbk.md").write_bytes("# 中文".encode("gbk"))
        gbk_res = check_repo(base, lang=lang)
        ok = (len(ok_res) == 0) and any(f.rule_id == "DOC_DECODE_ERROR" for f in gbk_res)
        print("[PASS] doc_gate self-test OK" if ok else "[FAIL] doc_gate self-test failed")
        return 0 if ok else 1


def _resolve_check_target(
    raw_target: str, docs_dir: str
) -> tuple[Path, str, set[str] | None]:
    target = Path(raw_target).resolve()
    if target.is_file():
        repo_root: Path | None = None
        for cur in (target.parent, *target.parent.parents):
            if (cur / ".git").exists():
                repo_root = cur
                break
        if repo_root is None:
            for cur in (target.parent, *target.parent.parents):
                if cur.name == docs_dir and (cur.parent / docs_dir).is_dir():
                    repo_root = cur.parent
                    break
                if (cur / docs_dir).is_dir():
                    repo_root = cur
                    break
        if repo_root is None:
            repo_root = target.parent
        return repo_root, docs_dir, {target.relative_to(repo_root).as_posix()}
    if target.is_dir() and target.name == docs_dir and not (target / docs_dir).is_dir():
        return target.parent, target.name, None
    return target, docs_dir, None


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()

    if args.command == "check":
        repo_root, docs_dir, only_files = _resolve_check_target(args.repo_root, args.docs_dir)
        if not repo_root.is_dir():
            print(f"[ERROR] Repo root not found: {repo_root}", file=sys.stderr)
            return 2
        if args.fix:
            sync_doc_counts(repo_root)
        try:
            findings = check_repo(
                repo_root=repo_root,
                docs_dir=docs_dir,
                lang=args.lang,
                max_index_lines=args.max_index_lines,
                max_index_chars=args.max_index_chars,
                exclude_paths=args.exclude,
                frontmatter_mode=args.frontmatter_mode,
                tracked_only=args.tracked_only,
                ignore_link_prefixes=args.ignore_link_prefix,
                profile=args.profile,
                baseline_path=args.baseline,
                no_suppress=args.no_suppress,
                only_files=only_files,
            )
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        if args.write_baseline is not None:
            if any(
                f.rule_id == "DOC_DECODE_ERROR"
                or (f.rule_id == "DOC_PROFILE_MISSING" and "matched 0 documents" in f.detail)
                for f in findings
            ):
                print(
                    "[ERROR] Cannot write baseline when ERROR/UNKNOWN findings exist",
                    file=sys.stderr,
                )
                return 2
            written = gate_common.write_baseline(
                args.write_baseline, findings, root_id=repo_root.name
            )
            print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
            return 0
        payload = {
            "passed": len(findings) == 0,
            "count": len(findings),
            "findings": [asdict(f) for f in findings],
        }
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            if not findings:
                print(f"[PASS] docs gate clean ({args.lang})")
            else:
                for f in findings:
                    print(f"[FAIL] {f.rule_id} {f.file}:{f.line} - {f.message} ({f.detail})")
                print(f"Total findings: {len(findings)}")
        return 0 if not findings else 1

    repo_root = Path(args.repo_root).resolve()
    if args.command == "affected":
        docs = find_affected_docs(
            repo_root=repo_root,
            changed_files=args.changed,
            docs_dir=args.docs_dir,
        )
        if args.format == "json":
            print(json.dumps({"affected_docs": docs}, ensure_ascii=False, indent=2))
        else:
            for doc in docs:
                print(doc)
        return 0

    if args.command == "record-failure":
        in_text, in_err = _read_text_safely(Path(args.input))
        if in_text is None:
            print(f"[ERROR] Cannot read input report: {in_err}", file=sys.stderr)
            return 2
        try:
            report = json.loads(in_text)
            if not isinstance(report, dict) or not isinstance(report.get("findings", []), list):
                raise ValueError("Input JSON must be an object with a 'findings' list")
            items = report.get("findings", [])
            for item in items:
                if not isinstance(item, dict) or not {"rule_id", "file"} <= set(item.keys()):
                    raise ValueError("Each finding must be an object with 'rule_id' and 'file'")
            if args.shard:
                raw_s = args.shard
                if raw_s == "auto" and items:
                    first_f = str(items[0].get("file", "general")).replace("\\", "/")
                    raw_s = Path(first_f).parts[0] if "/" in first_f else Path(first_f).stem
                slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(raw_s)).strip("-") or "general"
                ledger_path = repo_root / "docs" / "failures" / f"{slug}.md"
            else:
                ledger_path = repo_root / args.ledger
            result = record_failures(ledger_path, items, max_retries=args.max_retries)
        except (
            ValueError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
            OSError,
            TimeoutError,
        ) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        if args.format == "json":
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"Recorded {result['recorded']} finding(s) into {ledger_path}")
            if result["circuit_breaker_tripped"]:
                count_t = len(result["tripped"])
                print(
                    f"[CIRCUIT_BREAKER_TRIPPED] {count_t} failure(s) "
                    f"exceeded max_retries={args.max_retries}"
                )
        return 2 if result["circuit_breaker_tripped"] else 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
