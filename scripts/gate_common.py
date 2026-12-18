from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

GATE_IGNORE_RE = re.compile(r"gate-ignore\s*:\s*([A-Za-z0-9_*,\s-]+)", re.IGNORECASE)
_GATE_EXPIRES_RE = re.compile(r"\bexpires\s*=\s*(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)


@dataclass(frozen=True)
class TraceStep:
    role: str
    file: str
    line: int
    symbol: str
    detail: str = ""


def dedupe_finding_dicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str, str, int], int] = {}
    out: list[dict[str, Any]] = []
    for item in items:
        key = (
            str(item.get("gate", "")),
            str(item.get("rule_id", "")),
            str(item.get("file", "")),
            int(item.get("line", 0) or 0),
        )
        prev_idx = by_key.get(key)
        if prev_idx is None:
            by_key[key] = len(out)
            out.append(item)
            continue
        prev = out[prev_idx]
        if not prev.get("trace") and item.get("trace"):
            out[prev_idx] = item
    return out


def finding_fingerprint(rule_id: str, file: str, detail: str) -> str:
    norm_file = file.strip().replace("\\", "/")
    while norm_file.startswith("./"):
        norm_file = norm_file[2:]
    raw = f"{rule_id}|{norm_file}|{detail.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def load_baseline(path: Path, expected_root: str | None = None) -> dict[str, int]:
    if not path.is_file():
        raise FileNotFoundError(f"Baseline file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Invalid baseline JSON in {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("fingerprints"), list):
        raise ValueError("Baseline JSON must be an object with a 'fingerprints' list")
    if expected_root is not None and data.get("root") and data.get("root") != expected_root:
        raise ValueError(
            f"Baseline root mismatch: expected '{expected_root}', got '{data.get('root')}'"
        )
    fp_set = {str(fp) for fp in data["fingerprints"] if isinstance(fp, str)}
    raw_counts = data.get("counts")
    if isinstance(raw_counts, dict):
        parsed_counts: dict[str, int] = {}
        for k, v in raw_counts.items():
            if not isinstance(k, str) or isinstance(v, bool):
                raise ValueError("Baseline counts must map string fingerprints to positive ints")
            if isinstance(v, float) and not math.isfinite(v):
                raise ValueError(f"Baseline count for '{k}' must be finite")
            try:
                iv = int(v)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f"Baseline count for '{k}' must be an integer, got {type(v).__name__}"
                ) from exc
            if iv <= 0 or iv > 100 or k not in fp_set:
                raise ValueError(f"Invalid baseline count or unindexed fingerprint '{k}'")
            parsed_counts[k] = iv
        return parsed_counts
    return {str(fp): 1 for fp in data["fingerprints"] if isinstance(fp, str)}


