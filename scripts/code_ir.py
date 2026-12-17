from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import lang_lexer
from lang_lexer import Token

_JS_LANGS = frozenset({"js", "ts", "javascript", "typescript"})
_NON_FUNC_KEYWORDS = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "switch",
        "catch",
        "synchronized",
        "return",
        "new",
        "throw",
        "case",
        "default",
        "do",
        "try",
        "finally",
        "class",
        "interface",
        "enum",
        "record",
        "struct",
        "match",
    }
)
_ROUTE_METHODS = frozenset(
    {"get", "post", "put", "delete", "patch", "all", "use", "handle", "handlefunc"}
)
_JAVA_ROUTE_ANNOS = frozenset(
    {"GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping", "RequestMapping"}
)
_RUST_ROUTE_ATTRS = frozenset({"get", "post", "put", "delete", "patch", "route"})

_AUTHZ_SEMANTIC_RE = re.compile(
    r"\b(?:current_user|actor_id|owner_id|tenant_id|forbidden|unauthorized|"
    r"StatusForbidden|StatusUnauthorized|HttpStatus\.(?:FORBIDDEN|UNAUTHORIZED)|"
    r"SC_(?:FORBIDDEN|UNAUTHORIZED)|StatusCode::(?:FORBIDDEN|UNAUTHORIZED)|"
    r"AccessDenied(?:Exception)?|SecurityContextHolder)\b"
    r"|@(?:PreAuthorize|Secured|RolesAllowed)\b"
    r"|\.(?:status|sendStatus|WriteHeader)\s*\(\s*40[13]\s*\)"
    r"|\bhttp\.Error\s*\([^)]*,\s*40[13]\s*\)",
    re.I,
)

_TAINT_SOURCE_PATTERNS = (
    re.compile(r"\breq\.(?:query|params|body|headers|cookies)\b"),
    re.compile(r"\brequest\.(?:query|params|body|headers|args|form|json|url)\b", re.I),
    re.compile(r"\b(?:searchParams|URLSearchParams)\b.*\bget\b"),
    re.compile(r"\br\.(?:URL\.Query|FormValue|PostFormValue|PathValue|Header\.Get)\b"),
    re.compile(r"\bc\.(?:Query|Param|DefaultQuery|PostForm|GetHeader|Params|QueryParam)\b"),
    re.compile(r"\b(?:getParameter|getHeader|getQueryString|getPathInfo)\b"),
)

_SANITIZER_CALLS = frozenset(
    {
        "parseInt",
        "parseFloat",
        "Number",
        "Boolean",
        "encodeURIComponent",
        "encodeURI",
        "escape",
        "sanitize",
        "validateUrl",
        "validate_url",
        "isAllowedUrl",
        "allowlist",
        "Clean",
        "Base",
        "basename",
        "Atoi",
        "ParseInt",
        "ParseUint",
        "ParseBool",
        "valueOf",
        "parseLong",
        "UUID",
    }
)

_SINK_MAP: dict[str, str] = {
    # Command execution
    "exec": "cmd",
    "execSync": "cmd",
    "child_process.exec": "cmd",
    "child_process.execSync": "cmd",
    "cp.exec": "cmd",
    "cp.execSync": "cmd",
    "exec.Command": "cmd",
    "exec.CommandContext": "cmd",
    "Command.new": "cmd",
    "Runtime.exec": "cmd",
    # SQL execution
    "db.query": "sql",
    "db.Query": "sql",
    "db.Exec": "sql",
    "pool.query": "sql",
    "conn.query": "sql",
    "stmt.executeQuery": "sql",
    "stmt.executeUpdate": "sql",
    "statement.executeQuery": "sql",
    "statement.executeUpdate": "sql",
    "prisma.$queryRawUnsafe": "sql",
    "prisma.$executeRawUnsafe": "sql",
    # SSRF / outbound HTTP
    "fetch": "ssrf",
    "axios.get": "ssrf",
    "axios.post": "ssrf",
    "axios.request": "ssrf",
    "got": "ssrf",
    "http.Get": "ssrf",
    "http.Post": "ssrf",
    "http.NewRequest": "ssrf",
    "reqwest.get": "ssrf",
    # Code eval
    "eval": "eval",
    "vm.runInNewContext": "eval",
    "vm.runInThisContext": "eval",
    # Path / file access
    "fs.readFile": "path",
    "fs.readFileSync": "path",
    "fs.writeFile": "path",
    "fs.writeFileSync": "path",
    "os.ReadFile": "path",
    "os.Open": "path",
    "fs.read_to_string": "path",
}


