from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict
from html.parser import HTMLParser
from pathlib import Path

import gate_common
from ui_constants import (  # noqa: F401
    OVERFLOW_GUARD_TW,
    SKIP_DIRS,
    UI_EXTENSIONS,
    UI_RULE_IDS,
    CssBlock,
    UiCheckReport,
    UiFinding,
    load_locale_messages,
)
from ui_css_scanner import (  # noqa: F401
    _check_css_text,
    _collect_scroll_wrapper_classes,
    _eval_const_expr,
    _iter_css_blocks,
    _split_tw_variants,
    strip_css_comments,
)
from ui_markup_scanner import (  # noqa: F401
    VOID_TAGS,
    _check_jsx_file,
    _check_script_ui_lines,
    _check_template_html,
    _check_vue_file,
    _extract_jsx_tags,
    _extract_vue_templates,
    _TemplateCollector,
)


def _collect_css_vars(files: list[Path]) -> dict[str, str]:
    css_vars: dict[str, str] = {}
    for p in files:
        suffix = p.suffix.lower()
        text, _ = _read_text_safely(p)
        if text is None:
            continue
        blocks = []
        if suffix in (".css", ".scss"):
            blocks = list(_iter_css_blocks(text, 1))
        elif suffix in (".html", ".htm"):
            col = _TemplateCollector(base_line=1)
            col.feed(text)
            for s_line, body in col.style_blocks:
                blocks.extend(_iter_css_blocks(body, s_line))
        elif suffix == ".vue":
            for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", text, re.DOTALL | re.IGNORECASE):
                blocks.extend(_iter_css_blocks(m.group(1), 1))
        for blk in blocks:
            for _b_ln, b_prop, b_val in blk.decls:
                if b_prop.startswith("--") and b_val.strip():
                    css_vars[b_prop.lower()] = b_val.strip().lower()
    return css_vars


def _collect_dir_context(files: list[Path]) -> tuple[set[str], set[str]]:
    scroll_wrappers: set[str] = set()
    for p in files:
        suffix = p.suffix.lower()
        text, _ = _read_text_safely(p)
        if text is None:
            continue
        if suffix in (".css", ".scss"):
            scroll_wrappers |= _collect_scroll_wrapper_classes(_iter_css_blocks(text, 1))
        elif suffix in (".html", ".htm"):
            col = _TemplateCollector(base_line=1)
            col.feed(text)
            for s_line, body in col.style_blocks:
                scroll_wrappers |= _collect_scroll_wrapper_classes(_iter_css_blocks(body, s_line))
        elif suffix == ".vue":
            for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", text, re.DOTALL | re.IGNORECASE):
                scroll_wrappers |= _collect_scroll_wrapper_classes(_iter_css_blocks(m.group(1), 1))

    class_wrap_states: dict[str, list[bool]] = {}
    for p in files:
        suffix = p.suffix.lower()
        text, _ = _read_text_safely(p)
        if text is None:
            continue
        if suffix in (".html", ".htm"):
            col = _TemplateCollector(base_line=1, scroll_wrapper_classes=scroll_wrappers)
            col.feed(text)
            for cls, states in col.class_wrap_states.items():
                class_wrap_states.setdefault(cls, []).extend(states)
            if re.search(
                r"(?:overflow-x-auto|overflow-auto|overflow-x-scroll)[^>]*>[\s\S]{0,400}<table\b",
                text,
                re.I,
            ):
                scroll_wrappers.add("__table_scroll__")
        elif suffix == ".vue":
            for _bl, tpl in _extract_vue_templates(text):
                col = _TemplateCollector(base_line=1, scroll_wrapper_classes=scroll_wrappers)
                col.feed(tpl)
                for cls, states in col.class_wrap_states.items():
                    class_wrap_states.setdefault(cls, []).extend(states)
                if re.search(
                    r"(?:overflow-x-auto|overflow-auto|overflow-x-scroll)[^>]*>[\s\S]{0,400}<table\b",
                    tpl,
                    re.I,
                ):
                    scroll_wrappers.add("__table_scroll__")
        elif suffix in (".tsx", ".jsx"):
            stack: list[tuple[str, bool]] = []
            for tag, attrs, _ln, is_close, self_closing, _spread in _extract_jsx_tags(text):
                if is_close:
                    for idx in range(len(stack) - 1, -1, -1):
                        if stack[idx][0] == tag:
                            del stack[idx:]
                            break
                    continue
                anc = any(g for _, g in stack)
                if anc and tag.lower() == "table":
                    scroll_wrappers.add("__table_scroll__")
                cls_val = attrs.get("classname") or attrs.get("class")
                toks = cls_val.split() if cls_val and cls_val != "{expr}" else []
                for c in toks:
                    class_wrap_states.setdefault(c, []).append(anc)
                base_toks = {t.split(":")[-1].strip("!") for t in toks}
                is_w = bool(base_toks & (OVERFLOW_GUARD_TW | scroll_wrappers))
                if is_w:
                    for c in base_toks:
                        if c not in OVERFLOW_GUARD_TW:
                            scroll_wrappers.add(c)
                if not self_closing and tag not in VOID_TAGS:
                    stack.append((tag, is_w))

    wrapped = {cls for cls, states in class_wrap_states.items() if states and all(states)}
    return scroll_wrappers, wrapped



