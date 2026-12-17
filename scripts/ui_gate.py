from __future__ import annotations

import argparse
import ast
import json
import math
import operator
import re
import sys
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import gate_common

UI_EXTENSIONS = {
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".tsx",
    ".jsx",
    ".vue",
    ".ts",
    ".js",
    ".mjs",
    ".mts",
    ".cjs",
}
SKIP_DIRS = {
    "node_modules",
    ".git",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "__pycache__",
    ".venv",
    "venv",
    "vendor",
    "third_party",
    "swagger-ui",
}

UI_RULE_IDS = (
    "UI_TRANSITION_ALL",
    "UI_SCALE_ZERO",
    "UI_REFLOW_ANIMATION",
    "UI_IMG_MISSING_ALT",
    "UI_OFF_SCALE_SPACING",
    "UI_UNSAFE_NOWRAP",
    "UI_DIV_CLICK_NO_SEMANTICS",
    "UI_DANGER_AUTOFOCUS",
    "UI_LAZY_HIGH_PRIORITY_CONFLICT",
    "UI_UNSAFE_TARGET_BLANK",
    "UI_JAVASCRIPT_HREF",
    "UI_ZOOM_DISABLED_VIEWPORT",
    "UI_DECODE_ERROR",
    "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
    "UI_DANGEROUS_HTML_SINK",
    "UI_TW_ESCAPED_CLASS_LITERAL",
    "UI_NONDETERMINISTIC_RENDER",
    "UI_MICRO_SLOP_BORDER",
    "UI_EXTERNAL_CSS_IMPORT",
    "UI_IME_ENTER_UNSAFE",
    "UI_KEEPALIVE_UNGATED_EFFECT",
    "UI_PASTE_UNSANITIZED_HTML",
    "UI_HOVER_LAYOUT_SHIFT",
    "UI_HIGH_RISK_FORM_GUARD",
)

_HOVER_SHIFT_CSS_PROPS = {
    "border-width",
    "padding",
    "padding-left",
    "padding-right",
    "padding-top",
    "padding-bottom",
    "margin",
    "margin-left",
    "margin-right",
    "margin-top",
    "margin-bottom",
    "font-weight",
    "font-size",
    "width",
    "height",
}
_HOVER_SHIFT_TW_RE = re.compile(
    r"^(?:border-(?:0|2|4|8|\[)|p[xytrbl]?-|m[xytrbl]?-|font-(?:bold|semibold|medium|extrabold)|text-(?:xs|sm|base|lg|xl|2xl)|w-|h-)"
)

REFLOW_PROPS = {
    "width",
    "height",
    "max-width",
    "min-width",
    "max-height",
    "min-height",
    "top",
    "left",
    "right",
    "bottom",
    "inset",
    "inset-inline",
    "inset-block",
    "margin",
    "padding",
    "font-size",
    "line-height",
    "border-width",
    "gap",
    "flex-basis",
    "grid-template-columns",
    "grid-template-rows",
}
REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion\s*:\s*reduce", re.IGNORECASE)
CSS_DURATION_RE = re.compile(r"(?<![a-z0-9_.-])(\d+(?:\.\d+)?|\.\d+)(m?s)\b", re.IGNORECASE)
CSS_VAR_REF_RE = re.compile(r"var\(\s*(--[a-z0-9_-]+)\s*(?:,[^)]*)?\)", re.IGNORECASE)
TW_DURATION_ARB_RE = re.compile(r"^duration-\[([^\]]+)\]$", re.IGNORECASE)
OFF_SCALE_TW_VAR_RE = re.compile(
    r"^-?(?:m|mt|mr|mb|ml|mx|my|p|pt|pr|pb|pl|px|py|gap|gap-x|gap-y|space-x|space-y)-\((--[^)]+)\)$"
)
OFF_SCALE_TW_BASE_RE = re.compile(
    r"^-?(?:m|mt|mr|mb|ml|mx|my|p|pt|pr|pb|pl|px|py|"
    r"gap|gap-x|gap-y|space-x|space-y)-\[([^\]]+)\]$"
)
TRANSITION_ARB_TW_RE = re.compile(r"^transition-\[([^\]]+)\]$")
SCALE_FN_CSS_RE = re.compile(
    r"\bscale(?:3d|x|y)?\s*\(([^()]*|[^()]*\([^()]*\)[^()]*)\)",
    re.IGNORECASE,
)
SCALE_TW_BASE_RE = re.compile(r"^(?:scale|scale-x|scale-y)-(0|\[([^\]]+)\])$")
OVERFLOW_GUARD_TW = {
    "truncate",
    "overflow-hidden",
    "overflow-clip",
    "overflow-x-auto",
    "overflow-x-scroll",
    "overflow-x-hidden",
    "overflow-x-clip",
    "overflow-auto",
}
OVERFLOW_GUARD_VALUES = {"hidden", "clip", "auto", "scroll"}
CLASS_SELECTOR_RE = re.compile(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)")
EXPLICIT_ALT_ATTR_NAMES = {
    "alt",
    ":alt",
    "v-bind:alt",
    "[alt]",
    "bind-alt",
    "[attr.alt]",
    "attr.alt",
}
CSS_TIMING_KEYWORDS = {
    "ease",
    "linear",
    "ease-in",
    "ease-out",
    "ease-in-out",
    "step-start",
    "step-end",
    "normal",
    "allow-discrete",
    "!important",
}
SAFE_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
SAFE_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


@dataclass(frozen=True)
class UiFinding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str


@dataclass(frozen=True)
class UiCheckReport:
    status: str
    passed: bool | None
    findings: list[UiFinding]
    unknowns: list[UiFinding]
    warnings: tuple[UiFinding, ...] = ()


@dataclass(frozen=True)
class CssBlock:
    selector: str
    at_context: str
    decls: list[tuple[int, str, str]]


def load_locale_messages(lang: str, locales_dir: Path | None = None) -> dict[str, str]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    data: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
    return data["messages"]


