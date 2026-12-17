from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import code_ir
import gate_common
import repo_index
from sec_constants import (
    _ALLOWLIST_NAME_RE,
    _BLOCKLIST_NAME_RE,
    _HOST_BOUNDARY_RE,
    _PATH_BOUNDARY_RE,
    AGENT_CONFIG_WRITE_RE,
    BOLA_AUTHZ_RE,
    SECRET_NAME_RE,
    Finding,
    UnknownItem,
    _is_test_rel,
)
from sec_lang_scanners import (
    _strip_c_strings_keep_lines,
    scan_ir_taint_flows,
)

_JS_REGEX_PREFIX_KW = {
    "return",
    "typeof",
    "case",
    "in",
    "of",
    "throw",
    "yield",
    "await",
    "else",
    "do",
}



_JS_DECL_CONT_RE = re.compile(r"^\s*(?:const|let|var)\s+.+=\s*$")
_JS_DESTR_RE = re.compile(r"^\s*(?:const|let|var)\s+\{([^}]+)\}(?:\s*:\s*[^=]+)?\s*=\s*(.+)")
_JS_ASSIGN_RE = re.compile(
    r"^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)(?:\s*:\s*[^=]+)?\s*=\s*(.+)"
)
_JS_REQ_INPUT_RE = re.compile(r"\breq\.(?:query|body|params|headers|cookies)\b")
_JS_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")
_JS_AXIOS_CREATE_RE = re.compile(r"^axios\.create\s*\(")
_JS_BLK_CALL_RE = re.compile(
    r"!\s*([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\.(?:includes|has)\s*\("
)
_JS_REGEX_LIT_RE = re.compile(r"(?<![A-Za-z0-9_$\)])/(?:\\.|[^/\\\n])+/[dgimsuvy]*")
_JS_NEW_FUNC_RE = re.compile(r"\bnew\s+Function\s*\(")
_JS_EVAL_CALL_RE = re.compile(r"\beval\s*\(\s*[A-Za-z_$]")
_JS_VM_RUN_RE = re.compile(r"\bvm\.runIn(?:New|This)Context\s*\(")
_JS_MATH_RANDOM_RE = re.compile(r"\bMath\.random\s*\(")
_JS_SIG_EQ_RE = re.compile(
    r"(?:\b[a-zA-Z0-9_]*_(?:sig|signature|hmac|digest|mac)|\b(?:sig|signature|hmac|digest)(?:_[a-zA-Z0-9_]*)?)\s*===?\s*[a-zA-Z_]",
    re.IGNORECASE,
)
_JS_LISTEN_RE = re.compile(r"\b(?:listen|host|bind)\b", re.IGNORECASE)
_JS_WRITEFILE_RE = re.compile(r"\b(?:writeFile|writeFileSync)\s*\(\s*([A-Za-z_$][\w$]*)?")
_JS_PROTO_RE = re.compile(r"""__proto__|constructor\s*\[\s*[\x27\x22]prototype[\x27\x22]\s*\]""")
_JS_OBJ_ASSIGN_RE = re.compile(r"\bObject\.assign\s*\([^,]+,\s*(?:req\.body|body|payload|input)\b")


_JS_SPECIAL_RE = re.compile(r'[/\x27"`]')
_JS_DQ_RE = re.compile(r'"(?:\\[\s\S]|[^"\\])*(?:"|$)')
_JS_SQ_RE = re.compile(r"'(?:\\[\s\S]|[^'\\])*(?:'|$)")
_JS_NON_NL_RE = re.compile(r"[^\n]")


def _is_regex_start_chunks(out: list[str]) -> bool:
    tail = "".join(out[-8:])[-32:].rstrip()
    if not tail:
        return True
    ch = tail[-1]
    if ch in "([{:;,=!?&|+-*~^%<>":
        return True
    if ch.isalpha() or ch == "_" or ch == "$":
        j = len(tail) - 1
        k = j
        while k >= 0 and (tail[k].isalnum() or tail[k] in "_$"):
            k -= 1
        return tail[k + 1 : j + 1] in _JS_REGEX_PREFIX_KW
    return False


