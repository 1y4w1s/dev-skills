from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

_CONTROL_KEYWORDS = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "switch",
        "match",
        "catch",
        "return",
        "typeof",
        "sizeof",
        "assert",
        "synchronized",
        "throw",
        "yield",
        "await",
        "delete",
        "new",
        "case",
        "default",
        "select",
        "range",
        "defer",
        "go",
    }
)

_DECL_KEYWORDS = frozenset({"fn", "func", "function", "def", "class", "struct", "enum", "trait"})

_RUST_EVENT_LOOP_METHODS = frozenset(
    {"try_recv", "recv", "recv_timeout", "recv_async", "next_event", "poll"}
)


@dataclass(frozen=True, slots=True)
class Token:
    kind: str  # IDENT | PUNCT | OP | NUM
    value: str
    line: int
    start: int = 0
    end: int = 0


def _skip_rust_raw_string(src: str, pos: int, line: int) -> tuple[int, int] | None:
    n = len(src)
    i = pos
    if i < n and src[i] == "b":
        i += 1
    if i >= n or src[i] != "r":
        return None
    i += 1
    hashes = 0
    while i < n and src[i] == "#":
        hashes += 1
        i += 1
    if i >= n or src[i] != '"':
        return None
    i += 1
    closing = '"' + ("#" * hashes)
    end = src.find(closing, i)
    if end == -1:
        return n, line + src.count("\n", pos, n)
    end_pos = end + len(closing)
    return end_pos, line + src.count("\n", pos, end_pos)


def _skip_rust_char_or_lifetime(src: str, pos: int, line: int) -> tuple[int, int]:
    """Skip a Rust char literal ('a', '\\n', '\\x7f', '\\u{1f}') without eating lifetimes ('a)."""
    n = len(src)
    if pos + 2 < n and src[pos + 1] == "\\":
        i = pos + 2
        if i < n:
            i += 1
        while i < n and src[i] != "'" and src[i] != "\n" and (i - pos) <= 12:
            i += 1
        if i < n and src[i] == "'":
            return i + 1, line
    if pos + 2 < n and src[pos + 1] != "'" and src[pos + 1] != "\n" and src[pos + 2] == "'":
        return pos + 3, line
    # Lifetime token like 'a or 'static — consume ' and identifier
    i = pos + 1
    while i < n and (src[i].isalnum() or src[i] == "_"):
        i += 1
    return i, line


_TOK_COMMON_BODY = (
    r"(?P<NL>\n)"
    r"|[ \t\r\f\v]+"
    r"|//[^\n]*"
    r"|/\*[\s\S]*?(?:\*/|$)"
    r'|"(?:\\[\s\S]|[^"\\])*(?:"|$)'
    r"|'(?:\\[\s\S]|[^'\\])*(?:'|$)"
)
_TOK_TAIL_IDENT_STD = (
    r"|(?P<IDENT>[^\W\d]\w*)"
    r"|(?P<NUM>\d[\w.]*)"
    r"|(?P<PUNCT2>::)"
    r"|(?P<OP2>->|=>|:=|&&|\|\||==|!=|<=|>=)"
    r"|(?P<PUNCT>[{}()\[\];,.:<>])"
    r"|(?P<OP>.)"
)
_TOK_TAIL_IDENT_JS = (
    r"|(?P<IDENT>(?:[^\W\d]|\$)(?:\w|\$)*)"
    r"|(?P<NUM>\d[\w.]*)"
    r"|(?P<PUNCT2>::)"
    r"|(?P<OP2>->|=>|:=|&&|\|\||==|!=|<=|>=)"
    r"|(?P<PUNCT>[{}()\[\];,.:<>])"
    r"|(?P<OP>.)"
)
_TOKEN_RE_JS = re.compile(_TOK_COMMON_BODY + r"|`(?:\\[\s\S]|[^`\\])*(?:`|$)" + _TOK_TAIL_IDENT_JS)
_TOKEN_RE_GO = re.compile(_TOK_COMMON_BODY + r"|`[^`]*(?:`|$)" + _TOK_TAIL_IDENT_STD)
_TOKEN_RE_GENERIC = re.compile(_TOK_COMMON_BODY + _TOK_TAIL_IDENT_STD)