def strip_css_comments(text: str) -> str:
    """Strip /* ... */ and // ... comments while preserving selector attribute strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str: str | None = None
    while i < n:
        ch = text[i]
        if in_str is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if text[i : i + 4].lower() == "url(" and (i == 0 or not text[i - 1].isalnum()):
            out.append(text[i : i + 4])
            i += 4
            while i < n:
                u_ch = text[i]
                out.append(u_ch)
                i += 1
                if u_ch == ")":
                    break
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _strip_quoted_strings(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ("'", '"'):
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                if text[i] == quote:
                    out.append(" ")
                    i += 1
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _iter_css_blocks(
    css_text: str,
    base_line: int,
    at_context: str = "",
) -> list[CssBlock]:
    cleaned = strip_css_comments(css_text)
    blocks: list[CssBlock] = []
    n = len(cleaned)
    i = 0
    line = base_line
    selector_buf: list[str] = []

    while i < n:
        ch = cleaned[i]
        if ch == "\n":
            line += 1
            selector_buf.append(ch)
            i += 1
            continue
        if ch == "{":
            selector = "".join(selector_buf).strip()
            selector_buf = []
            body_start_line = line
            depth = 1
            body_chars: list[str] = []
            i += 1
            while i < n and depth > 0:
                c = cleaned[i]
                if c == "\n":
                    line += 1
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                body_chars.append(c)
                i += 1
            body_text = "".join(body_chars)
            if "{" in body_text:
                own_chars: list[str] = []
                nd = 0
                for bc in body_text:
                    if bc == "{":
                        nd += 1
                        own_chars.append(";")
                    elif bc == "}":
                        nd = max(0, nd - 1)
                        own_chars.append(";")
                    elif nd == 0:
                        own_chars.append(bc)
                    elif bc == "\n":
                        own_chars.append("\n")
                    else:
                        own_chars.append(" ")
                own_decls: list[tuple[int, str, str]] = []
                cur_line = body_start_line
                for chunk in _strip_quoted_strings("".join(own_chars)).split(";"):
                    cs_str = chunk.strip()
                    if ":" in cs_str and not cs_str.startswith("@"):
                        prop, val = cs_str.split(":", 1)
                        if " " not in prop.strip() and prop.strip():
                            off = chunk[: chunk.find(cs_str)].count("\n")
                            own_decls.append((cur_line + off, prop.strip().lower(), val.strip()))
                    cur_line += chunk.count("\n")
                if own_decls:
                    blocks.append(
                        CssBlock(selector=selector, at_context=at_context, decls=own_decls)
                    )
                nested_ctx = f"{at_context} {selector}".strip()
                blocks.extend(_iter_css_blocks(body_text, body_start_line, nested_ctx))
            else:
                decls: list[tuple[int, str, str]] = []
                cur_line = body_start_line
                decl_body = _strip_quoted_strings(body_text)
                for chunk in decl_body.split(";"):
                    chunk_stripped = chunk.strip()
                    if ":" in chunk_stripped:
                        prop, val = chunk_stripped.split(":", 1)
                        offset = chunk[: chunk.find(chunk_stripped)].count("\n")
                        decls.append((cur_line + offset, prop.strip().lower(), val.strip()))
                    cur_line += chunk.count("\n")
                blocks.append(CssBlock(selector=selector, at_context=at_context, decls=decls))
            continue
        if ch == "}":
            selector_buf = []
            i += 1
            continue
        selector_buf.append(ch)
        i += 1
    return blocks


def _eval_ast_num(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_num(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_UNARY_OPS:
        return float(SAFE_UNARY_OPS[type(node.op)](_eval_ast_num(node.operand)))
    if isinstance(node, ast.BinOp) and type(node.op) in SAFE_BIN_OPS:
        right = _eval_ast_num(node.right)
        if isinstance(node.op, ast.Div) and right == 0:
            raise ZeroDivisionError
        return float(SAFE_BIN_OPS[type(node.op)](_eval_ast_num(node.left), right))
    raise ValueError("Unsupported AST node")


def _eval_const_expr(raw: str, unit_mode: str) -> float | None:
    """Evaluate constant CSS numeric/calc() expressions; dynamic values return None."""
    cleaned = raw.strip().lower().replace("!important", "").strip()
    if not cleaned or "var(" in cleaned:
        return None
    expr = re.sub(r"\bcalc\s*\(", "(", cleaned)
    if unit_mode == "px":
        if re.search(r"(?:\d|\.)(?:%|rem|em|vw|vh|vmin|vmax|ch|ex|svh|dvh)\b", expr):
            return None
        if "px" not in expr:
            return None
        expr = re.sub(r"(\d+(?:\.\d+)?|\.\d+)px\b", r"\1", expr)
    elif unit_mode == "scale":
        if re.search(r"(?:\d|\.)(?:px|rem|em|vw|vh|ch)\b", expr):
            return None
        expr = re.sub(r"(\d+(?:\.\d+)?|\.\d+)%", r"(\1/100.0)", expr)
    else:
        return None
    if not re.fullmatch(r"[\d.\s+\-*/()]+", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        res = _eval_ast_num(tree)
        return res if math.isfinite(res) else None
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
        return None


def _is_zero_scale_value(raw: str) -> bool:
    cleaned = raw.strip().lower().replace("!important", "").strip()
    if not cleaned:
        return False
    parts = [p.strip() for p in _split_top_level_commas(cleaned) if p.strip()]
    if len(parts) == 1 and " " in parts[0] and "calc" not in parts[0]:
        parts = parts[0].split()
    for part in parts:
        val = _eval_const_expr(part, "scale")
        if val is not None and abs(val) < 1e-9:
            return True
    return False


def _has_unresolved_calc(raw: str, unit_mode: str) -> bool:
    cleaned = raw.strip().lower()
    if "calc(" not in cleaned:
        return False
    return _eval_const_expr(cleaned, unit_mode) is None


def _has_dynamic_or_unresolved_scale(raw: str) -> bool:
    cleaned = raw.strip().lower()
    if not cleaned:
        return False
    if "var(" in cleaned:
        return True
    return _has_unresolved_calc(cleaned, "scale")


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _has_css_overflow_guard(decl_map: dict[str, str]) -> bool:
    if "overflow-x" in decl_map:
        toks = [t for t in decl_map["overflow-x"].replace("!important", "").split() if t]
        return bool(toks) and toks[0] in OVERFLOW_GUARD_VALUES
    if "overflow" in decl_map:
        toks = [t for t in decl_map["overflow"].replace("!important", "").split() if t]
        return bool(toks) and toks[0] in OVERFLOW_GUARD_VALUES
    return False


def _collect_scroll_wrapper_classes(blocks: list[CssBlock]) -> set[str]:
    wrappers: set[str] = set()
    for block in blocks:
        decl_map = {prop: val.lower() for _, prop, val in block.decls}
        if _has_css_overflow_guard(decl_map):
            for cls in CLASS_SELECTOR_RE.findall(block.selector):
                wrappers.add(cls)
    return wrappers


def _selector_has_scroll_ancestor(selector: str, scroll_wrappers: set[str]) -> bool:
    for part in selector.split(","):
        segments = [seg.strip() for seg in re.split(r"[\s>+~]+", part.strip()) if seg.strip()]
        if len(segments) >= 2:
            for ancestor in segments[:-1]:
                if any(cls in scroll_wrappers for cls in CLASS_SELECTOR_RE.findall(ancestor)):
                    return True
    return False


def _split_tw_variants(token: str) -> tuple[list[str], str]:
    """Split a Tailwind token on ':' outside '[...]' brackets."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in token:
        if ch == "[":
            depth += 1
            buf.append(ch)
        elif ch == "]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == ":" and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts[:-1], parts[-1].strip("!")


def _first_duration_ms(raw: str) -> float | None:
    match = CSS_DURATION_RE.search(raw)
    if match:
        val = float(match.group(1))
        return val if match.group(2).lower() == "ms" else val * 1000.0
    if re.search(r"(?:^|\s)0(?:\s|!important|,|$)", raw):
        return 0.0
    return None


def _parse_css_duration_or_default(raw: str) -> float | None:
    """Parse CSS transition-duration; omitted duration defaults to 0.0ms per CSS spec."""
    cleaned = raw.strip().lower().replace("!important", "").strip()
    if not cleaned:
        return 0.0
    if "var(" in cleaned:
        return None
    dur = _first_duration_ms(cleaned)
    return 0.0 if dur is None else dur


def _parse_css_transition_part(part_lower: str) -> tuple[str, float | None]:
    """Normalize one CSS transition shorthand part to (property_name, duration_ms)."""
    cleaned = part_lower.replace("!important", "").strip()
    if not cleaned:
        return "none", 0.0
    first_dur = _first_duration_ms(cleaned)
    dur_ms = None if ("var(" in cleaned and first_dur is None) else (first_dur or 0.0)
    prop_name = "all"
    first_var: str | None = None
    for tok in cleaned.split():
        if tok == "none":
            return "none", 0.0
        if tok.startswith("var("):
            if first_var is None:
                first_var = tok
            continue
        if tok in CSS_TIMING_KEYWORDS or "(" in tok:
            continue
        if CSS_DURATION_RE.fullmatch(tok) or tok == "0":
            continue
        prop_name = tok
        break
    else:
        if first_var is not None:
            prop_name = first_var
    return prop_name, dur_ms


def _unescape_css(text: str) -> str:
    if "\\" not in text:
        return text
    out = re.sub(r"\\([0-9a-fA-F]{1,6})\s?", lambda m: chr(int(m.group(1), 16)), text)
    return re.sub(r"\\([^\n])", r"\1", out)


def _tw_has_zero_duration(tokens: list[str], target_variants: tuple[str, ...] = ()) -> bool:
    for tok in tokens:
        variants, base_tok = _split_tw_variants(tok)
        if variants and tuple(variants) != target_variants:
            continue
        if base_tok == "duration-0":
            return True
        m = TW_DURATION_ARB_RE.match(base_tok)
        if m:
            dur = _first_duration_ms(m.group(1))
            if dur is not None and dur <= 1.0:
                return True
    return False