def write_baseline(path: Path, findings: Sequence[Any], root_id: str = "") -> int:
    counts: dict[str, int] = {}
    items: dict[str, dict[str, Any]] = {}
    for f in findings:
        fp = finding_fingerprint(f.rule_id, f.file, f.detail)
        counts[fp] = counts.get(fp, 0) + 1
        if fp not in items:
            items[fp] = {
                "fingerprint": fp,
                "rule_id": f.rule_id,
                "file": f.file,
                "detail": f.detail,
                "count": 1,
            }
        else:
            items[fp]["count"] = counts[fp]
    payload = {
        "version": 2,
        "root": root_id,
        "count": len(findings),
        "fingerprints": sorted(counts.keys()),
        "counts": {k: counts[k] for k in sorted(counts.keys())},
        "items": [items[k] for k in sorted(items.keys())],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return len(findings)


def filter_baseline(
    findings: Sequence[T], baseline_counts: dict[str, int] | set[str]
) -> tuple[list[T], int]:
    remaining = (
        {fp: 1 for fp in baseline_counts}
        if isinstance(baseline_counts, set)
        else dict(baseline_counts)
    )
    kept: list[T] = []
    suppressed = 0
    for f in findings:
        fp = finding_fingerprint(f.rule_id, f.file, f.detail)
        quota = remaining.get(fp, 0)
        if quota > 0:
            remaining[fp] = quota - 1
            suppressed += 1
        else:
            kept.append(f)
    return kept, suppressed


def load_repo_config(root: Path) -> dict[str, Any]:
    cfg_path = root / ".dev-skills.json"
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


_NON_PROD_DIRS = frozenset({
    "examples", "example", "benches", "bench", "playground", "playgrounds", "fixtures", "fixture",
})


def is_non_prod_path(rel_path: Path) -> bool:
    return any(part.lower() in _NON_PROD_DIRS for part in rel_path.parts[:-1])


def detect_repo_context(root: Path) -> dict[str, Any]:
    languages: list[str] = []
    test_frameworks: list[str] = []
    doc_engine = "markdown"
    if (root / "pyproject.toml").is_file() or (root / "setup.py").is_file():
        languages.append("python")
        py_txt = ""
        if (root / "pyproject.toml").is_file():
            py_txt = (root / "pyproject.toml").read_text(encoding="utf-8", errors="replace").lower()
        if (
            "pytest" in py_txt
            or (root / "pytest.ini").is_file()
            or (root / "conftest.py").is_file()
        ):
            test_frameworks.append("pytest")
    if (root / "package.json").is_file():
        languages.append("js_ts")
        pkg_txt = (root / "package.json").read_text(encoding="utf-8", errors="replace").lower()
        for fw in ("vitest", "jest", "playwright", "mocha"):
            if f'"{fw}"' in pkg_txt:
                test_frameworks.append(fw)
    if (root / "go.mod").is_file():
        languages.append("go")
        test_frameworks.append("go_test")
    if (root / "Cargo.toml").is_file():
        languages.append("rust")
        test_frameworks.append("cargo_test")
    if (root / "mkdocs.yml").is_file() or (root / "mkdocs.yaml").is_file():
        doc_engine = "mkdocs"
    elif (root / "docs" / "conf.py").is_file() or (root / "conf.py").is_file():
        doc_engine = "sphinx"
    return {
        "languages": languages,
        "test_frameworks": test_frameworks,
        "doc_engine": doc_engine,
        "has_examples_dir": any((root / d).is_dir() for d in ("examples", "example", "playground")),
    }


def is_line_suppressed(lines: Sequence[str], line_no: int, rule_id: str) -> bool:
    if not lines:
        return False
    check_indices: list[int] = []
    if 1 <= line_no <= len(lines):
        check_indices.append(line_no - 1)
    if 2 <= line_no <= len(lines):
        check_indices.append(line_no - 2)
    target_rule = rule_id.upper()
    comment_re = re.compile(r"(?:#|//|/\*|<!--).*$".strip())
    today = date.today()
    for idx in check_indices:
        cm = comment_re.search(lines[idx])
        if not cm:
            continue
        comment_txt = cm.group(0)
        exp_m = _GATE_EXPIRES_RE.search(comment_txt)
        if exp_m:
            try:
                if date.fromisoformat(exp_m.group(1)) < today:
                    continue
            except ValueError:
                pass
        for match in GATE_IGNORE_RE.finditer(comment_txt):
            tokens = [t.strip().upper() for t in re.split(r"[\s,]+", match.group(1)) if t.strip()]
            if target_rule in tokens:
                return True
    return False


def filter_suppressed_findings(
    findings: Sequence[T],
    root: Path,
    is_single_file: bool = False,
    no_suppress: bool = False,
) -> tuple[list[T], int]:
    if no_suppress:
        return list(findings), 0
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
        item_code = getattr(f, "rule_id", None) or getattr(f, "code", "")
        if is_line_suppressed(cache[file_key], f.line, item_code):
            suppressed += 1
        else:
            kept.append(f)
    return kept, suppressed


GENERATED_FILE_SUFFIXES = (
    ".gen.ts",
    ".gen.tsx",
    ".gen.js",
    ".generated.ts",
    ".generated.js",
    "_pb2.py",
    "_pb2_grpc.py",
)
_GENERATED_HEADER_RE = re.compile(
    r"@generated|Code generated by|DO NOT EDIT|auto-?generated|automatically generated",
    re.IGNORECASE,
)
_GENERATED_SOURCE_TEXT_RE = re.compile(
    r"(?:code generated\b[^\n]*do not edit|@generated\b|"
    r"(?:auto-?|automatically )generated\b[^\n]*do not edit)",
    re.IGNORECASE,
)
_PEP758_EXCEPT_RE = re.compile(
    r"^([ \t]*except\s+)([^\n:(]+,\s*[^\n:(]+?)(\s*(?:as\s+[A-Za-z_]\w*)?\s*:)",
    re.MULTILINE,
)


def is_generated_source_text(text: str) -> bool:
    return bool(_GENERATED_SOURCE_TEXT_RE.search(text[:512]))


def is_generated_file(path: Path) -> bool:
    if not path.name.lower().endswith(GENERATED_FILE_SUFFIXES) or not path.is_file():
        return False
    try:
        head = path.read_bytes()[:512].decode("utf-8", errors="ignore")
    except OSError:
        return False
    return _GENERATED_HEADER_RE.search(head) is not None


def parse_python_ast(source: str, filename: str = "<unknown>") -> ast.Module:
    try:
        return ast.parse(source, filename=filename)
    except SyntaxError as exc:
        if "multiple exception types must be parenthesized" in (exc.msg or ""):
            normalized = _PEP758_EXCEPT_RE.sub(r"\1(\2)\3", source)
            if normalized != source:
                try:
                    return ast.parse(normalized, filename=filename)
                except SyntaxError as second:
                    raise second from exc
        raise


def _norm_exclude_prefix(raw: str) -> str:
    s = raw.strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s.strip("/")


_COMMON_SKIP_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", "node_modules"})
_ALWAYS_SKIP_DIR_NAMES = frozenset({"site-packages", "vendor"})


def _is_skipped_dir_part(part: str, skip_dirs: set[str] | frozenset[str]) -> bool:
    return (
        part in skip_dirs
        or part in _ALWAYS_SKIP_DIR_NAMES
        or part.startswith(("dist-", ".venv-", ".venv_", "venv-", "venv_"))
    )


@dataclass
class ScanContext:
    root: Path
    norm_excludes: tuple[str, ...]
    _base_files: list[tuple[Path, tuple[str, ...]]] | None = None
    text_cache: dict[Path, tuple[str | None, str | None]] = field(default_factory=dict)
    ast_cache: dict[Path, ast.Module] = field(default_factory=dict)
    repo_indexes: dict[tuple[Any, ...], Any] = field(default_factory=dict)

    def files_for(self, skip_dirs: set[str] | frozenset[str]) -> list[Path]:
        if self._base_files is None:
            raw = _walk_files_pruned_uncached(self.root, _COMMON_SKIP_DIRS, self.norm_excludes)
            self._base_files = []
            for fp in raw:
                try:
                    parts = fp.relative_to(self.root).parts[:-1]
                except ValueError:
                    parts = ()
                self._base_files.append((fp, parts))
        extra_skip = skip_dirs - _COMMON_SKIP_DIRS
        if not extra_skip:
            return [fp for fp, _ in self._base_files]
        return [
            fp
            for fp, parts in self._base_files
            if not any(pt in extra_skip for pt in parts)
        ]


_ACTIVE_SCAN_CTX: ContextVar[ScanContext | None] = ContextVar(
    "dev_skills_active_scan_ctx", default=None
)


def get_active_scan_context() -> ScanContext | None:
    return _ACTIVE_SCAN_CTX.get()


@contextmanager
def scan_context(root: Path, exclude_paths: Sequence[str] = ()) -> Iterator[ScanContext | None]:
    if os.environ.get("DEV_SKILLS_NO_CTX") == "1" or root.is_file():
        yield None
        return
    norm_ex = tuple(
        ex
        for p in exclude_paths
        if isinstance(p, str) and (ex := _norm_exclude_prefix(p))
    )
    ctx = ScanContext(root=root.resolve(), norm_excludes=norm_ex)
    tok = _ACTIVE_SCAN_CTX.set(ctx)
    try:
        yield ctx
    finally:
        _ACTIVE_SCAN_CTX.reset(tok)


def walk_files_pruned(
    root: Path,
    skip_dirs: set[str] | frozenset[str],
    exclude_paths: Sequence[str] = (),
) -> list[Path]:
    norm_excludes = tuple(
        ex
        for p in exclude_paths
        if isinstance(p, str) and (ex := _norm_exclude_prefix(p))
    )
    ctx = _ACTIVE_SCAN_CTX.get()
    if (
        ctx is not None
        and norm_excludes == ctx.norm_excludes
        and _COMMON_SKIP_DIRS.issubset(skip_dirs)
        and root.resolve() == ctx.root
    ):
        return ctx.files_for(skip_dirs)
    return _walk_files_pruned_uncached(root, skip_dirs, norm_excludes)


def _walk_files_pruned_uncached(
    root: Path,
    skip_dirs: set[str] | frozenset[str],
    norm_excludes: tuple[str, ...],
) -> list[Path]:
    out: list[Path] = []
    try:
        is_git_root = (root / ".git").exists()
        has_git_ancestor = is_git_root or bool(os.environ.get("GIT_DIR")) or any(
            (p / ".git").exists() for p in root.parents
        )
        use_git = is_git_root
        if not use_git and has_git_ancestor:
            top = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if top.returncode == 0 and top.stdout.strip() == "true":
                ign = subprocess.run(
                    ["git", "-C", str(root), "check-ignore", "-q", "."],
                    capture_output=True,
                    timeout=2,
                )
                use_git = ign.returncode == 1
        if use_git:
            ls = subprocess.run(
                [
                    "git", "-C", str(root), "ls-files", "-z",
                    "--cached", "--others", "--exclude-standard", "--", ".",
                ],
                capture_output=True,
                timeout=5,
            )
            if ls.returncode == 0:
                root_str = str(root)
                isfile = os.path.isfile
                join = os.path.join
                for raw in ls.stdout.split(b"\x00"):
                    if not raw:
                        continue
                    rel = raw.decode("utf-8", errors="replace").replace("\\", "/")
                    parts = rel.split("/")
                    if any(_is_skipped_dir_part(pt, skip_dirs) for pt in parts[:-1]):
                        continue
                    if parts[-1].endswith((".min.js", ".min.css")):
                        continue
                    if norm_excludes and any(
                        rel == ex or rel.startswith(ex + "/") for ex in norm_excludes
                    ):
                        continue
                    if isfile(join(root_str, rel)):
                        out.append(root / rel)
                return sorted(out)
    except (OSError, subprocess.SubprocessError):
        pass
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        dp = Path(dirpath)
        rel_dir = "" if dp == root else dp.relative_to(root).as_posix()
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if (
                _is_skipped_dir_part(d, skip_dirs)
                or (dp / d / "CACHEDIR.TAG").is_file()
                or (dp / d / "pyvenv.cfg").is_file()
            ):
                continue
            if norm_excludes:
                sub_rel = f"{rel_dir}/{d}" if rel_dir else d
                if any(sub_rel == ex or sub_rel.startswith(ex + "/") for ex in norm_excludes):
                    continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for fn in sorted(filenames):
            if fn.endswith((".min.js", ".min.css")):
                continue
            if norm_excludes:
                file_rel = f"{rel_dir}/{fn}" if rel_dir else fn
                if any(file_rel == ex or file_rel.startswith(ex + "/") for ex in norm_excludes):
                    continue
            out.append(dp / fn)
    return out


DEFAULT_MAX_SOURCE_BYTES = 2_000_000


def read_source_safely(
    path: Path, max_bytes: int = DEFAULT_MAX_SOURCE_BYTES
) -> tuple[str | None, str | None]:
    ctx = _ACTIVE_SCAN_CTX.get() if max_bytes == DEFAULT_MAX_SOURCE_BYTES else None
    if ctx is not None:
        cached = ctx.text_cache.get(path)
        if cached is not None:
            return cached
    try:
        size = path.stat().st_size
    except OSError as exc:
        res: tuple[str | None, str | None] = (None, f"read_error:{exc}")
        if ctx is not None:
            ctx.text_cache[path] = res
        return res
    if size > max_bytes:
        res = (None, f"file_too_large:{size}>{max_bytes}")
        if ctx is not None:
            ctx.text_cache[path] = res
        return res
    try:
        res = (path.read_text(encoding="utf-8-sig"), None)
    except UnicodeDecodeError as exc:
        res = (None, f"decode_error:{exc}")
    except OSError as exc:
        res = (None, f"read_error:{exc}")
    if ctx is not None:
        ctx.text_cache[path] = res
    return res


def parse_python_ast_cached(path: Path, source: str) -> ast.Module:
    ctx = _ACTIVE_SCAN_CTX.get()
    if ctx is not None:
        cached = ctx.ast_cache.get(path)
        if cached is not None:
            return cached
    tree = parse_python_ast(source, filename=str(path))
    if ctx is not None:
        ctx.ast_cache[path] = tree
    return tree


def load_locale(script_file: str | Path, lang: str) -> dict[str, str]:
    locales_dir = Path(script_file).resolve().parent.parent / "locales"
    target = locales_dir / f"{lang}.json"
    if not target.is_file():
        target = locales_dir / "en.json"
    if not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    msgs = data.get("messages") if isinstance(data, dict) else None
    return {str(k): str(v) for k, v in msgs.items()} if isinstance(msgs, dict) else {}


def _format_sarif_warning(item: Any) -> tuple[str, str]:
    if isinstance(item, dict):
        rid = str(item.get("rule_id") or "DELIVER_GATE_WARNING")
        msg = str(item.get("message") or item.get("detail") or rid)
        detail = str(item.get("detail") or "")
        text = f"{msg} ({detail})" if detail and detail != msg else msg
        return rid, text
    return "DELIVER_GATE_WARNING", str(item)


def findings_to_sarif(
    findings: Sequence[Any],
    *,
    tool_name: str = "dev-skills",
    status: str = "UNKNOWN",
    skipped_engines: Sequence[str] = (),
    warnings: Sequence[Any] = (),
) -> dict[str, Any]:
    rules_map: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    sev_map = {
        "ERROR": "error",
        "HIGH": "error",
        "CRITICAL": "error",
        "WARNING": "warning",
        "MEDIUM": "warning",
        "INFO": "note",
        "LOW": "note",
    }
    for item in findings:
        rid = str(
            (item.get("rule_id") if isinstance(item, dict) else getattr(item, "rule_id", None))
            or "DEV_SKILLS_GATE"
        )
        sev = str(
            (item.get("severity") if isinstance(item, dict) else getattr(item, "severity", None))
            or "ERROR"
        ).upper()
        level = sev_map.get(sev, "warning")
        msg = item.get("message") if isinstance(item, dict) else getattr(item, "message", None)
        detail = item.get("detail") if isinstance(item, dict) else getattr(item, "detail", None)
        msg_text = str(msg or detail or rid)
        if detail and msg:
            msg_text = f"{msg} ({detail})"
        if rid not in rules_map:
            sec_sev = "8.0" if level == "error" else ("5.0" if level == "warning" else "2.0")
            rules_map[rid] = {
                "id": rid,
                "name": rid,
                "shortDescription": {"text": str(msg or rid)},
                "helpUri": f"https://github.com/1y4w1s/dev-skills/blob/main/docs/rules.md#{rid.lower()}",
                "properties": {"security-severity": sec_sev},
            }
        uri = str(
            (item.get("file") if isinstance(item, dict) else getattr(item, "file", None)) or "."
        )
        raw_line = item.get("line") if isinstance(item, dict) else getattr(item, "line", None)
        line = max(1, int(raw_line or 1))
        fp_hash = finding_fingerprint(rid, uri, str(detail or ""))
        results.append(
            {
                "ruleId": rid,
                "level": level,
                "message": {"text": msg_text},
                "partialFingerprints": {"primaryLocationLineHash": fp_hash},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri, "uriBaseId": "%SRCROOT%"},
                            "region": {"startLine": line},
                        }
                    }
                ],
            }
        )
    skipped = [str(e) for e in skipped_engines if e]
    warn_items = [_format_sarif_warning(w) for w in warnings if w]
    notifications: list[dict[str, Any]] = []
    if skipped:
        notifications.append(
            {
                "descriptor": {"id": "L3B_ENGINE_SKIPPED"},
                "level": "warning",
                "message": {
                    "text": "PARTIAL_PASS: skipped missing runtime engine(s): " + ", ".join(skipped)
                },
            }
        )
    for w_id, w_text in warn_items:
        notifications.append(
            {
                "descriptor": {"id": w_id},
                "level": "warning",
                "message": {"text": w_text},
            }
        )
    inv_props: dict[str, Any] = {"status": status, "skippedEngines": skipped}
    if warn_items:
        inv_props["warnings"] = [w_text for _, w_text in warn_items]
    invocations: list[dict[str, Any]] = [
        {
            "executionSuccessful": True,
            "properties": inv_props,
        }
    ]
    if notifications:
        invocations[0]["toolConfigurationNotifications"] = notifications
    return {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/main/sarif-2.1/schema/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": tool_name,
                        "informationUri": "https://github.com/1y4w1s/dev-skills",
                        "rules": [rules_map[k] for k in sorted(rules_map)],
                    }
                },
                "invocations": invocations,
                "results": results,
            }
        ],
    }


