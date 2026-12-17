from __future__ import annotations

import re
from typing import Any

import code_ir
import gate_common
import lang_lexer
import repo_index
from sec_constants import Finding, _extract_balanced_call, _is_test_rel

_IR_SINK_RULE_MAP = {
    "cmd": "SEC_APP_INJECTION_SQL_OR_CMD",
    "sql": "SEC_APP_INJECTION_SQL_OR_CMD",
    "ssrf": "SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED",
    "eval": "SEC_APP_UNSAFE_DESER_OR_EVAL",
    "path": "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
}


def scan_ir_taint_flows(
    text: str,
    rel: str,
    lang: str,
    messages: dict[str, str],
    existing: list[Any] | None = None,
    file_ir: code_ir.FileIRSummary | None = None,
) -> list[Any]:
    """Emit multi-hop & intra-file inter-procedural taint findings discovered by code_ir."""
    seen = {(f.rule_id, f.line) for f in (existing or ())}
    out: list[Any] = []
    summary = file_ir if file_ir is not None else code_ir.analyze_file_dataflow(text, lang)
    for flow in summary.flows:
        # Multi-hop alias propagation or intra-file sink helper (chain len >= 3)
        if len(flow.chain) < 3:
            continue
        rule_id = _IR_SINK_RULE_MAP.get(flow.sink_kind)
        if not rule_id or (rule_id, flow.line) in seen:
            continue
        seen.add((rule_id, flow.line))
        chain_str = " -> ".join(flow.chain[:4])
        out.append(
            Finding(
                rule_id,
                "error",
                rel,
                flow.line,
                messages.get(rule_id, rule_id),
                f"multi-hop taint flow ({chain_str})",
            )
        )
    return out


def _strip_c_comments_keep_lines(text: str, lang: str = "generic") -> str:
    return lang_lexer.strip_comments_keep_lines(text, lang=lang)


def _strip_c_strings_keep_lines(text: str, lang: str = "generic") -> str:
    return lang_lexer.mask_strings_keep_offsets(text, lang=lang)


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


def _mask_c_strings_keep_offsets(text: str, lang: str = "generic") -> str:
    return lang_lexer.mask_strings_keep_offsets(text, lang=lang)


_AUTHZ_IMPORT_INDEX_CACHE: dict[
    frozenset[str], tuple[frozenset[str], dict[str, tuple[str, ...]]]
] = {}


def _build_authz_import_index(
    helpers: frozenset[str],
) -> tuple[frozenset[str], dict[str, tuple[str, ...]]]:
    cached = _AUTHZ_IMPORT_INDEX_CACHE.get(helpers)
    if cached is not None:
        return cached
    exact_or_suffix: set[str] = set()
    by_pkg: dict[str, set[str]] = {}
    for h in helpers:
        parts = h.split(".")
        n = len(parts)
        for i in range(n):
            exact_or_suffix.add(".".join(parts[i:]))
        if n >= 2:
            leaf = parts[-1]
            for i in range(n - 1):
                for j in range(i + 1, n):
                    by_pkg.setdefault(".".join(parts[i:j]), set()).add(leaf)
    res = (frozenset(exact_or_suffix), {k: tuple(sorted(v)) for k, v in by_pkg.items()})
    if len(_AUTHZ_IMPORT_INDEX_CACHE) >= 16:
        _AUTHZ_IMPORT_INDEX_CACHE.clear()
    _AUTHZ_IMPORT_INDEX_CACHE[helpers] = res
    return res