def _tokenize_regex(source: str, pattern: re.Pattern[str]) -> list[Token]:
    tokens: list[Token] = []
    append = tokens.append
    line = 1
    for m in pattern.finditer(source):
        kind = m.lastgroup
        if kind is None:
            s = m.group(0)
            if "\n" in s:
                line += s.count("\n")
        elif kind == "NL":
            line += 1
        elif kind == "PUNCT2":
            append(Token("PUNCT", "::", line, m.start(), m.end()))
        elif kind == "OP2":
            append(Token("OP", m.group(0), line, m.start(), m.end()))
        else:
            append(Token(kind, m.group(0), line, m.start(), m.end()))
    return tokens


def tokenize(source: str, lang: str = "generic") -> list[Token]:
    """Single-pass O(N) lexical tokenizer ignoring comments and string literals."""
    if lang != "rust":
        if lang in {"js", "ts", "javascript", "typescript"}:
            return _tokenize_regex(source, _TOKEN_RE_JS)
        if lang == "go":
            return _tokenize_regex(source, _TOKEN_RE_GO)
        return _tokenize_regex(source, _TOKEN_RE_GENERIC)
    tokens: list[Token] = []
    n = len(source)
    i = 0
    line = 1
    is_rust = True
    is_go = False
    is_js = False

    while i < n:
        ch = source[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch in " \t\r\f\v":
            i += 1
            continue
        # Line comment //
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            nl = source.find("\n", i + 2)
            if nl == -1:
                break
            i = nl + 1
            line += 1
            continue
        # Block comment /* ... */ (nested in Rust)
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            i += 2
            depth = 1
            while i < n and depth > 0:
                if is_rust and source[i] == "/" and i + 1 < n and source[i + 1] == "*":
                    depth += 1
                    i += 2
                    continue
                if source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    depth -= 1
                    i += 2
                    continue
                if source[i] == "\n":
                    line += 1
                i += 1
            continue
        # Rust raw string r#"..."# / br#"..."#
        if is_rust and ch in ("r", "b"):
            raw_res = _skip_rust_raw_string(source, i, line)
            if raw_res is not None:
                i, line = raw_res
                continue
        # Double-quoted string
        if ch == '"':
            i += 1
            while i < n:
                c = source[i]
                if c == "\\":
                    if i + 1 < n and source[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == "\n":
                    line += 1
                if c == '"':
                    i += 1
                    break
                i += 1
            continue
        # Single-quoted string / char / Rust lifetime
        if ch == "'":
            if is_rust:
                i, line = _skip_rust_char_or_lifetime(source, i, line)
                continue
            i += 1
            while i < n:
                c = source[i]
                if c == "\\":
                    if i + 1 < n and source[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == "\n":
                    line += 1
                if c == "'":
                    i += 1
                    break
                i += 1
            continue
        # Backtick raw/template string (Go, JS/TS)
        if ch == "`" and (is_go or is_js):
            i += 1
            while i < n:
                c = source[i]
                if is_js and c == "\\":
                    if i + 1 < n and source[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == "\n":
                    line += 1
                if c == "`":
                    i += 1
                    break
                i += 1
            continue
        # Identifier
        if ch.isalpha() or ch == "_" or (is_js and ch == "$"):
            start = i
            i += 1
            while i < n and (
                source[i].isalnum() or source[i] == "_" or (is_js and source[i] == "$")
            ):
                i += 1
            tokens.append(Token("IDENT", source[start:i], line, start, i))
            continue
        # Number
        if ch.isdigit():
            start = i
            i += 1
            while i < n and (source[i].isalnum() or source[i] in "._"):
                i += 1
            tokens.append(Token("NUM", source[start:i], line, start, i))
            continue
        # Two-char punctuation / operators
        if i + 1 < n:
            two = source[i : i + 2]
            if two == "::":
                tokens.append(Token("PUNCT", "::", line, i, i + 2))
                i += 2
                continue
            if two in ("->", "=>", ":=", "&&", "||", "==", "!=", "<=", ">="):
                tokens.append(Token("OP", two, line, i, i + 2))
                i += 2
                continue
        if ch in "{}()[];,.:<>":
            tokens.append(Token("PUNCT", ch, line, i, i + 1))
        else:
            tokens.append(Token("OP", ch, line, i, i + 1))
        i += 1

    return tokens


def _match_balanced(
    tokens: Sequence[Token], start_idx: int, open_ch: str, close_ch: str
) -> int:
    """Return index of matching close_ch for tokens[start_idx] == open_ch, or -1."""
    depth = 0
    for idx in range(start_idx, len(tokens)):
        v = tokens[idx].value
        if v == open_ch:
            depth += 1
        elif v == close_ch:
            depth -= 1
            if depth == 0:
                return idx
    return -1


def _is_rust_impl_for(tokens: Sequence[Token], for_idx: int) -> bool:
    """True when `for` belongs to an `impl ... for Type {` header rather than a loop."""
    if for_idx + 1 < len(tokens) and tokens[for_idx + 1].value == "<":
        return True
    # Walk backwards to previous statement boundary (; { }) looking for `impl`
    brace_d = 0
    paren_d = 0
    for j in range(for_idx - 1, -1, -1):
        v = tokens[j].value
        if v == "}":
            brace_d += 1
        elif v == "{":
            if brace_d == 0:
                return False
            brace_d -= 1
        elif v == ")":
            paren_d += 1
        elif v == "(":
            if paren_d > 0:
                paren_d -= 1
        elif brace_d == 0 and paren_d == 0:
            if v == ";":
                return False
            if tokens[j].kind == "IDENT" and v == "impl":
                return True
    return False


def _is_rust_event_while(hdr: Sequence[Token]) -> bool:
    if len(hdr) < 3 or hdr[0].value != "while" or hdr[1].value != "let":
        return False
    for idx, tok in enumerate(hdr):
        if (
            tok.kind == "IDENT"
            and tok.value in _RUST_EVENT_LOOP_METHODS
            and idx > 0
            and hdr[idx - 1].value == "."
            and idx + 1 < len(hdr)
            and hdr[idx + 1].value == "("
        ):
            return True
    return False


def iter_loop_bodies(
    source: str, lang: str
) -> Iterator[tuple[list[Token], list[Token]]]:
    """Yield (header_tokens, body_tokens) for every real for/while loop in source."""
    tokens = tokenize(source, lang=lang)
    n = len(tokens)
    i = 0
    while i < n:
        tok = tokens[i]
        if tok.kind != "IDENT":
            i += 1
            continue
        if lang == "rust" and tok.value in ("for", "while"):
            if tok.value == "for" and _is_rust_impl_for(tokens, i):
                i += 1
                continue
            # Scan header until `{` at paren/bracket depth 0
            j = i + 1
            p_depth = 0
            b_depth = 0
            has_in = False
            while j < n:
                v = tokens[j].value
                if v == "(":
                    p_depth += 1
                elif v == ")" and p_depth > 0:
                    p_depth -= 1
                elif v == "[":
                    b_depth += 1
                elif v == "]" and b_depth > 0:
                    b_depth -= 1
                elif p_depth == 0 and b_depth == 0:
                    if v == ";":
                        j = n
                        break
                    if v == "{" and (tok.value == "while" or has_in):
                        break
                    if tokens[j].kind == "IDENT" and v == "in":
                        has_in = True
                j += 1
            if j < n and tokens[j].value == "{":
                hdr = tokens[i:j]
                end_b = _match_balanced(tokens, j, "{", "}")
                if end_b != -1:
                    if not (tok.value == "while" and _is_rust_event_while(hdr)):
                        yield hdr, tokens[j + 1 : end_b]
                    i += 1
                    continue
        elif lang == "go" and tok.value == "for":
            j = i + 1
            p_depth = 0
            b_depth = 0
            while j < n:
                v = tokens[j].value
                if v == "(":
                    p_depth += 1
                elif v == ")" and p_depth > 0:
                    p_depth -= 1
                elif v == "[":
                    b_depth += 1
                elif v == "]" and b_depth > 0:
                    b_depth -= 1
                elif p_depth == 0 and b_depth == 0 and v == "{":
                    break
                j += 1
            if j < n and tokens[j].value == "{":
                hdr = tokens[i:j]
                end_b = _match_balanced(tokens, j, "{", "}")
                if end_b != -1:
                    yield hdr, tokens[j + 1 : end_b]
                    i += 1
                    continue
        elif lang in ("java", "js", "ts", "javascript", "typescript") and tok.value in (
            "for",
            "while",
        ):
            paren_idx = i + 1
            if (
                lang in ("js", "ts", "javascript", "typescript")
                and tok.value == "for"
                and paren_idx < n
                and tokens[paren_idx].value == "await"
            ):
                paren_idx += 1
            if paren_idx < n and tokens[paren_idx].value == "(":
                close_p = _match_balanced(tokens, paren_idx, "(", ")")
                if close_p != -1 and close_p + 1 < n and tokens[close_p + 1].value == "{":
                    end_b = _match_balanced(tokens, close_p + 1, "{", "}")
                    if end_b != -1:
                        yield tokens[i : close_p + 1], tokens[close_p + 2 : end_b]
                        i += 1
                        continue
        i += 1


def iter_calls_in_tokens(
    tokens: Sequence[Token], *, lang: str = "generic"
) -> Iterator[tuple[str, int]]:
    """Yield (qualified_name, line) for call expressions in a token slice, skipping declarations."""
    n = len(tokens)
    for idx in range(n - 1):
        tok = tokens[idx]
        if tok.kind != "IDENT" or tokens[idx + 1].value != "(":
            continue
        if tok.value in _CONTROL_KEYWORDS:
            continue
        # Skip function/method declarations (`fn foo(`, `func foo(`, `function foo(`)
        if idx > 0 and tokens[idx - 1].kind == "IDENT" and tokens[idx - 1].value in _DECL_KEYWORDS:
            continue
        # Check for qualified call `recv.method(` or `mod::func(`
        if idx >= 2 and tokens[idx - 1].value in (".", "::") and tokens[idx - 2].kind == "IDENT":
            # Skip `fn recv::foo(` or `struct.field` edge cases
            if (
                idx >= 3
                and tokens[idx - 3].kind == "IDENT"
                and tokens[idx - 3].value in _DECL_KEYWORDS
            ):
                continue
            qname = f"{tokens[idx - 2].value}.{tok.value}"
            yield qname, tok.line
            continue
        # Skip Java method declarations: `<Type> name(...) {` or `throws ... {`
        if lang == "java" and idx > 0 and tokens[idx - 1].kind == "IDENT":
            close_p = _match_balanced(tokens, idx + 1, "(", ")")
            if close_p != -1 and close_p + 1 < n and tokens[close_p + 1].value in ("{", "throws"):
                continue
        yield tok.value, tok.line


def max_brace_nesting(source: str, lang: str = "generic") -> int:
    """Exact maximum `{` brace nesting depth ignoring strings and comments."""
    depth = 0
    peak = 0
    for tok in tokenize(source, lang=lang):
        if tok.value == "{":
            depth += 1
            if depth > peak:
                peak = depth
        elif tok.value == "}" and depth > 0:
            depth -= 1
    return peak


def iter_awaited_calls_in_tokens(tokens: Sequence[Token]) -> Iterator[tuple[str, int]]:
    """Yield (dotted_callee, line) for JS/TS `await callee(...)` expressions."""
    n = len(tokens)
    for idx in range(n - 2):
        tok = tokens[idx]
        if tok.kind != "IDENT" or tok.value != "await":
            continue
        j = idx + 1
        if j >= n or tokens[j].kind != "IDENT":
            continue
        parts = [tokens[j].value]
        j += 1
        while j + 1 < n and tokens[j].value == "." and tokens[j + 1].kind == "IDENT":
            parts.append(tokens[j + 1].value)
            j += 2
        if j < n and tokens[j].value == "(":
            yield ".".join(parts), tok.line


def _scan_masked(source: str, lang: str, *, mask_comments: bool, mask_strings: bool) -> str:
    """Single-pass O(N) masker preserving exact line numbers (and offsets when mask_strings)."""
    out: list[str] = []
    n = len(source)
    i = 0
    is_rust = lang == "rust"
    is_go = lang == "go"
    is_js = lang in {"js", "ts", "javascript", "typescript"}

    def _emit_masked(seg: str) -> None:
        out.append("".join("\n" if c == "\n" else " " for c in seg))

    while i < n:
        ch = source[i]
        # Line comment //
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            nl = source.find("\n", i + 2)
            end = n if nl == -1 else nl
            seg = source[i:end]
            if mask_comments:
                out.append(" " * len(seg))
            else:
                out.append(seg)
            i = end
            continue
        # Block comment /* ... */ (nested in Rust)
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            start = i
            i += 2
            depth = 1
            while i < n and depth > 0:
                if is_rust and source[i] == "/" and i + 1 < n and source[i + 1] == "*":
                    depth += 1
                    i += 2
                elif source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    i += 1
            seg = source[start:i]
            if mask_comments:
                _emit_masked(seg)
            else:
                out.append(seg)
            continue
        # Rust raw string r#"..."# / br#"..."#
        if is_rust and (
            ch == "r" or (ch == "b" and i + 1 < n and source[i + 1] == "r")
        ):
            raw_res = _skip_rust_raw_string(source, i, 1)
            if raw_res is not None:
                end = raw_res[0]
                seg = source[i:end]
                if mask_strings:
                    _emit_masked(seg)
                else:
                    out.append(seg)
                i = end
                continue
        # Double-quoted string
        if ch == '"':
            start = i
            i += 1
            while i < n:
                c = source[i]
                if c == "\\":
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                i += 1
            seg = source[start:i]
            if mask_strings:
                _emit_masked(seg)
            else:
                out.append(seg)
            continue
        # Backtick raw/template string (Go / JS / TS)
        if ch == "`" and (is_go or is_js):
            start = i
            i += 1
            while i < n:
                c = source[i]
                if is_js and c == "\\":
                    i += 2
                    continue
                if c == "`":
                    i += 1
                    break
                i += 1
            seg = source[start:i]
            if mask_strings:
                _emit_masked(seg)
            else:
                out.append(seg)
            continue
        # Single-quoted literal (or Rust lifetime)
        if ch == "'":
            if is_rust:
                end, _ = _skip_rust_char_or_lifetime(source, i, 1)
                seg = source[i:end]
                is_char_lit = len(seg) >= 3 and seg.endswith("'")
                if mask_strings and is_char_lit:
                    _emit_masked(seg)
                else:
                    out.append(seg)
                i = end
                continue
            start = i
            i += 1
            while i < n:
                c = source[i]
                if c == "\\":
                    i += 2
                    continue
                if c == "'" or c == "\n":
                    if c == "'":
                        i += 1
                    break
                i += 1
            seg = source[start:i]
            if mask_strings:
                _emit_masked(seg)
            else:
                out.append(seg)
            continue
        out.append(ch)
        i += 1

    return "".join(out)


_C_COMMENT_OR_STR_RE = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\x27(?:\\.|[^\x27\\\n])*\x27|`[^`]*`|//[^\n]*|/\*[\s\S]*?\*/'
)
_NON_NL_RE = re.compile(r"[^\n]")


def _replace_c_comment(m: re.Match[str]) -> str:
    s = m.group(0)
    if s[0] in '"\x27`':
        return s
    return _NON_NL_RE.sub(" ", s)


def _replace_c_string(m: re.Match[str]) -> str:
    s = m.group(0)
    if s[0] not in '"\x27`':
        return s
    return _NON_NL_RE.sub(" ", s)


def strip_comments_keep_lines(source: str, lang: str = "generic") -> str:
    """Replace // and /* */ comments with spaces/newlines while keeping strings intact."""
    if "//" not in source and "/*" not in source:
        return source
    if lang != "rust":
        return _C_COMMENT_OR_STR_RE.sub(_replace_c_comment, source)
    return _scan_masked(source, lang, mask_comments=True, mask_strings=False)


def mask_strings_keep_offsets(source: str, lang: str = "generic") -> str:
    """Replace string/char literals with spaces/newlines, preserving offsets and Rust lifetimes."""
    if lang != "rust":
        if '"' not in source and "'" not in source and "`" not in source:
            return source
        return _C_COMMENT_OR_STR_RE.sub(_replace_c_string, source)
    return _scan_masked(source, lang, mask_comments=False, mask_strings=True)