def _check_file_full(
    file_path: Path,
    rel_file: str,
    messages: dict[str, str],
    wrapped_classes: set[str] | None = None,
    extra_scroll_wrappers: set[str] | None = None,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    suffix = file_path.suffix.lower()
    text, err = _read_text_safely(file_path)
    if text is None:
        return [], [
            UiFinding(
                "UI_DECODE_ERROR",
                "unknown",
                rel_file,
                1,
                messages["UI_DECODE_ERROR"],
                err or "decode error",
            )
        ]
    if suffix in (".css", ".scss"):
        return _check_css_text(
            text,
            rel_file,
            1,
            messages,
            wrapped_classes=wrapped_classes,
            extra_scroll_wrappers=extra_scroll_wrappers,
            defined_css_vars=defined_css_vars,
        )
    if suffix in (".html", ".htm"):
        f_h, u_h = _check_template_html(
            text,
            rel_file,
            1,
            messages,
            extra_scroll_wrappers,
            defined_css_vars=defined_css_vars,
        )
        f_s, u_s = _check_script_ui_lines(
            text, rel_file, messages, defined_css_vars=defined_css_vars
        )
        return [*f_h, *f_s], [*u_h, *u_s]
    if suffix in (".tsx", ".jsx"):
        return _check_jsx_file(
            text,
            rel_file,
            messages,
            extra_scroll_wrappers,
            defined_css_vars=defined_css_vars,
        )
    if suffix == ".vue":
        return _check_vue_file(
            text,
            rel_file,
            messages,
            extra_scroll_wrappers,
            defined_css_vars=defined_css_vars,
        )
    if suffix in (".ts", ".js", ".mjs", ".mts", ".cjs"):
        return _check_script_ui_lines(
            text,
            rel_file,
            messages,
            is_jsx=False,
            scan_class_strings=True,
            defined_css_vars=defined_css_vars,
        )
    return [], []


def check_file(
    file_path: Path,
    rel_file: str,
    messages: dict[str, str],
    wrapped_classes: set[str] | None = None,
    extra_scroll_wrappers: set[str] | None = None,
) -> list[UiFinding]:
    findings, _unknowns = _check_file_full(
        file_path,
        rel_file,
        messages,
        wrapped_classes=wrapped_classes,
        extra_scroll_wrappers=extra_scroll_wrappers,
    )
    return findings


DOCTRINE_CARD_RE = re.compile(r"(?:^|[\s._])(?:card|panel)(?:$|[\s.:,\[#>+~])", re.IGNORECASE)
DOCTRINE_KICKER_RE = re.compile(r"(?:^|[\s._])(?:kicker|eyebrow)(?:$|[\s.:,\[#>+~])", re.IGNORECASE)
DOCTRINE_HEADING_SEL_RE = re.compile(r"(?:^|[\s>+~,])h1(?:$|[\s.:\[#>+~,])", re.IGNORECASE)
DOCTRINE_NUM_PREFIX_RE = re.compile(r"^0\d\s*/\s*[^\d\s/]")
DOCTRINE_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF]")
TW_PUFFY_ROUNDED_RE = re.compile(r"^(?:rounded-(?:xl|2xl|3xl)|rounded-\[([^\]]+)\])$")