def _check_css_text(
    css_text: str,
    rel_file: str,
    base_line: int,
    messages: dict[str, str],
    wrapped_classes: set[str] | None = None,
    extra_scroll_wrappers: set[str] | None = None,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    blocks = _iter_css_blocks(css_text, base_line)
    scroll_wrappers = _collect_scroll_wrapper_classes(blocks) | (extra_scroll_wrappers or set())
    wrapped = wrapped_classes or set()
    local_vars = dict(defined_css_vars or {})
    for blk in blocks:
        for _b_ln, b_prop, b_val in blk.decls:
            if b_prop.startswith("--") and b_val.strip():
                local_vars[b_prop.lower()] = b_val.strip().lower()
    findings: list[UiFinding] = []
    unknowns: list[UiFinding] = []
    cleaned_for_import = strip_css_comments(css_text)
    for m_imp in re.finditer(
        r"@import\s+(?:url\s*\()?[\x27\x22]?(https?://|//)",
        cleaned_for_import,
        re.IGNORECASE,
    ):
        imp_ln = base_line + cleaned_for_import[: m_imp.start()].count("\n")
        unknowns.append(
            UiFinding(
                "UI_EXTERNAL_CSS_IMPORT",
                "unknown",
                rel_file,
                imp_ln,
                messages.get("UI_EXTERNAL_CSS_IMPORT", "External CSS @import"),
                m_imp.group(0)[:60],
            )
        )

    for block in blocks:
        selector = block.selector
        decl_map = {prop: val.lower() for _, prop, val in block.decls}
        raw_durs = decl_map.get("transition-duration", "")
        dur_list = [d.strip() for d in _split_top_level_commas(raw_durs) if d.strip()]

        is_keyframes = bool(
            re.search(r"@(?:-[a-z]+-)?keyframes\b", block.at_context, re.IGNORECASE)
        )
        for line_no, prop_raw, val_raw in block.decls:
            prop = _unescape_css(prop_raw).lower()
            val = _unescape_css(val_raw)
            val_lower = val.lower()
            if ":hover" in selector.lower() and prop in _HOVER_SHIFT_CSS_PROPS:
                findings.append(
                    UiFinding(
                        "UI_HOVER_LAYOUT_SHIFT",
                        "error",
                        rel_file,
                        line_no,
                        messages.get("UI_HOVER_LAYOUT_SHIFT", "Hover rule mutates layout geometry"),
                        f"{selector} -> {prop}: {val}",
                    )
                )
            if (
                is_keyframes
                and prop in REFLOW_PROPS
                and not REDUCED_MOTION_RE.search(block.at_context)
            ):
                findings.append(
                    UiFinding(
                        "UI_REFLOW_ANIMATION",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_REFLOW_ANIMATION"],
                        f"@keyframes {selector} -> {prop}: {val}",
                    )
                )

            if prop == "transition-property":
                props = [p.strip() for p in _split_top_level_commas(val_lower) if p.strip()]
                for idx, p_name in enumerate(props):
                    if REDUCED_MOTION_RE.search(block.at_context) or p_name == "none":
                        continue
                    paired_dur = dur_list[idx % len(dur_list)] if dur_list else ""
                    dur_ms = _parse_css_duration_or_default(paired_dur)
                    if "var(" in p_name:
                        var_refs = CSS_VAR_REF_RE.findall(p_name)
                        if var_refs and all(v.lower() in local_vars for v in var_refs):
                            resolved_p = local_vars[var_refs[0].lower()]
                            if resolved_p != "all" and resolved_p not in REFLOW_PROPS:
                                continue
                            if dur_ms is not None and dur_ms > 1.0:
                                rid = (
                                    "UI_TRANSITION_ALL"
                                    if resolved_p == "all"
                                    else "UI_REFLOW_ANIMATION"
                                )
                                findings.append(
                                    UiFinding(
                                        rid,
                                        "error",
                                        rel_file,
                                        line_no,
                                        messages[rid],
                                        f"{prop}: {p_name}",
                                    )
                                )
                            continue
                        if dur_ms is None or dur_ms > 1.0:
                            unknowns.append(
                                UiFinding(
                                    "UI_REFLOW_ANIMATION",
                                    "unknown",
                                    rel_file,
                                    line_no,
                                    messages["UI_REFLOW_ANIMATION"],
                                    f"{prop}: {p_name}",
                                )
                            )
                        continue
                    if dur_ms is None:
                        if p_name == "all" or p_name in REFLOW_PROPS:
                            rule_id = (
                                "UI_TRANSITION_ALL" if p_name == "all" else "UI_REFLOW_ANIMATION"
                            )
                            unknowns.append(
                                UiFinding(
                                    rule_id,
                                    "unknown",
                                    rel_file,
                                    line_no,
                                    messages[rule_id],
                                    f"{prop}: {p_name} (dynamic duration)",
                                )
                            )
                        continue
                    if dur_ms <= 1.0:
                        continue
                    if p_name == "all":
                        findings.append(
                            UiFinding(
                                "UI_TRANSITION_ALL",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_TRANSITION_ALL"],
                                f"{prop}: {p_name}",
                            )
                        )
                    elif p_name in REFLOW_PROPS:
                        findings.append(
                            UiFinding(
                                "UI_REFLOW_ANIMATION",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_REFLOW_ANIMATION"],
                                f"{prop}: {p_name}",
                            )
                        )
            elif prop == "transition":
                for raw_part in _split_top_level_commas(val_lower):
                    part = raw_part.strip()
                    if not part or REDUCED_MOTION_RE.search(block.at_context):
                        continue
                    p_name, dur_ms = _parse_css_transition_part(part)
                    if p_name == "none":
                        continue
                    if "var(" in p_name:
                        var_refs = CSS_VAR_REF_RE.findall(p_name)
                        if var_refs and all(v.lower() in local_vars for v in var_refs):
                            r_part = local_vars[var_refs[0].lower()]
                            rp_name, r_dur = _parse_css_transition_part(r_part)
                            if rp_name == "none" or (
                                rp_name != "all"
                                and rp_name not in REFLOW_PROPS
                                and "var(" not in rp_name
                            ):
                                continue
                            if (
                                r_dur is not None
                                and r_dur > 1.0
                                and (rp_name == "all" or rp_name in REFLOW_PROPS)
                            ):
                                rid = (
                                    "UI_TRANSITION_ALL"
                                    if rp_name == "all"
                                    else "UI_REFLOW_ANIMATION"
                                )
                                findings.append(
                                    UiFinding(
                                        rid,
                                        "error",
                                        rel_file,
                                        line_no,
                                        messages[rid],
                                        f"{prop}: {part}",
                                    )
                                )
                                continue
                        if dur_ms is None or dur_ms > 1.0:
                            unknowns.append(
                                UiFinding(
                                    "UI_REFLOW_ANIMATION",
                                    "unknown",
                                    rel_file,
                                    line_no,
                                    messages["UI_REFLOW_ANIMATION"],
                                    f"{prop}: {part}",
                                )
                            )
                        continue
                    if dur_ms is None:
                        if p_name == "all" or p_name in REFLOW_PROPS:
                            rule_id = (
                                "UI_TRANSITION_ALL" if p_name == "all" else "UI_REFLOW_ANIMATION"
                            )
                            unknowns.append(
                                UiFinding(
                                    rule_id,
                                    "unknown",
                                    rel_file,
                                    line_no,
                                    messages[rule_id],
                                    f"{prop}: {part}",
                                )
                            )
                        continue
                    if dur_ms <= 1.0:
                        continue
                    if p_name == "all":
                        findings.append(
                            UiFinding(
                                "UI_TRANSITION_ALL",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_TRANSITION_ALL"],
                                f"{prop}: {part}",
                            )
                        )
                    elif p_name in REFLOW_PROPS:
                        findings.append(
                            UiFinding(
                                "UI_REFLOW_ANIMATION",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_REFLOW_ANIMATION"],
                                f"{prop}: {part}",
                            )
                        )

            if prop == "transform":
                for m in SCALE_FN_CSS_RE.finditer(val_lower):
                    arg = m.group(1)
                    if _is_zero_scale_value(arg):
                        findings.append(
                            UiFinding(
                                "UI_SCALE_ZERO",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_SCALE_ZERO"],
                                f"{prop}: {val}",
                            )
                        )
                        break
                    if _has_dynamic_or_unresolved_scale(arg):
                        var_refs = CSS_VAR_REF_RE.findall(arg)
                        if (
                            var_refs
                            and "calc(" not in arg
                            and all(v.lower() in local_vars for v in var_refs)
                        ):
                            if any(_is_zero_scale_value(local_vars[v.lower()]) for v in var_refs):
                                findings.append(
                                    UiFinding(
                                        "UI_SCALE_ZERO",
                                        "error",
                                        rel_file,
                                        line_no,
                                        messages["UI_SCALE_ZERO"],
                                        f"{prop}: {val}",
                                    )
                                )
                                break
                            continue
                        unknowns.append(
                            UiFinding(
                                "UI_SCALE_ZERO",
                                "unknown",
                                rel_file,
                                line_no,
                                messages["UI_SCALE_ZERO"],
                                f"{prop}: {val}",
                            )
                        )
                        break
            elif prop == "scale":
                if _is_zero_scale_value(val_lower):
                    findings.append(
                        UiFinding(
                            "UI_SCALE_ZERO",
                            "error",
                            rel_file,
                            line_no,
                            messages["UI_SCALE_ZERO"],
                            f"{prop}: {val}",
                        )
                    )
                elif _has_dynamic_or_unresolved_scale(val_lower):
                    var_refs = CSS_VAR_REF_RE.findall(val_lower)
                    if (
                        var_refs
                        and "calc(" not in val_lower
                        and all(v.lower() in local_vars for v in var_refs)
                    ):
                        if any(_is_zero_scale_value(local_vars[v.lower()]) for v in var_refs):
                            findings.append(
                                UiFinding(
                                    "UI_SCALE_ZERO",
                                    "error",
                                    rel_file,
                                    line_no,
                                    messages["UI_SCALE_ZERO"],
                                    f"{prop}: {val}",
                                )
                            )
                    else:
                        unknowns.append(
                            UiFinding(
                                "UI_SCALE_ZERO",
                                "unknown",
                                rel_file,
                                line_no,
                                messages["UI_SCALE_ZERO"],
                                f"{prop}: {val}",
                            )
                        )

            if prop == "white-space" and "nowrap" in val_lower:
                sel_classes = CLASS_SELECTOR_RE.findall(selector)
                guarded_by_markup = bool(sel_classes) and all(c in wrapped for c in sel_classes)
                guarded_by_selector = _selector_has_scroll_ancestor(selector, scroll_wrappers)
                is_table_cell_sel = bool(re.search(r"(?:^|[\s>+~,])(?:td|th)\b", selector, re.I))
                guarded_by_table = is_table_cell_sel and ("__table_scroll__" in scroll_wrappers)
                if (
                    not _has_css_overflow_guard(decl_map)
                    and not guarded_by_markup
                    and not guarded_by_selector
                    and not guarded_by_table
                ):
                    findings.append(
                        UiFinding(
                            "UI_UNSAFE_NOWRAP",
                            "error",
                            rel_file,
                            line_no,
                            messages["UI_UNSAFE_NOWRAP"],
                            f"{selector} -> white-space: nowrap",
                        )
                    )
    return findings, unknowns


def _check_class_tokens(
    tokens: list[str],
    rel_file: str,
    line_no: int,
    messages: dict[str, str],
    ancestor_has_overflow_guard: bool = False,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    findings: list[UiFinding] = []
    unknowns: list[UiFinding] = []
    parsed = [_split_tw_variants(t) for t in tokens]
    base_tokens = {base for _, base in parsed}
    has_nowrap_guard = ancestor_has_overflow_guard or bool(base_tokens & OVERFLOW_GUARD_TW)
    has_left_accent_bar = bool(base_tokens & {"border-l-4", "border-l-[4px]"})
    has_large_radius = bool(
        base_tokens & {"rounded-lg", "rounded-xl", "rounded-2xl", "rounded-3xl"}
    )
    if has_left_accent_bar and has_large_radius:
        findings.append(
            UiFinding(
                "UI_MICRO_SLOP_BORDER",
                "warning",
                rel_file,
                line_no,
                messages.get(
                    "UI_MICRO_SLOP_BORDER",
                    "Avoid thick border-l-4 paired with large rounded-lg+ corners",
                ),
                "border-l-4 + rounded-lg+",
            )
        )
    for tok, (_variants, base_tok) in zip(tokens, parsed, strict=True):
        el_zero_duration = _tw_has_zero_duration(tokens, tuple(_variants))
        if "hover" in _variants and _HOVER_SHIFT_TW_RE.match(base_tok):
            findings.append(
                UiFinding(
                    "UI_HOVER_LAYOUT_SHIFT",
                    "error",
                    rel_file,
                    line_no,
                    messages.get("UI_HOVER_LAYOUT_SHIFT", "Hover utility mutates layout geometry"),
                    tok,
                )
            )
        if base_tok in ("transition-all", "transition-[all]"):
            if not el_zero_duration:
                findings.append(
                    UiFinding(
                        "UI_TRANSITION_ALL",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_TRANSITION_ALL"],
                        tok,
                    )
                )
        elif SCALE_TW_BASE_RE.match(base_tok):
            sc_m = SCALE_TW_BASE_RE.match(base_tok)
            if sc_m:
                raw_scale = sc_m.group(2) or ""
                if sc_m.group(1) == "0" or _is_zero_scale_value(raw_scale):
                    findings.append(
                        UiFinding(
                            "UI_SCALE_ZERO",
                            "error",
                            rel_file,
                            line_no,
                            messages["UI_SCALE_ZERO"],
                            tok,
                        )
                    )
                elif _has_dynamic_or_unresolved_scale(raw_scale):
                    var_refs = CSS_VAR_REF_RE.findall(raw_scale)
                    if (
                        defined_css_vars
                        and var_refs
                        and "calc(" not in raw_scale.lower()
                        and all(v.lower() in defined_css_vars for v in var_refs)
                    ):
                        if any(_is_zero_scale_value(defined_css_vars[v.lower()]) for v in var_refs):
                            findings.append(
                                UiFinding(
                                    "UI_SCALE_ZERO",
                                    "error",
                                    rel_file,
                                    line_no,
                                    messages["UI_SCALE_ZERO"],
                                    tok,
                                )
                            )
                    else:
                        unknowns.append(
                            UiFinding(
                                "UI_SCALE_ZERO",
                                "unknown",
                                rel_file,
                                line_no,
                                messages["UI_SCALE_ZERO"],
                                tok,
                            )
                        )
        elif base_tok == "whitespace-nowrap" and not has_nowrap_guard:
            findings.append(
                UiFinding(
                    "UI_UNSAFE_NOWRAP",
                    "error",
                    rel_file,
                    line_no,
                    messages["UI_UNSAFE_NOWRAP"],
                    tok,
                )
            )
        else:
            tr_match = TRANSITION_ARB_TW_RE.match(base_tok)
            if tr_match:
                if not el_zero_duration:
                    raw_props = [p.strip().lower() for p in re.split(r"[,_]+", tr_match.group(1))]
                    if any(p in REFLOW_PROPS for p in raw_props):
                        findings.append(
                            UiFinding(
                                "UI_REFLOW_ANIMATION",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_REFLOW_ANIMATION"],
                                tok,
                            )
                        )
                continue
            vm = OFF_SCALE_TW_VAR_RE.match(base_tok)
            if vm:
                var_name = vm.group(1).lower()
                if defined_css_vars and var_name in defined_css_vars:
                    px_val = _eval_const_expr(defined_css_vars[var_name], "px")
                    if px_val is not None and abs(px_val % 4) > 1e-9:
                        findings.append(
                            UiFinding(
                                "UI_OFF_SCALE_SPACING",
                                "error",
                                rel_file,
                                line_no,
                                messages["UI_OFF_SCALE_SPACING"],
                                tok,
                            )
                        )
                    continue
                unknowns.append(
                    UiFinding(
                        "UI_OFF_SCALE_SPACING",
                        "unknown",
                        rel_file,
                        line_no,
                        messages["UI_OFF_SCALE_SPACING"],
                        tok,
                    )
                )
                continue
            m = OFF_SCALE_TW_BASE_RE.match(base_tok)
            if m:
                raw_len = m.group(1)
                px_val = _eval_const_expr(raw_len, "px")
                if px_val is not None and abs(px_val % 4) > 1e-9:
                    findings.append(
                        UiFinding(
                            "UI_OFF_SCALE_SPACING",
                            "error",
                            rel_file,
                            line_no,
                            messages["UI_OFF_SCALE_SPACING"],
                            tok,
                        )
                    )
                elif _has_unresolved_calc(raw_len, "px"):
                    unknowns.append(
                        UiFinding(
                            "UI_OFF_SCALE_SPACING",
                            "unknown",
                            rel_file,
                            line_no,
                            messages["UI_OFF_SCALE_SPACING"],
                            tok,
                        )
                    )
    return findings, unknowns


def _inline_style_has_overflow_guard(style_val: str | None) -> bool:
    if not style_val:
        return False
    decls: dict[str, str] = {}
    for chunk in style_val.split(";"):
        if ":" in chunk:
            k, v = chunk.split(":", 1)
            decls[k.strip().lower()] = v.strip().lower()
    return _has_css_overflow_guard(decls)


VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class _TemplateCollector(HTMLParser):
    def __init__(self, base_line: int, scroll_wrapper_classes: set[str] | None = None) -> None:
        super().__init__(convert_charrefs=False)
        self.base_line = base_line
        self.scroll_wrapper_classes = scroll_wrapper_classes or set()
        self.elements: list[tuple[str, dict[str, str | None], int, bool]] = []
        self.style_blocks: list[tuple[int, str]] = []
        self.class_wrap_states: dict[str, list[bool]] = {}
        self._stack: list[tuple[str, bool]] = []
        self._in_style = False
        self._style_start = 1
        self._style_chunks: list[str] = []

    def _element_is_scroll_wrapper(self, attrs: dict[str, str | None]) -> bool:
        cls_tokens = {t.split(":")[-1].strip("!") for t in (attrs.get("class") or "").split()}
        if cls_tokens & OVERFLOW_GUARD_TW:
            return True
        if cls_tokens & self.scroll_wrapper_classes:
            return True
        return _inline_style_has_overflow_guard(attrs.get("style"))

    def _record_element(
        self,
        tag_lower: str,
        attr_map: dict[str, str | None],
        line_no: int,
    ) -> bool:
        ancestor_guarded = any(guarded for _, guarded in self._stack)
        self.elements.append((tag_lower, attr_map, line_no, ancestor_guarded))
        for cls in (attr_map.get("class") or "").split():
            self.class_wrap_states.setdefault(cls, []).append(ancestor_guarded)
        return self._element_is_scroll_wrapper(attr_map)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line_no = self.base_line + self.getpos()[0] - 1
        tag_lower = tag.lower()
        attr_map = {k.lower(): v for k, v in attrs}
        is_wrapper = self._record_element(tag_lower, attr_map, line_no)
        if tag_lower not in VOID_TAGS:
            self._stack.append((tag_lower, is_wrapper))
        if tag_lower == "style":
            self._in_style = True
            self._style_start = line_no
            self._style_chunks = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line_no = self.base_line + self.getpos()[0] - 1
        self._record_element(tag.lower(), {k.lower(): v for k, v in attrs}, line_no)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower == "style" and self._in_style:
            self.style_blocks.append((self._style_start, "".join(self._style_chunks)))
            self._in_style = False
            self._style_chunks = []
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx][0] == tag_lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._style_chunks.append(data)


CLICK_HANDLER_ATTRS = {"onclick", "@click", "v-on:click", "(click)"}
KEYBOARD_HANDLER_ATTRS = {
    "onkeydown",
    "onkeyup",
    "onkeypress",
    "@keydown",
    "@keyup",
    "@keypress",
    "v-on:keydown",
    "v-on:keyup",
    "v-on:keypress",
    "(keydown)",
    "(keyup)",
    "(keypress)",
}
ROLE_ATTRS = {"role", ":role", "v-bind:role", "[attr.role]"}
TABINDEX_ATTRS = {"tabindex", ":tabindex", "v-bind:tabindex", "[tabindex]"}
DANGER_HINT_RE = re.compile(
    r"\b(?:danger|destructive|delete|remove|revoke|purge|destroy)\b",
    re.IGNORECASE,
)


def _check_interaction_attrs(
    tag: str,
    attrs: dict[str, str | None],
    rel_file: str,
    line_no: int,
    messages: dict[str, str],
    has_spread: bool = False,
) -> tuple[list[UiFinding], list[UiFinding]]:
    out: list[UiFinding] = []
    unk: list[UiFinding] = []
    keys = set(attrs.keys())
    if tag in ("div", "span"):
        has_click = any(k in CLICK_HANDLER_ATTRS or k.startswith("@click.") for k in keys)
        role_val = next((str(attrs[k] or "").strip().lower() for k in (keys & ROLE_ATTRS)), "")
        click_val = " ".join(
            str(attrs.get(k) or "")
            for k in keys
            if k in CLICK_HANDLER_ATTRS or k.startswith("@click.")
        )
        is_aria_container_or_stop = role_val in {
            "presentation",
            "none",
            "dialog",
            "alertdialog",
        } or bool(
            re.fullmatch(
                r"\s*(?:\(?[A-Za-z_]\w*\)?\s*=>\s*)?[A-Za-z_]\w*\.stopPropagation\(\)\s*;?\s*",
                click_val,
            )
        )
        has_key = any(
            k in KEYBOARD_HANDLER_ATTRS
            or k.startswith(("@keydown.", "@keyup.", "v-on:keydown.", "v-on:keyup."))
            for k in keys
        )
        if (
            has_click
            and not is_aria_container_or_stop
            and not ((keys & ROLE_ATTRS) and (keys & TABINDEX_ATTRS) and has_key)
        ):
            if has_spread or "v-bind" in keys:
                unk.append(
                    UiFinding(
                        "UI_DIV_CLICK_NO_SEMANTICS",
                        "unknown",
                        rel_file,
                        line_no,
                        messages["UI_DIV_CLICK_NO_SEMANTICS"],
                        f"<{tag} click {{...spread}}>",
                    )
                )
            else:
                out.append(
                    UiFinding(
                        "UI_DIV_CLICK_NO_SEMANTICS",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_DIV_CLICK_NO_SEMANTICS"],
                        f"<{tag} click>",
                    )
                )
    if tag == "button" and "autofocus" in keys:
        hint_blob = " ".join(
            str(attrs.get(k) or "")
            for k in ("class", "classname", "id", "variant", "data-variant", "aria-label")
        )
        if DANGER_HINT_RE.search(hint_blob):
            out.append(
                UiFinding(
                    "UI_DANGER_AUTOFOCUS",
                    "error",
                    rel_file,
                    line_no,
                    messages["UI_DANGER_AUTOFOCUS"],
                    "<button autofocus danger>",
                )
            )
    if tag in ("img", "iframe"):
        loading_val = str(attrs.get("loading") or "").strip().lower()
        prio_val = str(attrs.get("fetchpriority") or "").strip().lower()
        if loading_val == "lazy" and prio_val == "high":
            out.append(
                UiFinding(
                    "UI_LAZY_HIGH_PRIORITY_CONFLICT",
                    "error",
                    rel_file,
                    line_no,
                    messages["UI_LAZY_HIGH_PRIORITY_CONFLICT"],
                    f"<{tag} loading=lazy fetchpriority=high>",
                )
            )
    if tag == "a":
        target_val = str(attrs.get("target") or "").strip().lower()
        if target_val == "_blank":
            has_dynamic_rel = ":rel" in keys or "v-bind:rel" in keys or attrs.get("rel") == "{expr}"
            rel_tokens = set(str(attrs.get("rel") or "").lower().split())
            has_safe_rel = "noopener" in rel_tokens or "noreferrer" in rel_tokens
            if not has_dynamic_rel and not has_safe_rel:
                out.append(
                    UiFinding(
                        "UI_UNSAFE_TARGET_BLANK",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_UNSAFE_TARGET_BLANK"],
                        '<a target="_blank" without rel="noopener noreferrer">',
                    )
                )
    href_val = attrs.get("href")
    if isinstance(href_val, str) and href_val != "{expr}":
        normalized_href = re.sub(r"[\x00-\x20]+", "", href_val).lower()
        if normalized_href.startswith("javascript:"):
            out.append(
                UiFinding(
                    "UI_JAVASCRIPT_HREF",
                    "error",
                    rel_file,
                    line_no,
                    messages["UI_JAVASCRIPT_HREF"],
                    f"<{tag} href=javascript:...>",
                )
            )
    if tag == "meta":
        meta_name = str(attrs.get("name") or "").strip().lower()
        if meta_name == "viewport":
            vp_content = str(attrs.get("content") or "").lower()
            has_no_scale = bool(re.search(r"user-scalable\s*=\s*(?:no|0)\b", vp_content))
            max_scale_m = re.search(r"maximum-scale\s*=\s*([0-9]+(?:\.[0-9]+)?)", vp_content)
            blocks_zoom = has_no_scale or (
                max_scale_m is not None and float(max_scale_m.group(1)) < 2.0
            )
            if blocks_zoom:
                out.append(
                    UiFinding(
                        "UI_ZOOM_DISABLED_VIEWPORT",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_ZOOM_DISABLED_VIEWPORT"],
                        "<meta name=viewport disables zoom>",
                    )
                )
    return out, unk


def _check_template_html(
    html_text: str,
    rel_file: str,
    base_line: int,
    messages: dict[str, str],
    extra_scroll_wrappers: set[str] | None = None,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    pre = _TemplateCollector(base_line=base_line)
    pre.feed(html_text)
    local_wrappers = set(extra_scroll_wrappers or set())
    local_vars = dict(defined_css_vars or {})
    for style_line, css_body in pre.style_blocks:
        blocks = _iter_css_blocks(css_body, style_line)
        local_wrappers |= _collect_scroll_wrapper_classes(blocks)
        for blk in blocks:
            for _b_ln, b_prop, b_val in blk.decls:
                if b_prop.startswith("--") and b_val.strip():
                    local_vars[b_prop.lower()] = b_val.strip().lower()

    collector = _TemplateCollector(base_line=base_line, scroll_wrapper_classes=local_wrappers)
    collector.feed(html_text)
    wrapped_classes = {
        cls for cls, states in collector.class_wrap_states.items() if states and all(states)
    }

    findings: list[UiFinding] = []
    unknowns: list[UiFinding] = []
    for tag, attrs, line_no, ancestor_guarded in collector.elements:
        fi, ui = _check_interaction_attrs(tag, attrs, rel_file, line_no, messages)
        findings.extend(fi)
        unknowns.extend(ui)
        if tag == "img" and not (set(attrs.keys()) & EXPLICIT_ALT_ATTR_NAMES):
            if "v-bind" in attrs:
                unknowns.append(
                    UiFinding(
                        "UI_IMG_MISSING_ALT",
                        "unknown",
                        rel_file,
                        line_no,
                        messages["UI_IMG_MISSING_ALT"],
                        "<img v-bind>",
                    )
                )
            else:
                findings.append(
                    UiFinding(
                        "UI_IMG_MISSING_ALT",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_IMG_MISSING_ALT"],
                        "<img>",
                    )
                )
        class_val = attrs.get("class")
        if class_val:
            f_tok, u_tok = _check_class_tokens(
                class_val.split(),
                rel_file,
                line_no,
                messages,
                ancestor_has_overflow_guard=ancestor_guarded,
                defined_css_vars=local_vars,
            )
            findings.extend(f_tok)
            unknowns.extend(u_tok)
        inline_style = attrs.get("style")
        if inline_style:
            inline_wrapped = {"__inline__"} if ancestor_guarded else set()
            f_css, u_css = _check_css_text(
                f".__inline__ {{ {inline_style} }}",
                rel_file,
                line_no,
                messages,
                wrapped_classes=inline_wrapped,
                defined_css_vars=local_vars,
            )
            findings.extend(f_css)
            unknowns.extend(u_css)
    for style_line, css_body in collector.style_blocks:
        f_css, u_css = _check_css_text(
            css_body,
            rel_file,
            style_line,
            messages,
            wrapped_classes=wrapped_classes,
            extra_scroll_wrappers=local_wrappers,
            defined_css_vars=local_vars,
        )
        findings.extend(f_css)
        unknowns.extend(u_css)
    return findings, unknowns


def _strip_js_comments(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    in_str: str | None = None
    while i < n:
        ch = text[i]
        if in_str is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_expr_strings(expr_text: str) -> str:
    tokens: list[str] = []
    for m in re.finditer(r"([\x27\x22`])((?:\\.|(?!\1).)*?)\1", expr_text, re.DOTALL):
        body = m.group(2)
        if "${" in body:
            body = re.sub(r"\$\{[^}]*\}", " ", body)
        tokens.extend(body.split())
    return " ".join(tokens)


def _jsx_style_obj_to_css(expr_text: str) -> str:
    inner = expr_text.strip()
    if not (inner.startswith("{{") and inner.endswith("}}")):
        return ""
    body = inner[2:-2]
    decls: list[str] = []
    for m in re.finditer(
        r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:([\x27\x22])([^\x27\x22]*)\2|(-?\d+(?:\.\d+)?))",
        body,
    ):
        kebab = re.sub(r"([A-Z])", lambda x: "-" + x.group(1).lower(), m.group(1))
        val = m.group(3) if m.group(3) is not None else m.group(4)
        decls.append(f"{kebab}: {val};")
    return f".__inline__ {{ {' '.join(decls)} }}" if decls else ""


def _extract_jsx_tags(
    jsx_text: str,
) -> list[tuple[str, dict[str, str | None], int, bool, bool, bool]]:
    cleaned = _strip_js_comments(jsx_text)
    tags: list[tuple[str, dict[str, str | None], int, bool, bool, bool]] = []
    n = len(cleaned)
    i = 0
    line = 1
    in_str: str | None = None

    while i < n:
        ch = cleaned[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if in_str is not None:
            if ch == "\\" and i + 1 < n:
                if cleaned[i + 1] == "\n":
                    line += 1
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            i += 1
            continue
        if ch == "<" and i + 1 < n and cleaned[i + 1] == "/":
            j = i + 2
            while j < n and (cleaned[j].isalnum() or cleaned[j] in ("_", "-", ".", ":")):
                j += 1
            close_name = cleaned[i + 2 : j].lower()
            end_gt = cleaned.find(">", j)
            if close_name and end_gt != -1:
                tags.append((close_name, {}, line, True, False, False))
                i = end_gt + 1
                continue
        if ch == "<" and i + 1 < n and (cleaned[i + 1].isalpha() or cleaned[i + 1] == "_"):
            prev = cleaned[i - 1] if i > 0 else " "
            if prev.isalnum() or prev in ("_", "$", ")"):
                i += 1
                continue
            tag_line = line
            j = i + 1
            while j < n and (cleaned[j].isalnum() or cleaned[j] in ("_", "-", ".", ":")):
                j += 1
            tag_name = cleaned[i + 1 : j]
            if j < n and cleaned[j] == ",":
                i = j + 1
                continue
            attrs: dict[str, str | None] = {}
            brace_depth = 0
            expr_str: str | None = None
            self_closing = False
            has_spread = False
            is_ts_generic = False
            capture_attr: str | None = None
            capture_start = -1
            k = j
            while k < n:
                c = cleaned[k]
                if c == "\n":
                    line += 1
                    k += 1
                    continue
                if brace_depth > 0:
                    if expr_str is not None:
                        if c == "\\" and k + 1 < n:
                            if cleaned[k + 1] == "\n":
                                line += 1
                            k += 2
                            continue
                        if c == expr_str:
                            expr_str = None
                        k += 1
                        continue
                    if c in ("'", '"', "`"):
                        expr_str = c
                        k += 1
                        continue
                    if c == "{":
                        brace_depth += 1
                        k += 1
                        continue
                    if c == "}":
                        brace_depth -= 1
                        if brace_depth == 0 and capture_attr is not None:
                            expr_body = cleaned[capture_start : k + 1]
                            if capture_attr in ("classname", "class"):
                                extracted = _extract_expr_strings(expr_body)
                                attrs[capture_attr] = extracted if extracted else "{expr}"
                            elif capture_attr == "style":
                                attrs["style_obj"] = expr_body
                            capture_attr = None
                        k += 1
                        continue
                    k += 1
                    continue
                if c == "{":
                    probe = cleaned[k + 1 :].lstrip()
                    if probe.startswith("..."):
                        has_spread = True
                    brace_depth = 1
                    k += 1
                    continue
                if c == ">":
                    k += 1
                    break
                if c == "/" and k + 1 < n and cleaned[k + 1] == ">":
                    self_closing = True
                    k += 2
                    break
                if c.isalpha() or c in ("_", "-"):
                    a_start = k
                    while k < n and (cleaned[k].isalnum() or cleaned[k] in ("_", "-", ":")):
                        k += 1
                    attr_name = cleaned[a_start:k].lower()
                    while k < n and cleaned[k] in " 	":
                        k += 1
                    if k < n and cleaned[k] == "=":
                        k += 1
                        while k < n and cleaned[k] in " 	":
                            k += 1
                        if k < n and cleaned[k] in ("'", '"'):
                            qv = cleaned[k]
                            k += 1
                            v_start = k
                            while k < n and cleaned[k] != qv:
                                if cleaned[k] == "\n":
                                    line += 1
                                k += 1
                            attrs[attr_name] = cleaned[v_start:k]
                            k += 1
                            continue
                        if k < n and cleaned[k] == "{":
                            attrs[attr_name] = "{expr}"
                            capture_attr = (
                                attr_name if attr_name in ("classname", "class", "style") else None
                            )
                            capture_start = k
                            brace_depth = 1
                            k += 1
                            continue
                    else:
                        if attr_name == "extends":
                            is_ts_generic = True
                        attrs[attr_name] = ""
                        continue
                k += 1
            if not is_ts_generic:
                tags.append((tag_name.lower(), attrs, tag_line, False, self_closing, has_spread))
            i = k
            continue
        i += 1
    return tags


def _check_jsx_file(
    text: str,
    rel_file: str,
    messages: dict[str, str],
    extra_scroll_wrappers: set[str] | None = None,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    findings: list[UiFinding] = []
    unknowns: list[UiFinding] = []
    wrappers = extra_scroll_wrappers or set()
    stack: list[tuple[str, bool]] = []
    for tag, attrs, line_no, is_close, self_closing, has_spread in _extract_jsx_tags(text):
        if is_close:
            for idx in range(len(stack) - 1, -1, -1):
                if stack[idx][0] == tag:
                    del stack[idx:]
                    break
            continue
        ancestor_guarded = any(g for _, g in stack)
        fi, ui = _check_interaction_attrs(
            tag, attrs, rel_file, line_no, messages, has_spread=has_spread
        )
        findings.extend(fi)
        unknowns.extend(ui)
        if tag == "img" and "alt" not in attrs:
            if has_spread:
                unknowns.append(
                    UiFinding(
                        "UI_IMG_MISSING_ALT",
                        "unknown",
                        rel_file,
                        line_no,
                        messages["UI_IMG_MISSING_ALT"],
                        "<img {...spread}>",
                    )
                )
            else:
                findings.append(
                    UiFinding(
                        "UI_IMG_MISSING_ALT",
                        "error",
                        rel_file,
                        line_no,
                        messages["UI_IMG_MISSING_ALT"],
                        "<img>",
                    )
                )
        class_val = attrs.get("classname") or attrs.get("class")
        tokens = class_val.split() if class_val and class_val != "{expr}" else []
        if tokens:
            f_tok, u_tok = _check_class_tokens(
                tokens,
                rel_file,
                line_no,
                messages,
                ancestor_has_overflow_guard=ancestor_guarded,
                defined_css_vars=defined_css_vars,
            )
            findings.extend(f_tok)
            unknowns.extend(u_tok)
        style_obj = attrs.get("style_obj")
        if style_obj:
            css_snip = _jsx_style_obj_to_css(style_obj)
            if css_snip:
                f_css, u_css = _check_css_text(
                    css_snip,
                    rel_file,
                    line_no,
                    messages,
                    wrapped_classes={"__inline__"} if ancestor_guarded else set(),
                    defined_css_vars=defined_css_vars,
                )
                findings.extend(f_css)
                unknowns.extend(u_css)
        base_toks = {t.split(":")[-1].strip("!") for t in tokens}
        is_wrapper = bool(base_toks & (OVERFLOW_GUARD_TW | wrappers))
        if not self_closing and tag not in VOID_TAGS:
            stack.append((tag, is_wrapper))
    if (
        len(text.splitlines()) > 250
        and ("fetch(" in text or "axios." in text)
        and ("useEffect(" in text or "useState(" in text)
    ):
        findings.append(
            UiFinding(
                "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
                "warning",
                rel_file,
                1,
                messages.get(
                    "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
                    "Component >250 lines mixes fetch, state hooks, and JSX",
                ),
                f"{len(text.splitlines())} lines mixing fetch, state hooks, and JSX",
            )
        )
    f_js, u_js = _check_script_ui_lines(text, rel_file, messages, is_jsx=True)
    findings.extend(f_js)
    unknowns.extend(u_js)
    return findings, unknowns


def _extract_vue_templates(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    tag_re = re.compile(r"<(/?)template\b[^>]*>", re.IGNORECASE)
    depth = 0
    start_body = 0
    base_line = 1
    for m in tag_re.finditer(text):
        is_close = bool(m.group(1))
        if not is_close:
            if depth == 0:
                start_body = m.end()
                base_line = text[:start_body].count("\n") + 1
            depth += 1
        elif depth > 0:
            depth -= 1
            if depth == 0:
                out.append((base_line, text[start_body : m.start()]))
    return out


def _check_vue_file(
    text: str,
    rel_file: str,
    messages: dict[str, str],
    extra_scroll_wrappers: set[str] | None = None,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    findings: list[UiFinding] = []
    unknowns: list[UiFinding] = []
    local_wrappers = set(extra_scroll_wrappers or set())
    local_vars = dict(defined_css_vars or {})
    style_blocks: list[tuple[int, str]] = []
    for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", text, re.DOTALL | re.IGNORECASE):
        base_line = text[: m.start(1)].count("\n") + 1
        body = m.group(1)
        style_blocks.append((base_line, body))
        blocks = _iter_css_blocks(body, base_line)
        local_wrappers |= _collect_scroll_wrapper_classes(blocks)
        for blk in blocks:
            for _b_ln, b_prop, b_val in blk.decls:
                if b_prop.startswith("--") and b_val.strip():
                    local_vars[b_prop.lower()] = b_val.strip().lower()

    class_wrap_states: dict[str, list[bool]] = {}
    for base_line, tpl in _extract_vue_templates(text):
        col = _TemplateCollector(base_line=base_line, scroll_wrapper_classes=local_wrappers)
        col.feed(tpl)
        for cls, states in col.class_wrap_states.items():
            class_wrap_states.setdefault(cls, []).extend(states)
        f_tpl, u_tpl = _check_template_html(
            tpl,
            rel_file,
            base_line,
            messages,
            local_wrappers,
            defined_css_vars=local_vars,
        )
        findings.extend(f_tpl)
        unknowns.extend(u_tpl)

    wrapped_classes = {cls for cls, states in class_wrap_states.items() if states and all(states)}
    for base_line, body in style_blocks:
        f_css, u_css = _check_css_text(
            body,
            rel_file,
            base_line,
            messages,
            wrapped_classes=wrapped_classes,
            extra_scroll_wrappers=local_wrappers,
            defined_css_vars=local_vars,
        )
        findings.extend(f_css)
        unknowns.extend(u_css)
    f_js, u_js = _check_script_ui_lines(text, rel_file, messages, is_jsx=False)
    findings.extend(f_js)
    unknowns.extend(u_js)
    if (
        len(text.splitlines()) > 250
        and re.search(r"<script\b", text, re.I)
        and re.search(r"<template\b", text, re.I)
        and any(tok in text for tok in ("fetch(", "axios.", "useFetch(", "$fetch("))
        and any(tok in text for tok in ("ref(", "reactive(", "onMounted(", "watch(", "data()"))
    ):
        findings.append(
            UiFinding(
                "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
                "warning",
                rel_file,
                1,
                messages.get(
                    "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
                    "Component >250 lines mixes fetch, state hooks, and JSX",
                ),
                f"{len(text.splitlines())} lines mixing fetch, state, and Vue template",
            )
        )
    return findings, unknowns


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


_SANITIZE_GUARD_RE = re.compile(
    r"\b(?:DOMPurify\.sanitize|sanitizeHtml|sanitize)\s*\(", re.IGNORECASE
)
_DANGEROUS_HTML_RE = re.compile(r"(?:dangerouslySetInnerHTML\b|\bv-html\b|\.innerHTML\s*=)")
_STATIC_INNER_HTML_RE = re.compile(
    r"""\.innerHTML\s*=\s*(?:(['"])(?:\\.|(?!\1).)*\1|``)\s*(?=;|</script>|$)"""
)
_TW_ESCAPED_LITERAL_RE = re.compile(r"""(['"`])[^'"`\n]*\\\\_\\\\_[^'"`\n]*\1""")
_NONDET_JSX_RE = re.compile(
    r"\{[^}\n]*(?:\bDate\.now\s*\(|\bnew\s+Date\s*\(\s*\)|\bMath\.random\s*\(|\bcrypto\.randomUUID\s*\()[^}\n]*\}"
)
_OBJECT_LITERAL_NONDET_RE = re.compile(
    r"\{[^}?\n]*\b\w+\s*:\s*[^}\n]*(?:\bDate\.now\s*\(|\bnew\s+Date\s*\(\s*\)|\bMath\.random\s*\(|\bcrypto\.randomUUID\s*\()[^}\n]*\}"
)
_STR_LITERAL_RE = re.compile(r"""(['"])([^'"\n]{3,200})\1""")
_TW_LIKELY_TOKEN_RE = re.compile(
    r"\b(?:transition-all|transition-\[|scale-0|scale-\[0|whitespace-nowrap|"
    r"(?:m|p|mt|mb|ml|mr|mx|my|pt|pb|pl|pr|px|py|gap)-\[\d+px\]|border-l-4)\b"
)


def _check_script_ui_lines(
    text: str,
    rel_file: str,
    messages: dict[str, str],
    *,
    is_jsx: bool = False,
    scan_class_strings: bool = False,
    defined_css_vars: dict[str, str] | None = None,
) -> tuple[list[UiFinding], list[UiFinding]]:
    findings: list[UiFinding] = []
    unknowns: list[UiFinding] = []
    lines = text.splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//"):
            continue
        prev_line = lines[idx - 2] if idx >= 2 else ""
        if _DANGEROUS_HTML_RE.search(line):
            inner_matches = list(re.finditer(r"\.innerHTML\s*=", line))
            is_static_inner_html = bool(
                inner_matches
                and "dangerouslySetInnerHTML" not in line
                and "v-html" not in line
                and all(_STATIC_INNER_HTML_RE.match(line, m.start()) for m in inner_matches)
            )
            if not is_static_inner_html and not (
                _SANITIZE_GUARD_RE.search(line) or _SANITIZE_GUARD_RE.search(prev_line)
            ):
                findings.append(
                    UiFinding(
                        "UI_DANGEROUS_HTML_SINK",
                        "error",
                        rel_file,
                        idx,
                        messages.get(
                            "UI_DANGEROUS_HTML_SINK",
                            "Unsanitized HTML sink (dangerouslySetInnerHTML / v-html / innerHTML)",
                        ),
                        stripped[:80],
                    )
                )
        if _TW_ESCAPED_LITERAL_RE.search(line):
            findings.append(
                UiFinding(
                    "UI_TW_ESCAPED_CLASS_LITERAL",
                    "error",
                    rel_file,
                    idx,
                    messages.get(
                        "UI_TW_ESCAPED_CLASS_LITERAL",
                        "Double-escaped class literal in JS/TS string breaks Tailwind v4 scanner",
                    ),
                    stripped[:80],
                )
            )
        if is_jsx and _NONDET_JSX_RE.search(line) and not _OBJECT_LITERAL_NONDET_RE.search(line):
            findings.append(
                UiFinding(
                    "UI_NONDETERMINISTIC_RENDER",
                    "warning",
                    rel_file,
                    idx,
                    messages.get(
                        "UI_NONDETERMINISTIC_RENDER",
                        "Non-deterministic Date/random call in JSX render risks hydration mismatch",
                    ),
                    stripped[:80],
                )
            )
        if scan_class_strings:
            for sm in _STR_LITERAL_RE.finditer(line):
                lit = sm.group(2)
                if _TW_LIKELY_TOKEN_RE.search(lit):
                    f_tok, u_tok = _check_class_tokens(
                        lit.split(),
                        rel_file,
                        idx,
                        messages,
                        defined_css_vars=defined_css_vars,
                    )
                    findings.extend(f_tok)
                    unknowns.extend(u_tok)
        if re.search(
            r"\b(?:e|ev|event|evt)\.key\s*===?\s*[\x27\x22]Enter[\x27\x22]|\bkeyCode\s*===?\s*13\b",
            line,
        ) and not re.search(
            r"(?:[\x27\x22](?:\s|Space|Spacebar)[\x27\x22]\s*\|\|\s*"
            r"(?:e|ev|event|evt)\.key\s*===?\s*[\x27\x22]Enter[\x27\x22]"
            r"|[\x27\x22]Enter[\x27\x22]\s*\|\|\s*"
            r"(?:e|ev|event|evt)\.key\s*===?\s*[\x27\x22](?:\s|Space|Spacebar)[\x27\x22])",
            line,
        ):
            win = chr(10).join(lines[max(0, idx - 6) : min(len(lines), idx + 5)])
            if re.search(
                r"\b(?:submit|send|create|generate|confirm|search|preventDefault|handleSubmit|onSubmit|onSend)\b",
                win,
                re.I,
            ) and not re.search(r"isComposing|229", win):
                findings.append(
                    UiFinding(
                        "UI_IME_ENTER_UNSAFE",
                        "error",
                        rel_file,
                        idx,
                        messages.get(
                            "UI_IME_ENTER_UNSAFE", "Enter key handler missing IME isComposing guard"
                        ),
                        stripped[:80],
                    )
                )
        if re.search(
            r"clipboardData\s*(?:\?\.)?\s*getData\s*\(\s*[\x27\x22]text/html[\x27\x22]", line
        ):
            win = chr(10).join(lines[max(0, idx - 2) : min(len(lines), idx + 10)])
            if re.search(
                r"(?:innerHTML|dangerouslySetInnerHTML|v-html|insertAdjacentHTML|insertHTML)", win
            ) and not _SANITIZE_GUARD_RE.search(win):
                findings.append(
                    UiFinding(
                        "UI_PASTE_UNSANITIZED_HTML",
                        "error",
                        rel_file,
                        idx,
                        messages.get(
                            "UI_PASTE_UNSANITIZED_HTML", "Pasted HTML inserted without sanitization"
                        ),
                        stripped[:80],
                    )
                )
    if re.search(r"\b(?:KeepAlive|onActivated|onDeactivated)\b", text) and re.search(
        r"\b(?:onMounted|useEffect)\b", text
    ):
        for idx, line in enumerate(lines, start=1):
            if re.search(
                r"\b(?:setInterval|addEventListener|requestAnimationFrame|new\s+WebSocket|new\s+EventSource)\b",
                line,
            ):
                if not re.search(
                    r"\b(?:onDeactivated|clearInterval|removeEventListener|cancelAnimationFrame|\.close\()",
                    text,
                ):
                    findings.append(
                        UiFinding(
                            "UI_KEEPALIVE_UNGATED_EFFECT",
                            "error",
                            rel_file,
                            idx,
                            messages.get(
                                "UI_KEEPALIVE_UNGATED_EFFECT",
                                "KeepAlive effect lacks deactivation/cleanup guard",
                            ),
                            line.strip()[:80],
                        )
                    )
                    break
    for m_inp in re.finditer(r"<input\b[^>]*>", text, re.I | re.S):
        tag = m_inp.group(0)
        if re.search(r'\btype\s*=\s*["\']number["\']', tag, re.I) and re.search(
            r"\b(?:amount|price|money|currency|cents|total|payment|pay|fee|cost|balance)\b",
            tag,
            re.I,
        ):
            findings.append(
                UiFinding(
                    "UI_HIGH_RISK_FORM_GUARD",
                    "error",
                    rel_file,
                    text[: m_inp.start()].count("\n") + 1,
                    messages.get(
                        "UI_HIGH_RISK_FORM_GUARD",
                        "Unsafe type='number' on money input or disabled={loading}",
                    ),
                    tag.splitlines()[0].strip()[:80],
                )
            )
    for m_btn in re.finditer(r"<button\b[^>]*>", text, re.I | re.S):
        tag = m_btn.group(0)
        if (
            re.search(
                r"\bdisabled\s*=\s*\{[^}]*\b(?:loading|isLoading|isSubmitting|submitting|pending|isPending)\b[^}]*\}",
                tag,
                re.I,
            )
            and not re.search(r"\baria-(?:disabled|busy)\b", tag, re.I)
        ):
            findings.append(
                UiFinding(
                    "UI_HIGH_RISK_FORM_GUARD",
                    "error",
                    rel_file,
                    text[: m_btn.start()].count("\n") + 1,
                    messages.get(
                        "UI_HIGH_RISK_FORM_GUARD",
                        "Unsafe type='number' on money input or disabled={loading}",
                    ),
                    tag.splitlines()[0].strip()[:80],
                )
            )
    return findings, unknowns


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
        findings = []
        unknowns = []
        warnings_list: list[UiFinding] = []
        for path in ui_files:
            rel_str = path.relative_to(target).as_posix()
            f_file, u_file = _check_file_full(
                path,
                rel_str,
                messages,
                wrapped_classes=wrapped_classes,
                extra_scroll_wrappers=scroll_wrappers,
                defined_css_vars=defined_css_vars,
            )
            findings.extend(f for f in f_file if f.severity != "warning")
            warnings_list.extend(f for f in f_file if f.severity == "warning")
            unknowns.extend(u_file)
            if doctrine:
                warnings_list.extend(_check_doctrine_file(path, rel_str))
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