@dataclass(frozen=True, slots=True)
class FunctionUnit:
    name: str
    lang: str
    start_line: int
    end_line: int
    body_start: int
    body_end: int
    header_text: str
    body_text: str
    body_tokens: tuple[Token, ...]
    params: tuple[str, ...]
    decorators: tuple[str, ...]
    is_route_handler: bool = False


@dataclass(frozen=True, slots=True)
class TaintFlow:
    sink_kind: str
    sink_call: str
    line: int
    source_var: str
    chain: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DataflowSummary:
    bindings: dict[str, tuple[str, int]]
    tainted_vars: dict[str, tuple[str, ...]]
    flows: tuple[TaintFlow, ...]
    has_authz: bool
    calls: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class FileIRSummary:
    functions: tuple[FunctionUnit, ...]
    dataflows: dict[str, DataflowSummary]
    authz_helpers: frozenset[str]
    sink_helpers: dict[str, tuple[int, str, str]]  # fn_name -> (param_idx, sink_kind, sink_call)
    flows: tuple[TaintFlow, ...]
    sanitizer_helpers: frozenset[str] = frozenset()


def _match_balanced(tokens: Sequence[Token], start_idx: int, open_ch: str, close_ch: str) -> int:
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


def _extract_param_names(param_tokens: Sequence[Token], lang: str) -> tuple[str, ...]:
    """Extract parameter identifier names from a tokenized parameter list."""
    params: list[str] = []
    # Split on top-level commas
    seg: list[Token] = []
    depth = 0

    def _flush() -> None:
        if not seg:
            return
        idents = [t.value for t in seg if t.kind == "IDENT"]
        if not idents:
            return
        if lang == "go":
            # Go: `name Type` or `a, b Type` -> first ident
            params.append(idents[0])
        elif lang == "rust":
            # Rust: `mut name: Type` or `Path(id): Path<u64>`
            for idx, tok in enumerate(seg):
                if tok.kind == "IDENT" and tok.value not in ("mut", "ref", "self"):
                    if idx + 1 < len(seg) and seg[idx + 1].value == "(":
                        # Destructured extractor like Path(id) -> grab inner ident
                        inner = [
                            t.value
                            for t in seg[idx + 2 :]
                            if t.kind == "IDENT" and t.value not in ("mut", "ref")
                        ]
                        if inner:
                            params.append(inner[0])
                            return
                    params.append(tok.value)
                    return
        elif lang == "java":
            # Java: `@Anno Type name` -> last ident
            params.append(idents[-1])
        else:
            # JS/TS: `name: Type = default` -> first ident
            params.append(idents[0])

    for tok in param_tokens:
        if tok.value in ("(", "[", "<", "{"):
            depth += 1
            seg.append(tok)
        elif tok.value in (")", "]", ">", "}"):
            if depth > 0:
                depth -= 1
            seg.append(tok)
        elif tok.value == "," and depth == 0:
            _flush()
            seg = []
        else:
            seg.append(tok)
    _flush()
    return tuple(params)


def _collect_leading_decorators(
    source: str, sig_start_offset: int, lang: str
) -> tuple[str, ...]:
    """Collect Java @Annotations or Rust #[attrs] immediately preceding a function."""
    line_start = source.rfind("\n", 0, sig_start_offset)
    if line_start == -1:
        return ()
    prefix = source[max(0, line_start - 600) : line_start]
    lines = prefix.splitlines()
    collected: list[str] = []
    for raw_ln in reversed(lines):
        ln = raw_ln.strip()
        if not ln or ln.startswith("//"):
            continue
        if lang == "java" and ln.startswith("@"):
            collected.append(ln)
            continue
        if lang == "rust" and ln.startswith("#["):
            collected.append(ln)
            continue
        break
    collected.reverse()
    return tuple(collected)


