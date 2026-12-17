from __future__ import annotations

import ast
import math
import re

from ui_constants import (
    _HOVER_SHIFT_CSS_PROPS,
    CLASS_SELECTOR_RE,
    CSS_DURATION_RE,
    CSS_TIMING_KEYWORDS,
    CSS_VAR_REF_RE,
    OVERFLOW_GUARD_VALUES,
    REDUCED_MOTION_RE,
    REFLOW_PROPS,
    SAFE_BIN_OPS,
    SAFE_UNARY_OPS,
    SCALE_FN_CSS_RE,
    TW_DURATION_ARB_RE,
    CssBlock,
    UiFinding,
)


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