def build_standard_gate_parser(
    prog: str,
    description: str,
    check_help: str = "Scan target for gate invariants.",
    *,
    extra_args_fn: Any = None,
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=prog, description=description)
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help=check_help)
    chk.add_argument("target", nargs="?", default=".", help="File or directory to scan.")
    chk.add_argument("--lang", default="zh-CN", help="Locale pack name in locales/.")
    chk.add_argument("--strict-unknown", action="store_true", help="Exit 1 on UNKNOWN.")
    chk.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    chk.add_argument("--exclude", action="append", default=[], help="Relative prefix to exclude.")
    chk.add_argument("--no-suppress", action="store_true", help="Ignore gate-ignore comments.")
    chk.add_argument("--baseline", type=Path, default=None, help="Baseline JSON path.")
    chk.add_argument("--write-baseline", type=Path, default=None, help="Write baseline JSON.")
    if extra_args_fn is not None:
        extra_args_fn(chk)
    sub.add_parser("self-test", help="Run embedded negative/positive self-tests.")
    return parser


def run_standard_gate_main(
    gate_label: str,
    parser: argparse.ArgumentParser,
    check_fn: Any,
    self_test_fn: Any,
    argv: list[str] | None = None,
    *,
    extra_check_kwargs_fn: Any = None,
) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parser.parse_args(argv)
    if args.command == "self-test":
        return int(self_test_fn())
    if args.command != "check":
        return 2
    kwargs: dict[str, Any] = {
        "lang": args.lang,
        "exclude_paths": args.exclude,
        "baseline_path": args.baseline,
        "no_suppress": args.no_suppress,
    }
    if extra_check_kwargs_fn is not None:
        kwargs.update(extra_check_kwargs_fn(args))
    try:
        report = check_fn(Path(args.target), **kwargs)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    if args.write_baseline is not None:
        if report.status == "ERROR":
            for u in report.unknowns:
                print(f"[ERROR] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
            return 2
        if report.status == "UNKNOWN":
            for u in report.unknowns:
                print(f"[UNKNOWN] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
            return 1
        written = write_baseline(
            args.write_baseline, report.findings, root_id=Path(args.target).resolve().name
        )
        print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
        return 0
    eff_pass = False if (report.status == "UNKNOWN" and args.strict_unknown) else report.passed
    payload: dict[str, Any] = {
        "status": report.status,
        "passed": eff_pass,
        "scanned_files": report.scanned_files,
        "count": len(report.findings),
        "unknown_count": len(report.unknowns),
        "findings": [asdict(f) for f in report.findings],
        "unknowns": [asdict(u) for u in report.unknowns],
    }
    if hasattr(report, "warnings"):
        payload["warning_count"] = len(report.warnings)
        payload["warnings"] = [asdict(w) for w in report.warnings]
    if hasattr(report, "blind_spots") and report.blind_spots:
        payload["blind_spots"] = list(report.blind_spots)
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.format == "sarif":
        sarif = findings_to_sarif(
            report.findings,
            tool_name=f"dev-skills-{gate_label}",
            status=report.status,
        )
        print(json.dumps(sarif, ensure_ascii=False, indent=2))
    elif report.status == "PASS":
        print(f"[PASS] {gate_label} gate clean ({args.lang}, {report.scanned_files} file(s))")
        for note in getattr(report, "blind_spots", ()):
            print(f"[NOTE] Blind spot: {note}")
    else:
        for f in report.findings:
            print(f"[FAIL] {f.rule_id} {f.file}:{f.line} - {f.message} ({f.detail})")
        for u in report.unknowns:
            tag = "ERROR" if report.status == "ERROR" else "UNKNOWN"
            print(f"[{tag}] {u.code} {u.file}:{u.line} - {u.detail}")
        if report.findings:
            print(f"Total findings: {len(report.findings)}")
        for note in getattr(report, "blind_spots", ()):
            print(f"[NOTE] Blind spot: {note}")
    if report.status == "ERROR":
        return 2
    if report.status == "FAIL" or (report.status == "UNKNOWN" and args.strict_unknown):
        return 1
    return 0


def scan_expiring_ignores(root: Path, *, within_days: int = 14) -> dict[str, Any]:
    skip = {
        ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build",
        ".next", "target", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".turbo", "coverage",
    }
    today = date.today()
    expired: list[dict[str, Any]] = []
    expiring_soon: list[dict[str, Any]] = []
    files = [root] if root.is_file() else walk_files_pruned(root, skip)
    for fp in files:
        if fp.suffix.lower() not in {
            ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".go", ".sql", ".md",
        }:
            continue
        try:
            lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        rel = fp.name if root.is_file() else fp.relative_to(root).as_posix()
        for idx, line in enumerate(lines, start=1):
            s = line.lstrip()
            if not s.startswith(("#", "//", "/*", "--", "<!--")) or not GATE_IGNORE_RE.search(s):
                continue
            em = _GATE_EXPIRES_RE.search(line)
            if not em:
                continue
            try:
                exp_d = date.fromisoformat(em.group(1))
            except ValueError:
                continue
            delta = (exp_d - today).days
            rec = {"file": rel, "line": idx, "expires": em.group(1), "days_left": delta}
            if delta < 0:
                expired.append(rec)
            elif delta <= within_days:
                expiring_soon.append(rec)
    return {"expired": expired, "expiring_soon": expiring_soon, "within_days": within_days}


def check_baseline_ratchet(old_path: Path, new_path: Path) -> tuple[bool, list[str]]:
    old_bl = load_baseline(old_path)
    new_bl = load_baseline(new_path)
    added = sorted(set(new_bl) - set(old_bl))
    increased = sorted(fp for fp in (set(new_bl) & set(old_bl)) if new_bl[fp] > old_bl[fp])
    violations: list[str] = []
    if added:
        violations.append(f"new baseline fingerprints added: {len(added)}")
    if increased:
        violations.append(f"baseline fingerprint quotas increased: {len(increased)}")
    return len(violations) == 0, violations


GATE_RESULT_CACHE_SCHEMA = 1
GATE_RESULT_CACHE_TTL_SECONDS = 7 * 24 * 3600


def gate_code_fingerprint(module_paths: Sequence[Path]) -> str:
    parts: list[str] = []
    for p in module_paths:
        try:
            st = p.stat()
            parts.append(f"{p.name}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append(f"{p.name}:missing")
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8", errors="surrogateescape")).hexdigest()[:16]


def stable_context_digest(parts: Sequence[Any]) -> str:
    raw = json.dumps(parts, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _serialize_gate_finding(item: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "rule_id": item.rule_id,
        "severity": item.severity,
        "file": item.file,
        "line": item.line,
        "message": item.message,
        "detail": item.detail,
    }
    trace = getattr(item, "trace", ())
    if trace:
        out["trace"] = [
            {
                "role": t.role,
                "file": t.file,
                "line": t.line,
                "symbol": t.symbol,
                "detail": t.detail,
            }
            for t in trace
        ]
    return out


def _deserialize_gate_finding(raw: dict[str, Any], finding_cls: Any) -> Any:
    fields = getattr(finding_cls, "__dataclass_fields__", {})
    if "trace" in fields:
        raw_trace = raw.get("trace") or []
        trace = tuple(
            TraceStep(
                role=str(t["role"]),
                file=str(t["file"]),
                line=int(t["line"]),
                symbol=str(t["symbol"]),
                detail=str(t.get("detail", "")),
            )
            for t in raw_trace
        )
        return finding_cls(
            str(raw["rule_id"]),
            str(raw["severity"]),
            str(raw["file"]),
            int(raw["line"]),
            str(raw["message"]),
            str(raw["detail"]),
            trace,
        )
    return finding_cls(
        str(raw["rule_id"]),
        str(raw["severity"]),
        str(raw["file"]),
        int(raw["line"]),
        str(raw["message"]),
        str(raw["detail"]),
    )


class GateResultCache:
    def __init__(
        self, gate_name: str, root: Path, code_fp: str, *, enabled: bool = True
    ) -> None:
        self.enabled = bool(enabled) and os.environ.get("DEV_SKILLS_NO_CACHE") != "1"
        self.gate_name = gate_name
        self.root_str = str(root.resolve())
        self.code_fp = code_fp
        self.entries: dict[str, dict[str, Any]] = {}
        self.dirty = False
        self.path: Path | None = None
        if not self.enabled:
            return
        root_key = hashlib.sha256(
            self.root_str.encode("utf-8", errors="surrogateescape")
        ).hexdigest()[:12]
        self.path = (
            Path(tempfile.gettempdir())
            / "dev_skills_cache"
            / f"dev_skills_gate_{gate_name}_{root_key}.json"
        )
        self._load()

    def _load(self) -> None:
        if self.path is None or not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        if data.get("schema") != GATE_RESULT_CACHE_SCHEMA:
            return
        if data.get("code_fp") != self.code_fp or data.get("root") != self.root_str:
            return
        saved_at = data.get("saved_at")
        if not isinstance(saved_at, (int, float)):
            return
        if time.time() - float(saved_at) > GATE_RESULT_CACHE_TTL_SECONDS:
            return
        raw_entries = data.get("entries")
        if isinstance(raw_entries, dict):
            self.entries = raw_entries

    def get(
        self,
        rel: str,
        file_path: Path,
        ctx_digest: str,
        finding_cls: Any,
        unknown_cls: Any,
    ) -> tuple[list[Any], list[Any]] | None:
        if not self.enabled:
            return None
        entry = self.entries.get(rel)
        if not isinstance(entry, dict):
            return None
        try:
            st = file_path.stat()
        except OSError:
            return None
        if (
            entry.get("mtime_ns") != st.st_mtime_ns
            or entry.get("size") != st.st_size
            or entry.get("ctx") != ctx_digest
        ):
            return None
        try:
            findings = [
                _deserialize_gate_finding(item, finding_cls)
                for item in entry.get("findings", ())
            ]
            unknowns = [
                unknown_cls(
                    str(u["code"]),
                    str(u["file"]),
                    int(u["line"]),
                    str(u["detail"]),
                )
                for u in entry.get("unknowns", ())
            ]
        except (KeyError, TypeError, ValueError):
            return None
        return findings, unknowns

    def put(
        self,
        rel: str,
        file_path: Path,
        ctx_digest: str,
        findings: Sequence[Any],
        unknowns: Sequence[Any],
    ) -> None:
        if not self.enabled:
            return
        try:
            st = file_path.stat()
        except OSError:
            return
        self.entries[rel] = {
            "mtime_ns": st.st_mtime_ns,
            "size": st.st_size,
            "ctx": ctx_digest,
            "findings": [_serialize_gate_finding(f) for f in findings],
            "unknowns": [
                {
                    "code": u.code,
                    "file": u.file,
                    "line": u.line,
                    "detail": u.detail,
                }
                for u in unknowns
            ],
        }
        self.dirty = True

    def prune(self, active_rels: set[str]) -> None:
        if not self.enabled or not self.entries:
            return
        stale = [k for k in self.entries if k not in active_rels]
        if stale:
            for k in stale:
                self.entries.pop(k, None)
            self.dirty = True

    def save(self) -> None:
        if not self.enabled or not self.dirty or self.path is None:
            return
        payload = {
            "schema": GATE_RESULT_CACHE_SCHEMA,
            "gate": self.gate_name,
            "root": self.root_str,
            "code_fp": self.code_fp,
            "saved_at": time.time(),
            "entries": self.entries,
        }
        tmp: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.{time.time_ns()}.tmp")
            encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
            tmp.write_text(encoded, encoding="utf-8")
            os.replace(tmp, self.path)
            self.dirty = False
        except OSError:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