def extract_functions(source: str, lang: str) -> list[FunctionUnit]:
    """Extract functions, methods, and route handlers with exact `{...}` boundaries."""
    tokens = lang_lexer.tokenize(source, lang=lang)
    n = len(tokens)
    units: list[FunctionUnit] = []
    seen_bodies: set[tuple[int, int]] = set()
    i = 0

    def _add_unit(
        name: str,
        start_tok: Token,
        brace_idx: int,
        end_brace_idx: int,
        param_tokens: Sequence[Token],
        decorators: tuple[str, ...],
        is_route: bool,
    ) -> None:
        b_start = tokens[brace_idx].start
        b_end = tokens[end_brace_idx].end
        if (b_start, b_end) in seen_bodies:
            return
        seen_bodies.add((b_start, b_end))
        units.append(
            FunctionUnit(
                name=name,
                lang=lang,
                start_line=start_tok.line,
                end_line=tokens[end_brace_idx].line,
                body_start=b_start,
                body_end=b_end,
                header_text=source[start_tok.start : b_start].strip(),
                body_text=source[b_start:b_end],
                body_tokens=tuple(tokens[brace_idx + 1 : end_brace_idx]),
                params=_extract_param_names(param_tokens, lang),
                decorators=decorators,
                is_route_handler=is_route,
            )
        )

    while i < n:
        tok = tokens[i]
        if lang == "go" and tok.kind == "IDENT" and tok.value == "func":
            j = i + 1
            # Optional method receiver: func (r *Recv) Name(...)
            if j < n and tokens[j].value == "(":
                close_r = _match_balanced(tokens, j, "(", ")")
                if close_r != -1 and close_r + 1 < n and tokens[close_r + 1].kind == "IDENT":
                    j = close_r + 1
            if j < n and tokens[j].kind == "IDENT":
                fname = tokens[j].value
                p_open = j + 1
            else:
                fname = "<func>"
                p_open = j
            if p_open < n and tokens[p_open].value == "(":
                p_close = _match_balanced(tokens, p_open, "(", ")")
                if p_close != -1:
                    k = p_close + 1
                    p_d = 0
                    while k < n:
                        v = tokens[k].value
                        if v == "(":
                            p_d += 1
                        elif v == ")" and p_d > 0:
                            p_d -= 1
                        elif p_d == 0 and v == "{":
                            break
                        elif p_d == 0 and v == ";":
                            k = n
                            break
                        k += 1
                    if k < n and tokens[k].value == "{":
                        end_b = _match_balanced(tokens, k, "{", "}")
                        if end_b != -1:
                            param_slice = tokens[p_open + 1 : p_close]
                            hdr_str = source[tok.start : tokens[k].start]
                            is_route = (
                                "http.ResponseWriter" in hdr_str
                                or "*gin.Context" in hdr_str
                                or "echo.Context" in hdr_str
                                or "*fiber.Ctx" in hdr_str
                            )
                            _add_unit(fname, tok, k, end_b, param_slice, (), is_route)
            i += 1
            continue

        if lang == "rust" and tok.kind == "IDENT" and tok.value == "fn":
            if i + 1 < n and tokens[i + 1].kind == "IDENT":
                fname = tokens[i + 1].value
                j = i + 2
                # Skip optional generics <...>
                if j < n and tokens[j].value == "<":
                    g_depth = 1
                    j += 1
                    while j < n and g_depth > 0:
                        if tokens[j].value == "<":
                            g_depth += 1
                        elif tokens[j].value == ">":
                            g_depth -= 1
                        j += 1
                if j < n and tokens[j].value == "(":
                    p_close = _match_balanced(tokens, j, "(", ")")
                    if p_close != -1:
                        k = p_close + 1
                        while k < n and tokens[k].value not in ("{", ";"):
                            k += 1
                        if k < n and tokens[k].value == "{":
                            end_b = _match_balanced(tokens, k, "{", "}")
                            if end_b != -1:
                                decs = _collect_leading_decorators(source, tok.start, "rust")
                                is_route = any(
                                    any(f"#[{m}(" in d or f"::{m}(" in d for m in _RUST_ROUTE_ATTRS)
                                    for d in decs
                                )
                                _add_unit(
                                    fname,
                                    tok,
                                    k,
                                    end_b,
                                    tokens[j + 1 : p_close],
                                    decs,
                                    is_route,
                                )
            i += 1
            continue

        if lang == "java" and tok.kind == "IDENT" and tok.value not in _NON_FUNC_KEYWORDS:
            if (
                i + 1 < n
                and tokens[i + 1].value == "("
                and i > 0
                and tokens[i - 1].kind == "IDENT"
                and tokens[i - 1].value not in _NON_FUNC_KEYWORDS
                and tokens[i - 1].value not in ("new", "return", "throw")
            ):
                p_close = _match_balanced(tokens, i + 1, "(", ")")
                if p_close != -1:
                    k = p_close + 1
                    if k < n and tokens[k].kind == "IDENT" and tokens[k].value == "throws":
                        while k < n and tokens[k].value not in ("{", ";"):
                            k += 1
                    if k < n and tokens[k].value == "{":
                        end_b = _match_balanced(tokens, k, "{", "}")
                        if end_b != -1:
                            sig_start = tokens[i - 1]
                            decs = _collect_leading_decorators(source, sig_start.start, "java")
                            is_route = any(
                                any(f"@{ann}" in d for ann in _JAVA_ROUTE_ANNOS) for d in decs
                            )
                            _add_unit(
                                tok.value,
                                sig_start,
                                k,
                                end_b,
                                tokens[i + 2 : p_close],
                                decs,
                                is_route,
                            )
            i += 1
            continue

        if lang in _JS_LANGS:
            # 1) function name(...) { ... }
            if tok.kind == "IDENT" and tok.value == "function":
                j = i + 1
                if j < n and tokens[j].value == "*":
                    j += 1
                if j < n and tokens[j].kind == "IDENT":
                    fname = tokens[j].value
                    p_open = j + 1
                else:
                    fname = "<function>"
                    p_open = j
                if p_open < n and tokens[p_open].value == "(":
                    p_close = _match_balanced(tokens, p_open, "(", ")")
                    if p_close != -1:
                        k = p_close + 1
                        while k < n and tokens[k].value not in ("{", ";"):
                            k += 1
                        if k < n and tokens[k].value == "{":
                            end_b = _match_balanced(tokens, k, "{", "}")
                            if end_b != -1:
                                _add_unit(
                                    fname,
                                    tok,
                                    k,
                                    end_b,
                                    tokens[p_open + 1 : p_close],
                                    (),
                                    False,
                                )
                i += 1
                continue
            # 2) Arrow function: (...) => { ... } (named or route callback)
            if tok.value == "=>" and i + 1 < n and tokens[i + 1].value == "{":
                end_b = _match_balanced(tokens, i + 1, "{", "}")
                if end_b != -1 and i > 0:
                    p_close = i - 1
                    # Skip optional TypeScript return type `: Promise<void>`
                    if tokens[p_close].value != ")":
                        scan_p = p_close
                        while scan_p > 0 and tokens[scan_p].value not in (")", ";", "{", "}"):
                            scan_p -= 1
                        if tokens[scan_p].value == ")":
                            p_close = scan_p
                    param_slice: Sequence[Token] = ()
                    start_tok = tok
                    fname = "<arrow>"
                    is_route = False
                    if tokens[p_close].value == ")":
                        # Find matching '(' backwards
                        d = 0
                        p_open = -1
                        for back in range(p_close, max(-1, p_close - 60), -1):
                            if tokens[back].value == ")":
                                d += 1
                            elif tokens[back].value == "(":
                                d -= 1
                                if d == 0:
                                    p_open = back
                                    break
                        if p_open != -1:
                            param_slice = tokens[p_open + 1 : p_close]
                            start_tok = tokens[p_open]
                            # Check for `const foo = async (...) =>`
                            pre = p_open - 1
                            if pre >= 0 and tokens[pre].value == "async":
                                pre -= 1
                            if (
                                pre >= 1
                                and tokens[pre].value == "="
                                and tokens[pre - 1].kind == "IDENT"
                            ):
                                fname = tokens[pre - 1].value
                                start_tok = tokens[pre - 1]
                            elif pre >= 1 and tokens[pre].value == ",":
                                # Check if inside router.get('/...', async (req, res) => {
                                lb_start = max(0, tokens[p_open].start - 120)
                                lookback = source[lb_start : tokens[p_open].start]
                                m_rt = re.search(
                                    r"\.\s*(get|post|put|delete|patch|all|use)\s*\(",
                                    lookback,
                                    re.I,
                                )
                                if m_rt and m_rt.group(1).lower() in _ROUTE_METHODS:
                                    fname = f"<route:{m_rt.group(1).lower()}>"
                                    is_route = True
                    _add_unit(fname, start_tok, i + 1, end_b, param_slice, (), is_route)
            i += 1
            continue

        i += 1

    return units