def _strip_js_comments_and_strings(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        m = _JS_SPECIAL_RE.search(text, i)
        if m is None:
            out.append(text[i:])
            break
        pos = m.start()
        if pos > i:
            out.append(text[i:pos])
        ch = text[pos]
        if ch == "/":
            nxt = text[pos + 1] if pos + 1 < n else ""
            if nxt == "/":
                nl = text.find("\n", pos + 2)
                end = n if nl == -1 else nl
                out.append(" " * (end - pos))
                i = end
            elif nxt == "*":
                close = text.find("*/", pos + 2)
                end = n if close == -1 else close + 2
                out.append(_JS_NON_NL_RE.sub(" ", text[pos:end]))
                i = end
            elif _is_regex_start_chunks(out):
                out.append("/")
                i = pos + 1
                in_cls = False
                while i < n:
                    rc = text[i]
                    if rc == "\\" and i + 1 < n:
                        out.append("  ")
                        i += 2
                    elif rc == "[":
                        in_cls = True
                        out.append(" ")
                        i += 1
                    elif rc == "]" and in_cls:
                        in_cls = False
                        out.append(" ")
                        i += 1
                    elif rc == "/" and not in_cls:
                        out.append("/")
                        i += 1
                        f_start = i
                        while i < n and text[i].isalpha():
                            i += 1
                        if i > f_start:
                            out.append(text[f_start:i])
                        break
                    elif rc == "\n":
                        out.append("\n")
                        break
                    else:
                        out.append(" ")
                        i += 1
            else:
                out.append("/")
                i = pos + 1
        elif ch == '"':
            sm = _JS_DQ_RE.match(text, pos)
            assert sm is not None
            seg = sm.group(0)
            if len(seg) >= 2 and seg[-1] == '"':
                out.append('"' + _JS_NON_NL_RE.sub(" ", seg[1:-1]) + '"')
            else:
                out.append('"' + _JS_NON_NL_RE.sub(" ", seg[1:]))
            i = sm.end()
        elif ch == "'":
            sm = _JS_SQ_RE.match(text, pos)
            assert sm is not None
            seg = sm.group(0)
            if len(seg) >= 2 and seg[-1] == "'":
                out.append("'" + _JS_NON_NL_RE.sub(" ", seg[1:-1]) + "'")
            else:
                out.append("'" + _JS_NON_NL_RE.sub(" ", seg[1:]))
            i = sm.end()
        else:
            out.append("`")
            i = pos + 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                elif c == "$" and i + 1 < n and text[i + 1] == "{":
                    out.append("${")
                    i += 2
                    bdepth = 1
                    e_start = i
                    while i < n and bdepth > 0:
                        tc = text[i]
                        if tc == "{":
                            bdepth += 1
                        elif tc == "}":
                            bdepth -= 1
                        i += 1
                    out.append(text[e_start:i])
                elif c == "`":
                    out.append("`")
                    i += 1
                    break
                else:
                    out.append("\n" if c == "\n" else " ")
                    i += 1
    return "".join(out)


def _extract_balanced_call(buf: str, open_paren_idx: int) -> int:
    depth = 0
    i = open_paren_idx
    n = len(buf)
    while i < n:
        if buf[i] == "(":
            depth += 1
        elif buf[i] == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


_TS_PARSERS: dict[str, Any] = {}


def _get_ts_parser(ext: str) -> Any | None:
    key = ext.lower()
    if key in _TS_PARSERS:
        return _TS_PARSERS[key]
    ast_cache = Path.home() / "AppData" / "Local" / "dev-skills" / "ast"
    if ast_cache.is_dir() and str(ast_cache) not in sys.path:
        sys.path.insert(0, str(ast_cache))
    try:
        import tree_sitter
        import tree_sitter_javascript as tsjs
        import tree_sitter_typescript as tsts
        if key in {".ts", ".mts", ".cts"}:
            lang_obj = tree_sitter.Language(tsts.language_typescript())
        elif key == ".tsx":
            lang_obj = tree_sitter.Language(tsts.language_tsx())
        else:
            lang_obj = tree_sitter.Language(tsjs.language())
        parser = tree_sitter.Parser(lang_obj)
        _TS_PARSERS[key] = parser
        return parser
    except Exception:
        _TS_PARSERS[key] = None
        return None


def _ts_text(node: Any, src: bytes) -> str:
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _ts_unquote(raw: str) -> str | None:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("\x27", "\x22"):
        return raw[1:-1]
    return None


def _scan_js_ts_treesitter(text: str, rel: str, add: Any) -> bool:
    parser = _get_ts_parser(Path(rel).suffix)
    if parser is None:
        return False
    src = text.encode("utf-8", errors="replace")
    tree = parser.parse(src)
    stack = [tree.root_node]
    while stack:
        nd = stack.pop()
        ntype = nd.type
        if ntype in {"variable_declarator", "assignment_expression"}:
            lhs_nd = nd.child_by_field_name("name") or nd.child_by_field_name("left")
            rhs_nd = nd.child_by_field_name("value") or nd.child_by_field_name("right")
            if lhs_nd is not None and rhs_nd is not None:
                tname = _ts_text(lhs_nd, src).rsplit(".", 1)[-1].strip()
                if tname and _ALLOWLIST_NAME_RE.search(tname):
                    vals: list[str] = []
                    if rhs_nd.type == "string":
                        uv = _ts_unquote(_ts_text(rhs_nd, src))
                        if uv is not None:
                            vals.append(uv.strip().lower())
                    elif rhs_nd.type == "array":
                        for ch in rhs_nd.named_children:
                            if ch.type == "string":
                                uv = _ts_unquote(_ts_text(ch, src))
                                if uv is not None:
                                    vals.append(uv.strip().lower())
                    if any(v in {"*", "all", "*.*"} for v in vals):
                        add(
                            "SEC_AGENT_WEAK_ALLOWLIST",
                            nd.start_point[0] + 1,
                            f"Wildcard allowlist {tname!r} permits unrestricted access",
                        )
        elif ntype == "unary_expression" and _ts_text(nd, src).lstrip().startswith("!"):
            arg = nd.child_by_field_name("argument")
            if arg is not None and arg.type == "call_expression":
                fn_nd = arg.child_by_field_name("function")
                if fn_nd is not None and fn_nd.type == "member_expression":
                    prop = fn_nd.child_by_field_name("property")
                    obj = fn_nd.child_by_field_name("object")
                    if (
                        prop is not None and obj is not None
                        and _ts_text(prop, src) in {"includes", "has"}
                    ):
                        cname = _ts_text(obj, src).rsplit(".", 1)[-1].strip()
                        if cname and _BLOCKLIST_NAME_RE.search(cname):
                            parent = nd.parent
                            paired = False
                            while parent is not None:
                                if (
                                    parent.type == "binary_expression"
                                    and "&&" in _ts_text(parent, src)
                                ):
                                    toks = re.findall(r"[A-Za-z_$][\w$]*", _ts_text(parent, src))
                                    if any(_ALLOWLIST_NAME_RE.search(t) for t in toks):
                                        paired = True
                                        break
                                if parent.type in {
                                    "statement_block", "if_statement", "return_statement"
                                }:
                                    break
                                parent = parent.parent
                            if not paired:
                                add(
                                    "SEC_AGENT_WEAK_ALLOWLIST",
                                    nd.start_point[0] + 1,
                                    f"Blocklist-only authorization !{cname}; use allowlist",
                                )
        elif ntype == "call_expression":
            fn_nd = nd.child_by_field_name("function")
            args_nd = nd.child_by_field_name("arguments")
            if fn_nd is not None and fn_nd.type == "member_expression" and args_nd is not None:
                prop = fn_nd.child_by_field_name("property")
                obj = fn_nd.child_by_field_name("object")
                named_args = [c for c in args_nd.named_children]
                if (
                    prop is not None and obj is not None
                    and named_args and named_args[0].type == "string"
                ):
                    method = _ts_text(prop, src)
                    recv = _ts_text(obj, src).strip()
                    val = _ts_unquote(_ts_text(named_args[0], src))
                    if val is not None:
                        if (
                            method == "endsWith"
                            and _HOST_BOUNDARY_RE.search(recv)
                            and "." in val
                            and not val.startswith(".")
                            and "/" not in val
                            and "\\" not in val
                        ):
                            add(
                                "SEC_AGENT_WEAK_ALLOWLIST",
                                nd.start_point[0] + 1,
                                f"Unanchored host suffix {recv}.endsWith({val!r}) misses dot",
                            )
                        elif method == "startsWith" and _PATH_BOUNDARY_RE.search(recv):
                            has_sep = val.endswith(("/", "\\"))
                            has_slash = "/" in val or "\\" in val
                            if (
                                len(val) > 1 and val not in {"./", "../"}
                                and not has_sep and has_slash
                            ):
                                add(
                                    "SEC_AGENT_WEAK_ALLOWLIST",
                                    nd.start_point[0] + 1,
                                    f"Unanchored path prefix {recv}.startsWith({val!r})",
                                )
        for ch in reversed(nd.children):
            stack.append(ch)
    return True


def _js_snip_has_authz_helper(
    snip: str,
    js_imports: dict[str, str],
    cur_module: str,
    repo_authz_helpers: set[str] | frozenset[str],
) -> bool:
    if not repo_authz_helpers:
        return False
    for cm in re.finditer(r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)\s*\(", snip):
        cname = cm.group(1)
        head = cname.split(".")[0]
        cands: set[str] = {cname}
        if head in js_imports:
            cands.add(js_imports[head] + cname[len(head) :])
        if cur_module and "." not in cname:
            cands.add(f"{cur_module}.{cname}")
        if cands & repo_authz_helpers:
            return True
    return False


_SERVER_JS_RE = re.compile(
    r'\b(?:express|fastify|koa|hono|http|https|child_process|net|dns)\b'
    r'|node:|req\.(?:query|body|params|headers)|process\.env\b'
)
_BROWSER_JS_RE = re.compile(
    r'\b(?:window|document|HTMLElement|AbortController|TextDecoder|EventSource|localStorage|sessionStorage|navigator)\b'
    r'|@tauri-apps/|\brenderer\b'
)


def _is_browser_client_js(rel: str, text: str) -> bool:
    if _SERVER_JS_RE.search(text):
        return False
    if Path(rel).suffix.lower() in {'.vue', '.svelte', '.jsx', '.tsx'}:
        return True
    return bool(_BROWSER_JS_RE.search(text))




def _scan_js_ts(
    text: str,
    rel: str,
    messages: dict[str, str],
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
    repo_sink_helpers: dict[str, tuple[int, str, str]] | None = None,
    repo_sanitizers: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    is_test_file = _is_test_rel(rel)
    js_imports = repo_index.resolve_js_imports(text, rel) if repo_authz_helpers else {}
    cleaned = _strip_js_comments_and_strings(text)
    raw_lines = text.splitlines()
    clean_lines = cleaned.splitlines()

    def add(rule_id: str, line: int, detail: str) -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity="error",
                file=rel,
                line=line,
                message=messages.get(rule_id, rule_id),
                detail=detail,
            )
        )

    ts_used = _scan_js_ts_treesitter(text, rel, add)
    tainted_js_vars: set[str] = set()
    agent_path_vars: set[str] = set()
    fetch_aliases: set[str] = set()
    axios_instances: set[str] = set()
    if not ts_used:
        for m_wl in re.finditer(
            r"\b([A-Za-z_$][\w$]*)\s*=\s*(?:\[\s*[\x27\x22]\s*(?:\*|all|\*\.\*)\s*[\x27\x22]"
            r"|[\x27\x22]\s*(?:\*|all|\*\.\*)\s*[\x27\x22])",
            text,
            re.I,
        ):
            lhs = m_wl.group(1)
            if _ALLOWLIST_NAME_RE.search(lhs):
                add(
                    "SEC_AGENT_WEAK_ALLOWLIST",
                    text[: m_wl.start()].count("\n") + 1,
                    f"Wildcard allowlist {lhs!r} permits unrestricted access",
                )
        bnd_re = (
            r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)"
            r"\s*\.\s*(endsWith|startsWith)\s*\(\s*[\x27\x22]([^\x27\x22]+)[\x27\x22]"
        )
        for m_bnd in re.finditer(bnd_re, text):
            recv, method, val = m_bnd.group(1), m_bnd.group(2), m_bnd.group(3)
            ln_no = text[: m_bnd.start()].count("\n") + 1
            if (
                method == "endsWith"
                and _HOST_BOUNDARY_RE.search(recv)
                and "." in val
                and not val.startswith(".")
                and "/" not in val
                and "\\" not in val
            ):
                add(
                    "SEC_AGENT_WEAK_ALLOWLIST",
                    ln_no,
                    f"Unanchored host suffix {recv}.endsWith({val!r}) misses dot",
                )
            elif method == "startsWith" and _PATH_BOUNDARY_RE.search(recv):
                has_sep = val.endswith(("/", "\\"))
                has_slash = "/" in val or "\\" in val
                if len(val) > 1 and val not in {"./", "../"} and not has_sep and has_slash:
                    add(
                        "SEC_AGENT_WEAK_ALLOWLIST",
                        ln_no,
                        f"Unanchored path prefix {recv}.startsWith({val!r})",
                    )
    sql_var_exprs: dict[str, str] = {}
    for idx, line in enumerate(clean_lines, start=1):
        raw_line = raw_lines[idx - 1] if idx - 1 < len(raw_lines) else line
        if "=" in line:
            eff_line = line
            eff_raw = raw_line
            if _JS_DECL_CONT_RE.match(line) and idx < len(clean_lines):
                eff_line = line.rstrip() + " " + clean_lines[idx].strip()
                nxt_raw = raw_lines[idx] if idx < len(raw_lines) else clean_lines[idx]
                eff_raw = raw_line.rstrip() + " " + nxt_raw.strip()
            m_destr = _JS_DESTR_RE.match(eff_line)
            if m_destr and (
                _JS_REQ_INPUT_RE.search(eff_raw)
                or m_destr.group(2).strip().rstrip(";") in tainted_js_vars
            ):
                for part in m_destr.group(1).split(","):
                    tok = part.split("=", 1)[0].strip()
                    if not tok:
                        continue
                    vname = tok.split(":", 1)[1].strip() if ":" in tok else tok
                    if _JS_IDENT_RE.fullmatch(vname):
                        tainted_js_vars.add(vname)
            m_assign = _JS_ASSIGN_RE.match(eff_line)
            if m_assign:
                lhs = m_assign.group(1)
                rhs = m_assign.group(2).strip().rstrip(";")
                sql_var_exprs[lhs] = rhs
                rhs_root = rhs.split(".", 1)[0].strip()
                if (
                    "`" in eff_raw
                    or "+" in eff_line
                    or rhs in tainted_js_vars
                    or rhs_root in tainted_js_vars
                    or _JS_REQ_INPUT_RE.search(eff_raw)
                ):
                    tainted_js_vars.add(lhs)
                if AGENT_CONFIG_WRITE_RE.search(eff_raw):
                    agent_path_vars.add(lhs)
                if rhs == "fetch":
                    fetch_aliases.add(lhs)
                if _JS_AXIOS_CREATE_RE.match(rhs):
                    axios_instances.add(lhs)
        if not ts_used and "!" in line and (".includes" in line or ".has" in line):
            for m_blk in _JS_BLK_CALL_RE.finditer(line):
                cname = m_blk.group(1).rsplit(".", 1)[-1]
                toks = _JS_IDENT_RE.findall(line)
                if _BLOCKLIST_NAME_RE.search(cname) and not any(
                    _ALLOWLIST_NAME_RE.search(tok) for tok in toks
                ):
                    add(
                        "SEC_AGENT_WEAK_ALLOWLIST",
                        idx,
                        f"Blocklist-only authorization !{cname}; use explicit allowlist",
                    )
        if not is_test_file and ("Function" in line or "eval" in line or "runIn" in line):
            code_eval_line = _JS_REGEX_LIT_RE.sub(" ", _strip_c_strings_keep_lines(line))
            if _JS_NEW_FUNC_RE.search(code_eval_line):
                add("SEC_APP_UNSAFE_DESER_OR_EVAL", idx, "Dynamic new Function()")
            if _JS_EVAL_CALL_RE.search(code_eval_line) or _JS_VM_RUN_RE.search(code_eval_line):
                add("SEC_APP_UNSAFE_DESER_OR_EVAL", idx, "Dynamic eval()/vm.runIn*Context()")
        if (
            "Math.random" in line
            and _JS_MATH_RANDOM_RE.search(line)
            and SECRET_NAME_RE.search(line)
        ):
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "Math.random() in secret/token context")
        if "==" in line and _JS_SIG_EQ_RE.search(line):
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "Timing-unsafe === on signature/hmac")
        if "0.0.0.0" in raw_line and _JS_LISTEN_RE.search(line):
            add("SEC_MCP_UNSAFE_BIND_OR_OPEN", idx, "Server binds 0.0.0.0")
        if "writeFile" in line:
            m_write = _JS_WRITEFILE_RE.search(line)
            if m_write and (
                AGENT_CONFIG_WRITE_RE.search(raw_line)
                or (m_write.group(1) or "") in agent_path_vars
            ):
                add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", idx, "Write to IDE/agent config directory")
        if not is_test_file and (
            (("__proto__" in raw_line or "prototype" in raw_line) and _JS_PROTO_RE.search(raw_line))
            or ("Object.assign" in line and _JS_OBJ_ASSIGN_RE.search(line))
        ):
            add(
                "SEC_APP_UNSAFE_DESER_OR_EVAL",
                idx,
                "Potential prototype pollution / unsafe Object.assign",
            )

    for m_jwt in re.finditer(r"\bjwt\.verify\s*\(", cleaned):
        end_j = _extract_balanced_call(cleaned, m_jwt.end() - 1)
        if end_j != -1:
            raw_jwt = text[m_jwt.start() : end_j + 1].lower()
            if "'none'" in raw_jwt or '"none"' in raw_jwt:
                add(
                    "SEC_APP_CRYPTO_JWT_CORS",
                    cleaned[: m_jwt.start()].count("\n") + 1,
                    "jwt.verify allows alg=none",
                )

    for m_ev in re.finditer(r"\beval\s*\(\s*`[^`]*\$\{", text, re.DOTALL):
        add(
            "SEC_APP_UNSAFE_DESER_OR_EVAL",
            text[: m_ev.start()].count("\n") + 1,
            "Dynamic template literal in eval()",
        )

    for m_sql in re.finditer(r"\.(?:query|execute|raw)\s*\(", cleaned):
        end_sq = _extract_balanced_call(cleaned, m_sql.end() - 1)
        if end_sq != -1:
            cl_sq = cleaned[m_sql.end() : end_sq]
            if re.match(
                r"^(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>|^function\b",
                cl_sq.strip(),
            ):
                continue
            depth_sq = 0
            in_q_sq: str | None = None
            split_at = len(cl_sq)
            for ci, ch in enumerate(cl_sq):
                if in_q_sq is not None:
                    if ch == "\\" and ci + 1 < len(cl_sq):
                        continue
                    if ch == in_q_sq and cl_sq[ci - 1 : ci] != "\\":
                        in_q_sq = None
                    continue
                if ch in ("'", '"', "`"):
                    in_q_sq = ch
                elif ch in "([{":
                    depth_sq += 1
                elif ch in ")]}":
                    depth_sq = max(0, depth_sq - 1)
                elif ch == "," and depth_sq == 0:
                    split_at = ci
                    break
            first_sq_arg = cl_sq[:split_at].strip()
            first_sq_root = first_sq_arg.split(".", 1)[0].strip()
            expr_sq = (
                sql_var_exprs.get(first_sq_arg, first_sq_arg)
                if re.fullmatch(r"[A-Za-z_$][\w$]*", first_sq_arg)
                else first_sq_arg
            )
            has_unsafe_interp = False
            if ("$" + "{") in expr_sq:
                interps = re.findall(r"\$\{([^}]+)\}", expr_sq)
                has_unsafe_interp = any(
                    not re.fullmatch(
                        r"(?:t|tbl|tables|schema|db_tables|tableMap)\.[A-Za-z_]\w*|TABLE_[A-Z0-9_]+",
                        expr.strip(),
                    )
                    or expr.strip().split(".", 1)[0] in tainted_js_vars
                    for expr in interps
                )
            if (
                has_unsafe_interp
                or "+" in expr_sq
                or first_sq_arg in tainted_js_vars
                or first_sq_root in tainted_js_vars
            ):
                add(
                    "SEC_APP_INJECTION_SQL_OR_CMD",
                    cleaned[: m_sql.start()].count("\n") + 1,
                    "SQL query() with dynamic interpolation/concatenation",
                )

    exec_re = re.compile(
        r"(?<![.\w$])(?:(?:[A-Za-z_$][\w$]*\s*\.\s*)*execSync|(?:child_process|cp)\s*\.\s*exec|require\s*\(\s*[\x27\x22]child_process[\x27\x22]\s*\)\s*\.\s*exec|exec)\s*\("
    )
    for m_ex in exec_re.finditer(cleaned):
        end_ex = _extract_balanced_call(cleaned, m_ex.end() - 1)
        if end_ex == -1:
            continue
        arg_inner = cleaned[m_ex.end() : end_ex].strip()
        if not (
            arg_inner in {"''", '""'}
            or re.match(r"^[\x27\x22][^\x27\x22]*[\x27\x22]$ ".strip(), arg_inner)
        ):
            line_no = cleaned[: m_ex.start()].count("\n") + 1
            raw_slice = text[m_ex.start() : end_ex + 1]
            first_arg = arg_inner.split(",", 1)[0].strip()
            first_root = first_arg.split(".", 1)[0].strip()
            if (
                "`" in raw_slice
                or "+" in arg_inner
                or first_arg in tainted_js_vars
                or first_root in tainted_js_vars
                or re.match(r"^(?:await\s+)?[A-Za-z_$][\w$.[\]\(\)]*$", first_arg)
            ):
                add(
                    "SEC_APP_INJECTION_SQL_OR_CMD",
                    line_no,
                    "Shell command exec with dynamic argument",
                )

    for m_sp in re.finditer(r"\bspawn(?:Sync)?\s*\(", cleaned):
        end_sp = _extract_balanced_call(cleaned, m_sp.end() - 1)
        if end_sp != -1 and re.search(r"shell\s*:\s*true", cleaned[m_sp.end() : end_sp]):
            add(
                "SEC_APP_INJECTION_SQL_OR_CMD",
                cleaned[: m_sp.start()].count("\n") + 1,
                "spawn(..., { shell: true })",
            )

    http_names = ["fetch", "got", *sorted(fetch_aliases)] + [
        rf"{a}\.(?:get|post|put|patch|delete|request)" for a in ["axios", *sorted(axios_instances)]
    ]
    http_pat = re.compile(r"(?<![.\w$])(?:" + chr(124).join(http_names) + r")(?:\?.|\.call)?\s*\(")
    for m_dyn in http_pat.finditer(cleaned):
        end_h = _extract_balanced_call(cleaned, m_dyn.end() - 1)
        if end_h == -1:
            continue
        inner_cl = cleaned[m_dyn.end() : end_h].strip()
        opts_raw = text[m_dyn.start() : end_h + 1]
        line_no = cleaned[: m_dyn.start()].count("\n") + 1
        if re.search(r"redirect\s*:\s*[\x27\x22]follow[\x27\x22]", opts_raw):
            add("SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED", line_no, "fetch() with redirect: follow")
            continue
        args_h = inner_cl.split(",")
        arg0 = (
            args_h[1].strip()
            if ".call(" in opts_raw[:30] and len(args_h) >= 2
            else args_h[0].strip()
        )
        if arg0 in {"''", '""', "``"} or re.match(
            r"^[\x27\x22][^\x27\x22]*[\x27\x22]$ ".strip(), arg0
        ):
            continue
        if "`" in opts_raw and ("$" + "{") not in opts_raw and re.match(r"^`[^`]*`$", arg0):
            continue
        arg0_raw = text[m_dyn.end() : end_h].strip().split(",")[0].strip()
        if re.match(r"^`/(?!/)[^`]*`$", arg0_raw):
            continue
        if re.search(r"redirect\s*:\s*[\x27\x22](?:manual|error)[\x27\x22]", opts_raw):
            continue
        if _is_browser_client_js(rel, text):
            continue
        unknowns.append(
            UnknownItem(
                "SEC_SSRF_UNVALIDATED_DYNAMIC_URL",
                rel,
                line_no,
                "Dynamic JS/TS HTTP call without redirect:manual|error or IP check",
            )
        )

    for m_co in re.finditer(r"\bcors\s*\(\s*{([^{}]*)}", text, re.DOTALL):
        body = m_co.group(1)
        if re.search(
            r"[\x27\x22]?origin[\x27\x22]?\s*:\s*[\x27\x22]\*[\x27\x22]", body
        ) and re.search(r"[\x27\x22]?credentials[\x27\x22]?\s*:\s*true\b", body):
            add(
                "SEC_APP_CRYPTO_JWT_CORS",
                text[: m_co.start()].count("\n") + 1,
                "cors({ origin: *, credentials: true })",
            )
    if not is_test_file:
        ir_extra_authz: set[str] = set()
        if repo_authz_helpers:
            for alias, target in js_imports.items():
                if target in repo_authz_helpers:
                    ir_extra_authz.add(alias)
                pref = f"{target}."
                for fqn in repo_authz_helpers:
                    if fqn.startswith(pref):
                        ir_extra_authz.add(f"{alias}.{fqn[len(pref):]}")
            if cur_module:
                cur_pref = f"{cur_module}."
                for fqn in repo_authz_helpers:
                    if fqn.startswith(cur_pref):
                        ir_extra_authz.add(fqn[len(cur_pref):])
        if gate_common.is_generated_source_text(text) or len(text) > 256_000:
            file_ir = code_ir.FileIRSummary(
                functions=(),
                dataflows={},
                authz_helpers=frozenset(),
                sink_helpers={},
                flows=(),
                sanitizer_helpers=frozenset(),
            )
        else:
            file_ir = code_ir.analyze_file_dataflow(
                text,
                "js",
                extra_authz_helpers=ir_extra_authz,
                extra_sink_helpers=repo_sink_helpers,
                extra_sanitizers=repo_sanitizers,
                require_sink_or_route=True,
            )

        def _ir_js_has_authz(line: int, code_snip: str) -> bool:
            for fn in file_ir.functions:
                if fn.is_route_handler and 0 <= fn.start_line - line <= 3:
                    df = file_ir.dataflows.get(f"{fn.name}@{fn.start_line}")
                    if df and df.has_authz:
                        return True
            if file_ir.authz_helpers:
                for cm in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*\(", code_snip):
                    if cm.group(1) in file_ir.authz_helpers:
                        return True
            return False

        guarded_routers: set[str] = set()
        for mg in re.finditer(
            r"\binstallAccountGuard\s*\(\s*([A-Za-z_$][\w$]*)\b",
            cleaned,
        ):
            guarded_routers.add(mg.group(1))
        for mg in re.finditer(
            r"\b([A-Za-z_$][\w$]*)\.(?:use|addHook)\s*\([^)]*(?:auth|guard|session|tenant|requireAuth|installAccountGuard)",
            cleaned,
            re.IGNORECASE,
        ):
            guarded_routers.add(mg.group(1))
        for m_route in re.finditer(
            r"\b(app|router|fastify)\.(?:get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]*\/:[a-zA-Z_]*id\b[^'\"]*)['\"]\s*,",
            text,
            re.IGNORECASE,
        ):
            if m_route.group(1) in guarded_routers:
                continue
            ln = text[: m_route.start()].count("\n") + 1
            open_p = text.find("(", m_route.start())
            end_p = _extract_balanced_call(text, open_p) if open_p != -1 else -1
            tail_snip = (
                text[m_route.end() : end_p]
                if end_p > m_route.end()
                else text[m_route.end() : m_route.end() + 200]
            )
            code_tail = _strip_c_strings_keep_lines(tail_snip)
            if (
                not _ir_js_has_authz(ln, code_tail)
                and not BOLA_AUTHZ_RE.search(code_tail)
                and not re.search(
                    r"\b(?:req\.(?:user|auth|session)|requireAuth|authMiddleware|tenantId|ownerId|userId|"
                    r"currentUserId|installAccountGuard)\b|scope\.asUser|service\.own|"
                    r"FORCE\s+(?:RLS|ROW\s+LEVEL\s+SECURITY)",
                    code_tail,
                )
                and not _js_snip_has_authz_helper(
                    code_tail, js_imports, cur_module, repo_authz_helpers
                )
            ):
                add(
                    "SEC_APP_BOLA_MISSING_AUTHZ",
                    ln,
                    f"Route '{m_route.group(2)}' handler missing auth/tenant ownership check",
                )
        if "@Controller" in text:
            for m_nest in re.finditer(
                r"@(?:Get|Post|Put|Patch|Delete)\s*\(\s*['\x22]([^'\x22]*:[a-zA-Z_]*id\b[^'\x22]*)['\x22]\s*\)",
                text,
                re.I,
            ):
                ln = text[: m_nest.start()].count("\n") + 1
                win = text[max(0, m_nest.start() - 120) : m_nest.end() + 240]
                code_win = _strip_c_strings_keep_lines(win)
                if (
                    not _ir_js_has_authz(ln, code_win)
                    and not re.search(
                        r"(?:@UseGuards|req\.user|currentUser|HttpStatus\.FORBIDDEN|\.(?:status|sendStatus)\s*\(\s*403\s*\))",
                        code_win,
                        re.I,
                    )
                    and not _js_snip_has_authz_helper(
                        code_win, js_imports, cur_module, repo_authz_helpers
                    )
                ):
                    add(
                        "SEC_APP_BOLA_MISSING_AUTHZ",
                        ln,
                        f"NestJS route {m_nest.group(1)!r} missing auth/guard check",
                    )
        findings.extend(scan_ir_taint_flows(text, rel, "js", messages, findings, file_ir=file_ir))
    return findings, unknowns