def _collect_doctrine_css(
    css_text: str,
    rel_file: str,
    base_line: int,
) -> list[UiFinding]:
    out: list[UiFinding] = []
    for block in _iter_css_blocks(css_text, base_line):
        sel = block.selector
        is_h1 = bool(DOCTRINE_HEADING_SEL_RE.search(sel))
        is_card = bool(DOCTRINE_CARD_RE.search(sel))
        is_kicker = bool(DOCTRINE_KICKER_RE.search(sel))
        for line_no, prop, val in block.decls:
            if is_h1 and prop == "font-size":
                px = _eval_const_expr(val, "px")
                if px is not None and px > 20.0:
                    out.append(
                        UiFinding(
                            "UI_DOCTRINE_HEADING_SIZE",
                            "doctrine",
                            rel_file,
                            line_no,
                            "Heading > 20px (OK Persuade/Read; 16-18px Operate)",
                            f"{sel} -> font-size: {val}",
                        )
                    )
            elif is_card and prop == "border-radius":
                px = _eval_const_expr(val, "px")
                if px is not None and px > 8.0:
                    out.append(
                        UiFinding(
                            "UI_DOCTRINE_PUFFY_RADIUS",
                            "doctrine",
                            rel_file,
                            line_no,
                            "Panel/card border-radius > 8px; crisp 6-8px preferred",
                            f"{sel} -> border-radius: {val}",
                        )
                    )
            elif is_kicker and prop == "text-transform" and "uppercase" in val.lower():
                out.append(
                    UiFinding(
                        "UI_DOCTRINE_UPPERCASE_KICKER",
                        "doctrine",
                        rel_file,
                        line_no,
                        "Uppercase kicker; drop decorative kickers",
                        f"{sel} -> text-transform: uppercase",
                    )
                )
    return out