def _is_taint_source_expr(expr_text: str) -> bool:
    return any(p.search(expr_text) for p in _TAINT_SOURCE_PATTERNS)


def _has_sanitizer_call(
    rhs_tokens: Sequence[Token],
    extra_sanitizers: set[str] | frozenset[str] = frozenset(),
) -> bool:
    for idx, tok in enumerate(rhs_tokens):
        if (
            tok.kind == "IDENT"
            and idx + 1 < len(rhs_tokens)
            and rhs_tokens[idx + 1].value == "("
        ):
            if tok.value in _SANITIZER_CALLS or tok.value in extra_sanitizers:
                return True
            if (
                idx >= 2
                and rhs_tokens[idx - 1].value in (".", "::")
                and rhs_tokens[idx - 2].kind == "IDENT"
                and f"{rhs_tokens[idx - 2].value}.{tok.value}" in extra_sanitizers
            ):
                return True
    return False


def analyze_function_dataflow(
    fn: FunctionUnit,
    *,
    extra_authz_helpers: set[str] | frozenset[str] = frozenset(),
    extra_sanitizers: set[str] | frozenset[str] = frozenset(),
) -> DataflowSummary:
    """Analyze local bindings, taint flows, and authz presence inside a FunctionUnit."""
    tokens = fn.body_tokens
    n = len(tokens)
    bindings: dict[str, tuple[str, int]] = {}
    tainted: dict[str, tuple[str, ...]] = {}
    flows: list[TaintFlow] = []

    # Seed tainted params from route/request extractors
    if fn.is_route_handler:
        for p in fn.params:
            if p.lower() in ("req", "request", "c", "ctx", "r"):
                tainted[p] = (f"param:{p}",)
    for dec in fn.decorators:
        if any(k in dec for k in ("@RequestParam", "@PathVariable", "@RequestBody")):
            for p in fn.params:
                tainted.setdefault(p, (f"param:{p}",))
    if fn.lang == "java" and any(
        k in fn.header_text for k in ("@RequestParam", "@PathVariable", "@RequestBody")
    ):
        for p in fn.params:
            tainted.setdefault(p, (f"param:{p}",))
    if fn.lang == "rust" and any(k in fn.header_text for k in ("Path(", "Query(", "Json(")):
        for p in fn.params:
            tainted.setdefault(p, (f"param:{p}",))

    def _stmt_end(start_idx: int) -> int:
        depth = 0
        j = start_idx
        start_line = tokens[start_idx].line if start_idx < n else 0
        while j < n:
            v = tokens[j].value
            if v in ("(", "[", "{"):
                depth += 1
            elif v in (")", "]", "}"):
                if depth == 0:
                    return j
                depth -= 1
            elif depth == 0 and v == ";":
                return j
            elif depth == 0 and j > start_idx and tokens[j].line > start_line:
                # Statement boundary in Go/JS without semicolons
                if tokens[j - 1].value not in (".", "+", ",", "?", ":", "&&", "||", "=", ":="):
                    return j
            j += 1
        return j

    # Pass 1: Track local variable assignments & taint propagation/sanitization
    i = 0
    while i < n:
        tok = tokens[i]
        lhs: str | None = None
        rhs_start = -1
        # JS/TS/Rust: `const|let|var [mut] name [: Type] = rhs`
        if tok.kind == "IDENT" and tok.value in ("const", "let", "var"):
            j = i + 1
            if j < n and tokens[j].value == "mut":
                j += 1
            if j < n and tokens[j].kind == "IDENT":
                cand = tokens[j].value
                k = j + 1
                while k < n and tokens[k].value not in ("=", ";", "{", "}"):
                    k += 1
                if k < n and tokens[k].value == "=":
                    lhs = cand
                    rhs_start = k + 1
        # Go short decl / general reassignment: `name := rhs` or `name = rhs`
        elif (
            tok.kind == "IDENT"
            and i + 1 < n
            and tokens[i + 1].value in (":=", "=")
            and (i == 0 or tokens[i - 1].value not in (".", "::"))
        ):
            lhs = tok.value
            rhs_start = i + 2

        if lhs and rhs_start != -1 and rhs_start < n:
            end_idx = _stmt_end(rhs_start)
            rhs_slice = tokens[rhs_start:end_idx]
            rhs_compact = "".join(t.value for t in rhs_slice)
            bindings[lhs] = (rhs_compact, tok.line)
            if _has_sanitizer_call(rhs_slice, extra_sanitizers):
                tainted.pop(lhs, None)
            elif _is_taint_source_expr(rhs_compact):
                tainted[lhs] = (rhs_compact[:48], lhs)
            else:
                # Check if RHS references any tainted variable
                propagated = False
                for rt in rhs_slice:
                    if rt.kind == "IDENT" and rt.value in tainted:
                        tainted[lhs] = tainted[rt.value] + (lhs,)
                        propagated = True
                        break
                if not propagated and lhs in tainted:
                    tainted.pop(lhs, None)
            i = max(i + 1, end_idx)
            continue
        i += 1

    # Pass 2: Inspect calls for tainted arguments reaching security sinks
    all_calls: list[tuple[str, int]] = list(
        lang_lexer.iter_calls_in_tokens(tokens, lang=fn.lang)
    )
    for idx in range(n - 1):
        tok = tokens[idx]
        if tok.kind != "IDENT" or tokens[idx + 1].value != "(":
            continue
        if idx >= 2 and tokens[idx - 1].value in (".", "::") and tokens[idx - 2].kind == "IDENT":
            callee = f"{tokens[idx - 2].value}.{tok.value}"
        else:
            callee = tok.value
        sink_kind = _SINK_MAP.get(callee)
        if not sink_kind:
            continue
        close_p = _match_balanced(tokens, idx + 1, "(", ")")
        if close_p == -1:
            continue
        arg_tokens = tokens[idx + 2 : close_p]
        if _has_sanitizer_call(arg_tokens, extra_sanitizers):
            continue
        arg_compact = "".join(t.value for t in arg_tokens)
        if _is_taint_source_expr(arg_compact):
            flows.append(
                TaintFlow(
                    sink_kind=sink_kind,
                    sink_call=callee,
                    line=tok.line,
                    source_var=arg_compact[:48],
                    chain=(arg_compact[:48], callee),
                )
            )
            continue
        for at in arg_tokens:
            if at.kind == "IDENT" and at.value in tainted:
                chain = tainted[at.value]
                flows.append(
                    TaintFlow(
                        sink_kind=sink_kind,
                        sink_call=callee,
                        line=tok.line,
                        source_var=at.value,
                        chain=chain + (callee,),
                    )
                )
                break

    # Pass 3: Authz presence across decorators, header, and full exact body (strings masked)
    masked_body = lang_lexer.mask_strings_keep_offsets(fn.body_text, lang=fn.lang)
    has_authz = bool(
        _AUTHZ_SEMANTIC_RE.search(masked_body)
        or _AUTHZ_SEMANTIC_RE.search(fn.header_text)
        or any(_AUTHZ_SEMANTIC_RE.search(d) for d in fn.decorators)
    )
    if not has_authz and extra_authz_helpers:
        for cname, _ln in all_calls:
            base = cname.split(".")[-1]
            if cname in extra_authz_helpers or base in extra_authz_helpers:
                has_authz = True
                break

    return DataflowSummary(
        bindings=bindings,
        tainted_vars=tainted,
        flows=tuple(flows),
        has_authz=has_authz,
        calls=tuple(all_calls),
    )


