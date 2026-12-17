from __future__ import annotations

import re
from html.parser import HTMLParser

import lang_lexer
from ui_constants import (
    _HOVER_SHIFT_TW_RE,
    CSS_VAR_REF_RE,
    EXPLICIT_ALT_ATTR_NAMES,
    OFF_SCALE_TW_BASE_RE,
    OFF_SCALE_TW_VAR_RE,
    OVERFLOW_GUARD_TW,
    REFLOW_PROPS,
    SCALE_TW_BASE_RE,
    TRANSITION_ARB_TW_RE,
    UiFinding,
)
from ui_css_scanner import (
    _check_css_text,
    _collect_scroll_wrapper_classes,
    _eval_const_expr,
    _has_css_overflow_guard,
    _has_dynamic_or_unresolved_scale,
    _has_unresolved_calc,
    _is_zero_scale_value,
    _iter_css_blocks,
    _split_tw_variants,
    _tw_has_zero_duration,
)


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
    return lang_lexer.strip_comments_keep_lines(text, lang="js")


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