def _scan_go_rust(
    text: str,
    rel: str,
    ext: str,
    messages: dict[str, str],
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
    same_pkg_defs: set[str] | frozenset[str] = frozenset(),
    same_pkg_authz: set[str] | frozenset[str] = frozenset(),
    repo_sink_helpers: dict[str, tuple[int, str, str]] | None = None,
    repo_sanitizers: set[str] | frozenset[str] = frozenset(),
) -> list[Any]:
    if _is_test_rel(rel) or rel.lower().endswith(("_test.go", "_test.rs")):
        return []
    if gate_common.is_generated_source_text(text):
        return []
    lex_lang = "go" if ext == ".go" else "rust"
    text = _strip_c_comments_keep_lines(text, lang=lex_lang)
    findings: list[Any] = []
    if ext == ".go":
        local_defs = set(
            re.findall(r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(", text)
        ) | set(re.findall(r"\b([A-Za-z_]\w*)\s*:?=\s*func\s*\(", text))
        go_rs_imports = repo_index.resolve_go_imports(text) if repo_authz_helpers else {}
    else:
        local_defs = set(
            re.findall(r"\bfn\s+([A-Za-z_]\w*)\s*(?:<[^>]*>)?\s*\(", text)
        ) | set(
            re.findall(
                r"\blet\s+(?:mut\s+)?([A-Za-z_]\w*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:move\s+)?\|",
                text,
            )
        )
        go_rs_imports = repo_index.resolve_rust_imports(text) if repo_authz_helpers else {}

    ir_extra_authz: set[str] = set(same_pkg_authz)
    if repo_authz_helpers and go_rs_imports:
        authz_key = (
            repo_authz_helpers
            if isinstance(repo_authz_helpers, frozenset)
            else frozenset(repo_authz_helpers)
        )
        exact_or_suffix, by_pkg_segment = _build_authz_import_index(authz_key)
        for alias, imp_raw in go_rs_imports.items():
            imp_norm = imp_raw.replace("/", ".").strip(".")
            if imp_norm in exact_or_suffix:
                ir_extra_authz.add(alias)
            leaves = by_pkg_segment.get(imp_norm)
            if leaves:
                for leaf in leaves:
                    ir_extra_authz.add(f"{alias}.{leaf}")
    file_ir = code_ir.analyze_file_dataflow(
        text,
        lex_lang,
        extra_authz_helpers=ir_extra_authz,
        extra_sink_helpers=repo_sink_helpers,
        extra_sanitizers=repo_sanitizers,
        require_sink_or_route=True,
    )

    def add(rule_id: str, line: int, detail: str) -> None:
        findings.append(
            Finding(rule_id, "error", rel, line, messages.get(rule_id, rule_id), detail)
        )

    def _ir_has_authz_at(line: int) -> bool:
        for fn in file_ir.functions:
            if 0 <= fn.start_line - line <= 4:
                df = file_ir.dataflows.get(f"{fn.name}@{fn.start_line}")
                if df and df.has_authz:
                    return True
        return False

    def _has_authz_call(snip: str, line: int = 0) -> bool:
        if line and _ir_has_authz_at(line):
            return True
        code_snip = _strip_c_strings_keep_lines(snip, lang=lex_lang)
        if _AUTHZ_SEMANTIC_RE.search(code_snip):
            return True
        if file_ir.authz_helpers:
            for cm in re.finditer(
                r"(?<![.\w:])([A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)?)\s*\(", code_snip
            ):
                cn = cm.group(1).replace("::", ".")
                short = cn.rsplit(".", 1)[-1]
                if cn in file_ir.authz_helpers or short in file_ir.authz_helpers:
                    return True
        if not repo_authz_helpers:
            return False
        for cm in re.finditer(
            r"(?<![.\w:])([A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)?)\s*\(", code_snip
        ):
            cn = cm.group(1).replace("::", ".")
            if "." not in cn:
                if cn in go_rs_imports:
                    imp_t = go_rs_imports[cn].replace("/", ".").strip(".")
                    if imp_t in repo_authz_helpers or any(
                        a.endswith(f".{imp_t}") for a in repo_authz_helpers
                    ):
                        return True
                if cur_module and f"{cur_module}.{cn}" in repo_authz_helpers:
                    return True
                if cn in same_pkg_authz:
                    return True
                if (
                    cn not in local_defs
                    and cn not in same_pkg_defs
                    and any(a.endswith(f".{cn}") for a in repo_authz_helpers)
                ):
                    return True
            else:
                pkg_prefix, short = cn.rsplit(".", 1)
                if cn in repo_authz_helpers or (
                    cur_module and f"{cur_module}.{cn}" in repo_authz_helpers
                ):
                    return True
                if pkg_prefix in go_rs_imports:
                    imp_mod = go_rs_imports[pkg_prefix].replace("/", ".").strip(".")
                    imp_leaf = imp_mod.rsplit(".", 1)[-1]
                    if any(
                        a.endswith(f".{short}")
                        and (
                            a.rsplit(".", 1)[0] == imp_mod
                            or a.rsplit(".", 1)[0].endswith(f".{imp_mod}")
                            or imp_leaf in a.split(".")[:-1]
                        )
                        for a in repo_authz_helpers
                    ):
                        return True
                elif any(
                    a.endswith(f".{short}") and pkg_prefix in a.split(".")[:-1]
                    for a in repo_authz_helpers
                ):
                    return True
        return False

    if ext == ".go":
        for m in re.finditer(r'\bexec\.Command\s*\(\s*(?:"sh"|"bash")\s*,\s*"-c"', text):
            ln = text[: m.start()].count("\n") + 1
            add("SEC_APP_INJECTION_SQL_OR_CMD", ln, "exec.Command shell")
        for m in re.finditer(
            r'\bdb\.(?:Query|Exec)\s*\(\s*(?:fmt\.Sprintf\b|"[^"]*"\s*\+)', text
        ):
            ln = text[: m.start()].count("\n") + 1
            add("SEC_APP_INJECTION_SQL_OR_CMD", ln, "Go dynamic SQL query")
        for m in re.finditer(
            r"\bfilepath\.Join\s*\([^)]*(?:\br\.|\breq\.|\bc\.|Param\(|Query\(|FormValue\()",
            text,
        ):
            ln = text[: m.start()].count("\n") + 1
            add("SEC_APP_PATH_TRAVERSAL_OR_EXTRACT", ln, "Go filepath.Join on request input")
        for m in re.finditer(r"\bInsecureSkipVerify\s*:\s*true\b", text):
            ln = text[: m.start()].count("\n") + 1
            add("SEC_APP_CRYPTO_JWT_CORS", ln, "TLS InsecureSkipVerify")
        for m in re.finditer(
            r'\.\s*(?:GET|POST|PUT|PATCH|DELETE|HandleFunc)\s*\(\s*'
            r'"[^"]*(?::|\{)[^"]*id[^"]*"\s*,\s*func\s*\([^)]*\)\s*\{',
            text,
            re.I,
        ):
            ln = text[: m.start()].count("\n") + 1
            b_pos = m.end() - 1
            dep = 0
            b_end = b_pos
            while b_end < len(text):
                if text[b_end] == "{":
                    dep += 1
                elif text[b_end] == "}":
                    dep -= 1
                    if dep == 0:
                        break
                b_end += 1
            snip = text[m.start() : b_end + 1]
            if not _has_authz_call(snip, ln):
                add("SEC_APP_BOLA_MISSING_AUTHZ", ln, "Go ID route missing authz/ownership check")
    else:
        for m in re.finditer(
            r'\bCommand::new\s*\(\s*(?:"sh"|"bash")\s*\)\s*\.arg\s*\(\s*"-c"', text
        ):
            ln = text[: m.start()].count("\n") + 1
            add("SEC_APP_INJECTION_SQL_OR_CMD", ln, "Command::new shell")
        for m in re.finditer(r"\bsqlx::query\s*\(\s*&\s*format!\s*\(", text):
            ln = text[: m.start()].count("\n") + 1
            add("SEC_APP_INJECTION_SQL_OR_CMD", ln, "Rust format! SQL query")
        for m in re.finditer(r"\bdanger_accept_invalid_certs\s*\(\s*true\s*\)", text):
            add("SEC_APP_CRYPTO_JWT_CORS", text[: m.start()].count("\n") + 1, "TLS invalid certs")
        for m in re.finditer(
            r'#\[\s*(?:get|post|put|patch|delete)\s*\(\s*"[^"]*\{[^"]*id[^"]*\}[^"]*"\s*\)\s*\]',
            text,
            re.I,
        ):
            ln = text[: m.start()].count("\n") + 1
            b_pos = text.find("{", m.end())
            if b_pos != -1:
                dep = 0
                b_end = b_pos
                while b_end < len(text):
                    if text[b_end] == "{":
                        dep += 1
                    elif text[b_end] == "}":
                        dep -= 1
                        if dep == 0:
                            break
                    b_end += 1
                snip = text[m.start() : b_end + 1]
            else:
                snip = text[m.start() : m.end() + 400]
            if not _has_authz_call(snip, ln):
                add("SEC_APP_BOLA_MISSING_AUTHZ", ln, "Rust ID route missing authz/ownership check")
    findings.extend(scan_ir_taint_flows(text, rel, lex_lang, messages, findings, file_ir=file_ir))
    return findings


def _scan_java(
    text: str,
    rel: str,
    messages: dict[str, str],
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
    repo_sink_helpers: dict[str, tuple[int, str, str]] | None = None,
    repo_sanitizers: set[str] | frozenset[str] = frozenset(),
) -> list[Any]:
    norm = rel.replace("\\", "/").lower()
    if _is_test_rel(rel) or "/src/test/" in norm or norm.endswith("test.java"):
        return []
    if gate_common.is_generated_source_text(text):
        return []
    text = _strip_c_comments_keep_lines(text, lang="java")
    java_extra_authz: set[str] = set()
    for h in repo_authz_helpers:
        short = h.rsplit(".", 1)[-1]
        java_extra_authz.add(short)
        parts = h.split(".")
        if len(parts) >= 2:
            java_extra_authz.add(f"{parts[-2]}.{parts[-1]}")
    file_ir = code_ir.analyze_file_dataflow(
        text,
        "java",
        extra_authz_helpers=java_extra_authz,
        extra_sink_helpers=repo_sink_helpers,
        extra_sanitizers=repo_sanitizers,
        require_sink_or_route=True,
    )
    findings: list[Any] = []

    def add(rule_id: str, line: int, detail: str) -> None:
        findings.append(
            Finding(rule_id, "error", rel, line, messages.get(rule_id, rule_id), detail)
        )

    for m in re.finditer(
        r"\bObjectInputStream\s*\([^)]*\)\s*\.readObject\s*\(|\bnew\s+ObjectInputStream\b"
        r"|\bnew\s+XMLDecoder\s*\(|\.(?:enableDefaultTyping|activateDefaultTyping)\s*\(",
        text,
    ):
        ln = text[: m.start()].count("\n") + 1
        add("SEC_APP_UNSAFE_DESER_OR_EVAL", ln, "Java unsafe deserialization")
    for m in re.finditer(r"\bDocumentBuilderFactory\.newInstance\s*\(", text):
        ln = text[: m.start()].count("\n") + 1
        win_xxe = text[m.start() : m.end() + 300]
        if "disallow-doctype-decl" not in win_xxe:
            add("SEC_APP_UNSAFE_DESER_OR_EVAL", ln, "Java XXE missing disallow-doctype-decl")
    for m in re.finditer(r"\bRuntime\.getRuntime\(\)\.exec\s*\(", text):
        add("SEC_APP_INJECTION_SQL_OR_CMD", text[: m.start()].count("\n") + 1, "Runtime.exec()")
    for m in re.finditer(
        r'\bexecute(?:Query|Update)\s*\(\s*(?:"[^"]*"\s*\+|[^)]*\+\s*[A-Za-z_])'
        r"|@(?:Select|Update|Delete|Insert)\s*\([^)]*\$\{[A-Za-z_]\w*\}",
        text,
    ):
        add("SEC_APP_INJECTION_SQL_OR_CMD", text[: m.start()].count("\n") + 1, "Java dynamic SQL")
    masked = _mask_c_strings_keep_offsets(text, lang="java")
    class_m = re.search(r"\b(?:class|interface)\s+[A-Za-z_]\w*", masked)
    class_hdr = text[: class_m.start()] if class_m else ""
    class_authz = bool(
        re.search(r"@(?:PreAuthorize|Secured|RolesAllowed)\b", class_hdr)
    )
    client_spans: list[tuple[int, int]] = []
    n_txt = len(masked)
    for cm in re.finditer(r"@RegisterRestClient\b", masked):
        pos = cm.end()
        while pos < n_txt:
            while pos < n_txt and masked[pos].isspace():
                pos += 1
            if pos < n_txt and masked[pos] == "(":
                pos = _extract_balanced_call(masked, pos)
                if pos == -1:
                    break
                pos += 1
            elif pos < n_txt and masked[pos] == "@":
                am = re.match(r"@[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", masked[pos:])
                if not am:
                    break
                pos += am.end()
            else:
                km = re.match(
                    r"(?:public|protected|private|abstract|static|final|sealed|non-sealed)\b",
                    masked[pos:],
                )
                if km:
                    pos += km.end()
                else:
                    break
        if pos < 0 or pos >= n_txt:
            continue
        hm = re.match(r"(?:interface|class)\s+[A-Za-z_]\w*[^{;]*\{", masked[pos:])
        if not hm:
            continue
        brace_pos = pos + hm.end() - 1
        depth = 0
        c_end = brace_pos
        while c_end < n_txt:
            if masked[c_end] == "{":
                depth += 1
            elif masked[c_end] == "}":
                depth -= 1
                if depth == 0:
                    break
            c_end += 1
        client_spans.append((cm.start(), c_end))
    local_java_defs = set(
        re.findall(
            r"\b(?:(?:public|private|protected|static|final)\s+)*[\w<>\[\]]+\s+([A-Za-z_]\w*)\s*\(",
            text,
        )
    )
    for m in re.finditer(
        r"@(?:(?:Get|Post|Put|Patch|Delete|Request)Mapping|Path)\s*\([^)]*\{[^}]*id[^}]*\}[^)]*\)",
        text,
        re.I,
    ):
        if class_authz or any(s <= m.start() <= e for s, e in client_spans):
            continue
        ln = text[: m.start()].count("\n") + 1
        ann_start = m.start()
        while ann_start > 0:
            j = ann_start - 1
            while j >= 0 and masked[j].isspace():
                j -= 1
            if j < 0:
                break
            if masked[j] == ")":
                p_dep = 0
                k = j
                while k >= 0:
                    if masked[k] == ")":
                        p_dep += 1
                    elif masked[k] == "(":
                        p_dep -= 1
                        if p_dep == 0:
                            break
                    k -= 1
                if k < 0 or p_dep != 0:
                    break
                j = k - 1
                while j >= 0 and masked[j].isspace():
                    j -= 1
            if j >= 0 and (masked[j].isalnum() or masked[j] == "_"):
                while j >= 0 and (masked[j].isalnum() or masked[j] in "_."):
                    j -= 1
                if j >= 0 and masked[j] == "@":
                    ann_start = j
                    continue
            break
        brace = masked.find("{", m.end())
        if brace == -1:
            win = text[ann_start : m.end() + 300]
        else:
            depth = 0
            b_end = brace
            while b_end < n_txt:
                if masked[b_end] == "{":
                    depth += 1
                elif masked[b_end] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                b_end += 1
            win = text[ann_start : b_end + 1]
        code_win = _strip_c_strings_keep_lines(win)
        has_authz = bool(_AUTHZ_SEMANTIC_RE.search(code_win))
        if not has_authz:
            for fn in file_ir.functions:
                if 0 <= fn.start_line - ln <= 4:
                    df = file_ir.dataflows.get(f"{fn.name}@{fn.start_line}")
                    if df and df.has_authz:
                        has_authz = True
                        break
        if not has_authz and file_ir.authz_helpers:
            for cm in re.finditer(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(", code_win):
                cn = cm.group(1)
                if cn in file_ir.authz_helpers or cn.rsplit(".", 1)[-1] in file_ir.authz_helpers:
                    has_authz = True
                    break
        if not has_authz and repo_authz_helpers:
            for cm in re.finditer(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(", code_win):
                cn = cm.group(1)
                if "." not in cn:
                    if cur_module and f"{cur_module}.{cn}" in repo_authz_helpers:
                        has_authz = True
                        break
                    if cn not in local_java_defs and any(
                        a.endswith(f".{cn}") for a in repo_authz_helpers
                    ):
                        has_authz = True
                        break
                else:
                    pkg_prefix, short = cn.rsplit(".", 1)
                    if cn in repo_authz_helpers or (
                        cur_module and f"{cur_module}.{cn}" in repo_authz_helpers
                    ):
                        has_authz = True
                        break
                    if any(
                        a.endswith(f".{short}") and pkg_prefix in a.split(".")[:-1]
                        for a in repo_authz_helpers
                    ):
                        has_authz = True
                        break
        if not has_authz:
            kind = "JAX-RS" if m.group(0).lstrip().lower().startswith("@path") else "Spring"
            add("SEC_APP_BOLA_MISSING_AUTHZ", ln, f"{kind} ID route missing authz/ownership check")
    findings.extend(scan_ir_taint_flows(text, rel, "java", messages, findings, file_ir=file_ir))
    return findings