def _extract_call_arg_slices(
    tokens: Sequence[Token], open_paren_idx: int
) -> list[Sequence[Token]]:
    """Split a call's argument tokens on top-level commas."""
    close_p = _match_balanced(tokens, open_paren_idx, "(", ")")
    if close_p == -1:
        return []
    args: list[Sequence[Token]] = []
    cur_start = open_paren_idx + 1
    depth = 0
    for idx in range(open_paren_idx + 1, close_p):
        v = tokens[idx].value
        if v in ("(", "[", "{"):
            depth += 1
        elif v in (")", "]", "}"):
            if depth > 0:
                depth -= 1
        elif v == "," and depth == 0:
            args.append(tokens[cur_start:idx])
            cur_start = idx + 1
    if cur_start < close_p:
        args.append(tokens[cur_start:close_p])
    return args


_SINK_PREFILTER_BY_LANG: dict[str, re.Pattern[str]] = {
    "go": re.compile(
        r"(?:\bexec\.Command(?:Context)?|\bhttp\.(?:Get|Post|NewRequest)"
        r"|\bos\.(?:Open|ReadFile)|\.\s*(?:Query|Exec))\s*\("
    ),
    "js": re.compile(
        r"(?:\b(?:eval|exec|execSync|fetch|got)"
        r"|\.\s*(?:exec|execSync|query|\$executeRawUnsafe|\$queryRawUnsafe"
        r"|readFile|readFileSync|writeFile|writeFileSync"
        r"|get|post|request|runInNewContext|runInThisContext))\s*\("
    ),
    "rust": re.compile(
        r"(?:\bCommand(?:::|\.)new|\bfs::read_to_string|\breqwest::get)\s*\("
    ),
    "java": re.compile(
        r"(?:\bRuntime\.getRuntime\(\)\.exec|\.\s*(?:exec|executeQuery|executeUpdate))\s*\("
    ),
}
_ROUTE_HINT_BY_LANG: dict[str, re.Pattern[str]] = {
    "go": re.compile(r"http\.ResponseWriter|\*gin\.Context|echo\.Context|\*fiber\.Ctx"),
    "js": re.compile(
        r"\.(?:get|post|put|delete|patch|all|use|handle|handlefunc)\s*\(", re.I
    ),
    "rust": re.compile(r"(?:#\[|::)(?:get|post|put|delete|patch|route)\("),
    "java": re.compile(
        r"@(?:GetMapping|PostMapping|PutMapping|DeleteMapping|PatchMapping|RequestMapping)\b"
    ),
}