class _DoctrineHtmlScanner(HTMLParser):
    def __init__(self, rel_file: str, base_line: int) -> None:
        super().__init__(convert_charrefs=True)
        self.rel_file = rel_file
        self.base_line = base_line
        self.warnings: list[UiFinding] = []
        self.style_blocks: list[tuple[int, str]] = []
        self._in_style = False
        self._style_start = 1
        self._style_chunks: list[str] = []
        self._heading_tag: str | None = None
        self._heading_line = 1
        self._heading_chunks: list[str] = []
        self._text_line = 1
        self._text_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line_no = self.base_line + self.getpos()[0] - 1
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls_val = attr_map.get("class", "")
        toks = cls_val.split()
        is_card = any(t.lower() in ("card", "panel") for t in toks)
        is_kicker = any(t.lower() in ("kicker", "eyebrow") for t in toks)
        for tok in toks:
            _, base_tok = _split_tw_variants(tok)
            if is_card:
                rm = TW_PUFFY_ROUNDED_RE.match(base_tok)
                if rm:
                    px = _eval_const_expr(rm.group(1), "px") if rm.group(1) else 12.0
                    if px is not None and px > 8.0:
                        self.warnings.append(
                            UiFinding(
                                "UI_DOCTRINE_PUFFY_RADIUS",
                                "doctrine",
                                self.rel_file,
                                line_no,
                                "Panel/card border-radius > 8px; crisp 6-8px preferred",
                                tok,
                            )
                        )
            if is_kicker and base_tok == "uppercase":
                self.warnings.append(
                    UiFinding(
                        "UI_DOCTRINE_UPPERCASE_KICKER",
                        "doctrine",
                        self.rel_file,
                        line_no,
                        "Uppercase kicker; drop decorative kickers",
                        tok,
                    )
                )
        if tag_l == "style":
            self._in_style = True
            self._style_start = line_no
            self._style_chunks = []
        elif tag_l in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading_tag = tag_l
            self._heading_line = line_no
            self._heading_chunks = []
        self._text_line = line_no
        self._text_chunks = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "style" and self._in_style:
            self.style_blocks.append((self._style_start, "".join(self._style_chunks)))
            self._in_style = False
            self._style_chunks = []
        elif self._heading_tag == tag_l:
            h_text = " ".join("".join(self._heading_chunks).split())
            if DOCTRINE_EMOJI_RE.search(h_text):
                self.warnings.append(
                    UiFinding(
                        "UI_DOCTRINE_HEADING_EMOJI",
                        "doctrine",
                        self.rel_file,
                        self._heading_line,
                        "Decorative emoji inside heading; remove per anti-slop.md",
                        f"<{tag_l}> {h_text[:40]}",
                    )
                )
            self._heading_tag = None
            self._heading_chunks = []
        text = " ".join("".join(self._text_chunks).split())
        if text and DOCTRINE_NUM_PREFIX_RE.match(text):
            self.warnings.append(
                UiFinding(
                    "UI_DOCTRINE_DECORATIVE_NUM_PREFIX",
                    "doctrine",
                    self.rel_file,
                    self._text_line,
                    "Decorative '01 /' numbering prefix in markup; remove per anti-slop.md",
                    text[:40],
                )
            )
        self._text_chunks = []

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._style_chunks.append(data)
            return
        if self._heading_tag is not None:
            self._heading_chunks.append(data)
        self._text_chunks.append(data)


def _norm_rel_prefix(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.strip("/")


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


def _is_ui_excluded(rel_str: str, exclude_prefixes: list[str]) -> bool:
    norm = _norm_rel_prefix(rel_str)
    for pref in exclude_prefixes:
        if norm == pref or norm.startswith(pref + "/"):
            return True
    return False


def _check_doctrine_file(file_path: Path, rel_file: str) -> list[UiFinding]:
    suffix = file_path.suffix.lower()
    text, err = _read_text_safely(file_path)
    if text is None:
        return []
    if suffix in (".css", ".scss"):
        return _collect_doctrine_css(text, rel_file, 1)
    if suffix in (".html", ".htm"):
        scanner = _DoctrineHtmlScanner(rel_file, 1)
        scanner.feed(text)
        out = list(scanner.warnings)
        for s_line, body in scanner.style_blocks:
            out.extend(_collect_doctrine_css(body, rel_file, s_line))
        return out
    if suffix in (".tsx", ".jsx"):
        out: list[UiFinding] = []
        for _tag, attrs, line_no, _is_close, _sc, _spread in _extract_jsx_tags(text):
            cls_val = attrs.get("classname") or attrs.get("class") or ""
            if not cls_val or cls_val == "{expr}":
                continue
            toks = cls_val.split()
            is_card = any(t.lower() in ("card", "panel") for t in toks)
            is_kicker = any(t.lower() in ("kicker", "eyebrow") for t in toks)
            for tok in toks:
                _, base_tok = _split_tw_variants(tok)
                if is_card:
                    rm = TW_PUFFY_ROUNDED_RE.match(base_tok)
                    if rm:
                        px = _eval_const_expr(rm.group(1), "px") if rm.group(1) else 12.0
                        if px is not None and px > 8.0:
                            out.append(
                                UiFinding(
                                    "UI_DOCTRINE_PUFFY_RADIUS",
                                    "doctrine",
                                    rel_file,
                                    line_no,
                                    "Panel/card border-radius > 8px; crisp 6-8px preferred",
                                    tok,
                                )
                            )
                if is_kicker and base_tok == "uppercase":
                    out.append(
                        UiFinding(
                            "UI_DOCTRINE_UPPERCASE_KICKER",
                            "doctrine",
                            rel_file,
                            line_no,
                            "Uppercase kicker; drop decorative kickers",
                            tok,
                        )
                    )
        return out
    if suffix == ".vue":
        out = []
        for base_line, tpl in _extract_vue_templates(text):
            scanner = _DoctrineHtmlScanner(rel_file, base_line)
            scanner.feed(tpl)
            out.extend(scanner.warnings)
        for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", text, re.DOTALL | re.IGNORECASE):
            base_line = text[: m.start(1)].count("\n") + 1
            out.extend(_collect_doctrine_css(m.group(1), rel_file, base_line))
        return out
    return []


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    doctrine: bool = False,
    exclude_paths: list[str] | tuple[str, ...] = (),
    baseline_path: Path | None = None,
    no_suppress: bool = False,
) -> UiCheckReport:
    target = target.resolve()
    messages = load_locale_messages(lang, locales_dir=locales_dir)
    excludes = [_norm_rel_prefix(p) for p in exclude_paths if p and p.strip()]
    if target.is_file():
        if target.suffix.lower() not in UI_EXTENSIONS:
            return UiCheckReport(
                "UNKNOWN",
                None,
                [],
                [
                    UiFinding(
                        "UI_NO_SCANNED_FILES",
                        "unknown",
                        target.name,
                        1,
                        "Unsupported file extension for UI gate",
                        f"ext={target.suffix or '(none)'}",
                    )
                ],
            )
        siblings = [
            p
            for p in sorted(target.parent.iterdir())
            if p.is_file() and p.suffix.lower() in UI_EXTENSIONS
        ]
        scroll_wrappers, wrapped_classes = _collect_dir_context(siblings)
        defined_css_vars = _collect_css_vars(siblings)
        findings, unknowns = _check_file_full(
            target,
            target.name,
            messages,
            wrapped_classes=wrapped_classes,
            extra_scroll_wrappers=scroll_wrappers,
            defined_css_vars=defined_css_vars,
        )
        file_warns = [f for f in findings if f.severity == "warning"]
        findings = [f for f in findings if f.severity != "warning"]
        doc_warns = _check_doctrine_file(target, target.name) if doctrine else ()
        warnings = tuple([*file_warns, *doc_warns])
    else:
        ui_files = [
            p
            for p in gate_common.walk_files_pruned(target, SKIP_DIRS)
            if p.is_file()
            and p.suffix.lower() in UI_EXTENSIONS
            and not p.name.lower().endswith(".min.css")
            and "swagger-ui" not in p.name.lower()
            and "/public/libs/" not in f"/{p.relative_to(target).as_posix().lower()}"
            and "/components/ui/" not in f"/{p.relative_to(target).as_posix().lower()}"
            and "/canaries/" not in f"/{p.relative_to(target).as_posix().lower()}"
            and not re.search(r"\.(?:test|spec|stories)\.[a-z]+$", p.name.lower())
            and not _is_ui_excluded(p.relative_to(target).as_posix(), excludes)
        ]
        if not ui_files:
            return UiCheckReport(
                "UNKNOWN",
                None,
                [],
                [
                    UiFinding(
                        "UI_NO_SCANNED_FILES",
                        "unknown",
                        target.name,
                        1,
                        "No supported UI files found in target directory",
                        f"supported={sorted(UI_EXTENSIONS)}",
                    )
                ],
            )
        scroll_wrappers, wrapped_classes = _collect_dir_context(ui_files)
        defined_css_vars = _collect_css_vars(ui_files)
        code_fp = gate_common.gate_code_fingerprint(
            (Path(__file__).resolve(), Path(gate_common.__file__).resolve())
        )
        result_cache = gate_common.GateResultCache("ui_gate", target, code_fp, enabled=True)
        ctx_digest = gate_common.stable_context_digest(
            [
                lang,
                str(locales_dir) if locales_dir is not None else "",
                doctrine,
                sorted(scroll_wrappers),
                sorted(wrapped_classes),
                sorted(defined_css_vars),
            ]
        )
        findings = []
        unknowns = []
        warnings_list: list[UiFinding] = []
        active_rels: set[str] = set()
        for path in ui_files:
            rel_str = path.relative_to(target).as_posix()
            active_rels.add(rel_str)
            hit = result_cache.get(rel_str, path, ctx_digest, UiFinding, UiFinding)
            if hit is not None:
                all_items = hit[0]
            else:
                f_file, u_file = _check_file_full(
                    path,
                    rel_str,
                    messages,
                    wrapped_classes=wrapped_classes,
                    extra_scroll_wrappers=scroll_wrappers,
                    defined_css_vars=defined_css_vars,
                )
                doc_warns = list(_check_doctrine_file(path, rel_str)) if doctrine else []
                all_items = [*f_file, *doc_warns, *u_file]
                result_cache.put(rel_str, path, ctx_digest, all_items, [])
            for item in all_items:
                if item.severity == "unknown":
                    unknowns.append(item)
                elif item.severity == "warning":
                    warnings_list.append(item)
                else:
                    findings.append(item)
        result_cache.prune(active_rels)
        result_cache.save()
        warnings = tuple(warnings_list)

    is_single = target.is_file()
    findings, _ = gate_common.filter_suppressed_findings(
        findings, target, is_single_file=is_single, no_suppress=no_suppress
    )
    warnings, _ = gate_common.filter_suppressed_findings(
        warnings, target, is_single_file=is_single, no_suppress=no_suppress
    )
    if baseline_path is not None:
        findings, _ = gate_common.filter_baseline(
            findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    findings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    unknowns.sort(key=lambda x: (x.file, x.line, x.rule_id))
    sorted_warnings = tuple(sorted(warnings, key=lambda x: (x.file, x.line, x.rule_id)))
    if findings:
        return UiCheckReport("FAIL", False, findings, unknowns, sorted_warnings)
    if unknowns:
        return UiCheckReport("UNKNOWN", None, findings, unknowns, sorted_warnings)
    return UiCheckReport("PASS", True, findings, unknowns, sorted_warnings)


def check_path(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
) -> list[UiFinding]:
    report = check_path_report(target, lang=lang, locales_dir=locales_dir)
    return [*report.findings, *report.unknowns]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ui_gate",
        description="Deterministic static UI quality gate.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check_p = sub.add_parser("check", help="Validate UI files (HTML, CSS, Tailwind, TSX, Vue).")
    check_p.add_argument("target", help="File or directory to scan.")
    check_p.add_argument(
        "--lang",
        default="zh-CN",
        help="Locale pack name in locales/ (e.g. zh-CN, en).",
    )
    check_p.add_argument(
        "--format",
        choices=["text", "json", "sarif"],
        default="text",
        help="Output format.",
    )
    check_p.add_argument(
        "--strict-unknown",
        action="store_true",
        help="Exit 1 when statically undecidable items (UNKNOWN) are present.",
    )
    check_p.add_argument(
        "--doctrine",
        action="store_true",
        help="Emit non-blocking static anti-slop.md aesthetic warnings.",
    )
    check_p.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Repeatable relative path prefix to exclude (e.g. vendor, examples).",
    )
    check_p.add_argument("--no-suppress", action="store_true", help="Ignore gate-ignore comments.")
    check_p.add_argument("--baseline", type=Path, default=None, help="Baseline JSON to suppress.")
    check_p.add_argument(
        "--write-baseline",
        type=Path,
        default=None,
        help="Write current findings to baseline JSON and exit 0.",
    )
    sub.add_parser("self-test", help="Run embedded negative/positive self-tests.")
    return parser