def _has_sink_or_route_hint(
    source: str,
    lang: str,
    extra_sink_helpers: dict[str, tuple[int, str, str]] | None,
) -> bool:
    sink_re = _SINK_PREFILTER_BY_LANG.get(lang)
    if sink_re is not None and sink_re.search(source):
        return True
    route_re = _ROUTE_HINT_BY_LANG.get(lang)
    if route_re is not None and route_re.search(source):
        return True
    if extra_sink_helpers:
        for k in extra_sink_helpers:
            leaf = k.rsplit(".", 1)[-1]
            if leaf and leaf in source:
                return True
    return False


def analyze_file_dataflow(
    source: str,
    lang: str,
    *,
    extra_authz_helpers: set[str] | frozenset[str] = frozenset(),
    extra_sink_helpers: dict[str, tuple[int, str, str]] | None = None,
    extra_sanitizers: set[str] | frozenset[str] = frozenset(),
    require_sink_or_route: bool = False,
) -> FileIRSummary:
    """Intra-file (+ optional cross-file) call-graph summary: authz, sanitizer & sink helpers."""
    if require_sink_or_route and not _has_sink_or_route_hint(source, lang, extra_sink_helpers):
        return FileIRSummary(
            functions=(),
            dataflows={},
            authz_helpers=frozenset(),
            sink_helpers={},
            flows=(),
            sanitizer_helpers=frozenset(),
        )
    fns = tuple(extract_functions(source, lang))
    sanitizer_helpers: set[str] = set(extra_sanitizers)

    # Pass 0: Discover intra-file sanitizer helpers (non-route functions calling known sanitizers
    # without calling any security sink, propagated up to 2 hops within the same file).
    for _ in range(2):
        s_changed = False
        for fn in fns:
            if fn.name.startswith("<") or fn.is_route_handler or not fn.params:
                continue
            if fn.name in sanitizer_helpers:
                continue
            if _has_sanitizer_call(fn.body_tokens, sanitizer_helpers):
                fn_calls = list(lang_lexer.iter_calls_in_tokens(fn.body_tokens, lang=fn.lang))
                if not any(c in _SINK_MAP for c, _ln in fn_calls):
                    sanitizer_helpers.add(fn.name)
                    s_changed = True
        if not s_changed:
            break

    base_df: dict[str, DataflowSummary] = {}
    authz_helpers: set[str] = set(extra_authz_helpers)

    for fn in fns:
        df = analyze_function_dataflow(
            fn,
            extra_authz_helpers=authz_helpers,
            extra_sanitizers=sanitizer_helpers,
        )
        key = f"{fn.name}@{fn.start_line}"
        base_df[key] = df
        if df.has_authz and not fn.name.startswith("<"):
            authz_helpers.add(fn.name)

    # Fixed-point authz propagation (up to 3 hops within the same file)
    for _ in range(3):
        changed = False
        for fn in fns:
            key = f"{fn.name}@{fn.start_line}"
            df = base_df[key]
            if df.has_authz:
                continue
            for cname, _ln in df.calls:
                base = cname.split(".")[-1]
                if cname in authz_helpers or base in authz_helpers:
                    base_df[key] = DataflowSummary(
                        bindings=df.bindings,
                        tainted_vars=df.tainted_vars,
                        flows=df.flows,
                        has_authz=True,
                        calls=df.calls,
                    )
                    if not fn.name.startswith("<"):
                        authz_helpers.add(fn.name)
                    changed = True
                    break
        if not changed:
            break

    # Identify intra-file sink helpers: fn(param_i) -> sink(param_i)
    sink_helpers: dict[str, tuple[int, str, str]] = dict(extra_sink_helpers or {})
    for fn in fns:
        if fn.name.startswith("<") or not fn.params or fn.is_route_handler:
            continue
        fn_df = base_df.get(f"{fn.name}@{fn.start_line}")
        if fn_df is not None and not any(c in _SINK_MAP for c, _ln in fn_df.calls):
            continue
        # Test each parameter as a synthetic taint source to see if it reaches a sink
        for p_idx, pname in enumerate(fn.params):
            if pname in ("self", "this", "w", "res", "response", "ctx", "c"):
                continue
            # Build synthetic FunctionUnit with param seeded via header_text marker
            probe_fn = FunctionUnit(
                name=fn.name,
                lang=fn.lang,
                start_line=fn.start_line,
                end_line=fn.end_line,
                body_start=fn.body_start,
                body_end=fn.body_end,
                header_text=fn.header_text,
                body_text=fn.body_text,
                body_tokens=fn.body_tokens,
                params=(pname,),
                decorators=("@RequestParam",),
                is_route_handler=False,
            )
            probe_df = analyze_function_dataflow(probe_fn)
            if probe_df.flows:
                first = probe_df.flows[0]
                sink_helpers[fn.name] = (p_idx, first.sink_kind, first.sink_call)
                break

    # Propagate tainted values into intra-file sink helpers
    all_flows: list[TaintFlow] = []
    for fn in fns:
        key = f"{fn.name}@{fn.start_line}"
        df = base_df[key]
        fn_flows = list(df.flows)
        if sink_helpers:
            toks = fn.body_tokens
            n_t = len(toks)
            for idx in range(n_t - 1):
                tok = toks[idx]
                if tok.kind != "IDENT" or toks[idx + 1].value != "(":
                    continue
                if (
                    idx >= 2
                    and toks[idx - 1].value in (".", "::")
                    and toks[idx - 2].kind == "IDENT"
                ):
                    dotted = f"{toks[idx - 2].value}.{tok.value}"
                    sink_spec = sink_helpers.get(dotted) or sink_helpers.get(tok.value)
                    callee_label = dotted if dotted in sink_helpers else tok.value
                else:
                    sink_spec = sink_helpers.get(tok.value)
                    callee_label = tok.value
                if not sink_spec:
                    continue
                p_idx, sink_kind, sink_call = sink_spec
                arg_slices = _extract_call_arg_slices(toks, idx + 1)
                if p_idx >= len(arg_slices):
                    continue
                target_arg = arg_slices[p_idx]
                if _has_sanitizer_call(target_arg, sanitizer_helpers):
                    continue
                arg_compact = "".join(t.value for t in target_arg)
                if _is_taint_source_expr(arg_compact):
                    fn_flows.append(
                        TaintFlow(
                            sink_kind=sink_kind,
                            sink_call=f"{callee_label}->{sink_call}",
                            line=tok.line,
                            source_var=arg_compact[:48],
                            chain=(arg_compact[:48], callee_label, sink_call),
                        )
                    )
                    continue
                for at in target_arg:
                    if at.kind == "IDENT" and at.value in df.tainted_vars:
                        chain = df.tainted_vars[at.value]
                        fn_flows.append(
                            TaintFlow(
                                sink_kind=sink_kind,
                                sink_call=f"{callee_label}->{sink_call}",
                                line=tok.line,
                                source_var=at.value,
                                chain=chain + (callee_label, sink_call),
                            )
                        )
                        break
        if len(fn_flows) != len(df.flows):
            base_df[key] = DataflowSummary(
                bindings=df.bindings,
                tainted_vars=df.tainted_vars,
                flows=tuple(fn_flows),
                has_authz=df.has_authz,
                calls=df.calls,
            )
        all_flows.extend(fn_flows)

    return FileIRSummary(
        functions=fns,
        dataflows=base_df,
        authz_helpers=frozenset(authz_helpers),
        sink_helpers=sink_helpers,
        flows=tuple(all_flows),
        sanitizer_helpers=frozenset(sanitizer_helpers),
    )