def run_self_test(lang: str = "zh-CN") -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bad = base / "bad.html"
        bad.write_text("<img src='x.png'><div onclick='a()'></div>", encoding="utf-8")
        good = base / "good.html"
        good.write_text("<img src='x.png' alt='ok'><button>Go</button>", encoding="utf-8")
        ts_file = base / "plain.py"
        ts_file.write_text("x = 1\n", encoding="utf-8")
        gbk_file = base / "gbk.html"
        gbk_file.write_bytes("<h1>中文</h1>".encode("gbk"))
        r_bad = check_path_report(bad, lang=lang)
        r_good = check_path_report(good, lang=lang)
        r_ts = check_path_report(ts_file, lang=lang)
        r_gbk = check_path_report(gbk_file, lang=lang)
        ok = (
            r_bad.status == "FAIL"
            and r_good.status == "PASS"
            and r_ts.status == "UNKNOWN"
            and r_gbk.status == "UNKNOWN"
        )
        print("[PASS] ui_gate self-test OK" if ok else "[FAIL] ui_gate self-test failed")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    target = Path(args.target)
    if not target.exists():
        print(f"[ERROR] Target not found: {target}", file=sys.stderr)
        return 2

    try:
        report = check_path_report(
            target,
            lang=args.lang,
            doctrine=args.doctrine,
            exclude_paths=args.exclude,
            baseline_path=args.baseline,
            no_suppress=args.no_suppress,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    if args.write_baseline is not None:
        if report.status == "ERROR":
            for u in report.unknowns:
                print(f"[ERROR] {u.rule_id} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
            return 2
        if report.status == "UNKNOWN":
            for u in report.unknowns:
                print(f"[UNKNOWN] {u.rule_id} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
            return 1
        written = gate_common.write_baseline(
            args.write_baseline, report.findings, root_id=target.resolve().name
        )
        print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
        return 0
    passed: bool | None = (
        False if report.findings or (args.strict_unknown and report.unknowns) else report.passed
    )
    payload = {
        "status": report.status,
        "passed": passed,
        "count": len(report.findings),
        "unknown_count": len(report.unknowns),
        "warning_count": len(report.warnings),
        "findings": [asdict(f) for f in report.findings],
        "unknowns": [asdict(u) for u in report.unknowns],
        "warnings": [asdict(w) for w in report.warnings],
    }
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.format == "sarif":
        sarif = gate_common.findings_to_sarif(
            report.findings, tool_name="dev-skills-ui", status=report.status
        )
        print(json.dumps(sarif, ensure_ascii=False, indent=2))
    else:
        for w in report.warnings:
            print(f"[DOCTRINE] {w.rule_id} {w.file}:{w.line} - {w.message} ({w.detail})")
        if report.status == "PASS":
            suffix = f" ({len(report.warnings)} doctrine warnings)" if report.warnings else ""
            print(f"[PASS] ui gate clean ({args.lang}){suffix}")
        else:
            for f in report.findings:
                print(f"[FAIL] {f.rule_id} {f.file}:{f.line} - {f.message} ({f.detail})")
            for u in report.unknowns:
                print(f"[UNKNOWN] {u.rule_id} {u.file}:{u.line} - {u.message} ({u.detail})")
            if report.findings:
                print(
                    f"Total findings: {len(report.findings)} (unknowns: {len(report.unknowns)})"
                    if report.unknowns
                    else f"Total findings: {len(report.findings)}"
                )
            else:
                print(
                    f"[UNKNOWN] ui gate requires L3b/L3c verification "
                    f"({len(report.unknowns)} unknown, 0 findings, {args.lang})"
                )
    return 1 if (report.findings or (args.strict_unknown and report.unknowns)) else 0


if __name__ == "__main__":
    sys.exit(main())
