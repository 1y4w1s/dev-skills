from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import re
import shutil as shutil  # noqa: F401
import subprocess as subprocess  # noqa: F401
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import gate_common
import repo_index
from sec_constants import (  # noqa: F401
    _CRYPTO_SIG_RE,
    _NON_CRYPTO_SIG_RE,
    AGENT_CONFIG_WRITE_RE,
    BARE_IP_EXFIL_RE,
    DOCKER_DIGEST_RE,
    EXTRA_INDEX_RE,
    GHA_SHA_RE,
    GHA_UNTRUSTED_EXPR_RE,
    GO_RS_EXTS,
    JAVA_EXTS,
    JS_TS_EXTS,
    MCP_FILENAMES,
    NPM_INSTALL_RE,
    PATH_NAME_RE,
    PIPE_SH_RE,
    PKG_VER_PIN_RE,
    PY_EXTS,
    SEC_RULE_IDS,
    SECRET_NAME_RE,
    SH_EXTS,
    SIG_NAME_RE,
    SKIP_DIRS,
    SUPPORTED_EXTS,
    SUSPICIOUS_PKG_HOOK_RE,
    YAML_EXTS,
    Finding,
    GateReport,
    UnknownItem,
    _is_excluded,
    _is_test_rel,
    _normalize_excludes,
    load_locale,
)
from sec_lang_scanners import (
    _AUTHZ_SEMANTIC_RE as _AUTHZ_SEMANTIC_RE,
)
from sec_lang_scanners import (
    _mask_c_strings_keep_offsets as _mask_c_strings_keep_offsets,
)
from sec_lang_scanners import (
    _scan_go_rust,
    _scan_java,
)
from sec_lang_scanners import (
    _strip_c_comments_keep_lines as _strip_c_comments_keep_lines,
)
from sec_supply_chain import (  # noqa: F401
    _SEMGREP_BIN_CACHE as _SEMGREP_BIN_CACHE,
)
from sec_supply_chain import (  # noqa: F401
    _check_dockerignore as _check_dockerignore,
)
from sec_supply_chain import (
    _extract_vue_scripts,
    _is_scannable_file,
    _is_skill_markdown,
    _run_semgrep_scan,
    _scan_client_bundle_secrets,
    _scan_json_config,
    _scan_other_text,
    _scan_secret_literals,
    _scan_skill_markdown,
    _scan_workflow_yaml,
)
from sec_supply_chain import (  # noqa: F401
    _resolve_semgrep_bin as _resolve_semgrep_bin,
)

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None  # type: ignore[assignment]

from sec_constants import (  # noqa: F401
    _ALLOWLIST_NAME_RE,
    _BLOCKLIST_NAME_RE,
    _HOST_BOUNDARY_RE,
    _PATH_BOUNDARY_RE,
    BOLA_AUTHZ_RE,
)
from sec_js_scanner import (  # noqa: F401
    _extract_balanced_call,
    _is_browser_client_js,
    _js_snip_has_authz_helper,
    _scan_js_ts,
    _strip_js_comments_and_strings,
)
from sec_py_helpers import (  # noqa: F401
    _IP_PROP_TOKENS,
    _REQ_SOURCE_ATTRS,
    _SKIP_EVAL_NODES,
    _UNCONDITIONAL_STMTS,
    BOLA_PATH_PARAM_RE,
    _build_python_repo_index,
    _call_taint_kind,
    _collect_import_aliases,
    _collect_ip_helpers,
    _collect_middleware_auth_prefixes,
    _collect_taint_summaries,
    _dotted_name,
    _has_any_ip_prop_token,
    _has_path_sep_suffix,
    _is_const_bool,
    _is_const_str,
    _is_const_str_or_tuple,
    _is_session_ctor_name,
    _is_verified_url_sanitizer,
    _iter_unconditional_nodes,
    _kwarg_map,
    _read_text_safely,
    _resolve_dotted_name,
    _taint_expr_kind,
)

_NON_PATH_TEXT_RE = re.compile(
    r"(?:prompt|content|message|msg|text|body|header|html|markdown|"
    r"instruction|template|subject|title|label|banner|greeting|snippet|summary|payload)",
    re.IGNORECASE,
)
_STRICT_PATH_TOKEN_RE = re.compile(r"(?:path|dir|file|root|folder|dest|target_dir)", re.IGNORECASE)


def _index_py_worker(
    item: tuple[str, str],
) -> tuple[dict[str, set[str]], dict[str, set[str]], list[str]]:
    p_str, mod_dotted = item
    p = Path(p_str)
    text = _read_text_safely(p)
    if text is None:
        return {}, {}, []
    try:
        tree = gate_common.parse_python_ast_cached(p, text)
    except SyntaxError:
        return {}, {}, []
    aliases = _collect_import_aliases(tree)
    has_ip_token = _has_any_ip_prop_token(text)
    has_session_token = "Session" in text or "Client" in text
    mod_funcs = (
        {
            st.name: st
            for st in tree.body
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        if has_ip_token
        else None
    )
    mod_ip_helpers = _collect_ip_helpers(mod_funcs, aliases) if mod_funcs else None
    raw_factories: dict[str, set[str]] = {}
    raw_sanitizers: dict[str, set[str]] = {}
    defined_names: list[str] = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined_names.append(stmt.name)
            is_fac = has_session_token and any(
                isinstance(sub, ast.Return)
                and isinstance(sub.value, ast.Call)
                and _is_session_ctor_name(_resolve_dotted_name(sub.value.func, aliases))
                for sub in ast.walk(stmt)
            )
            if is_fac and mod_dotted:
                raw_factories.setdefault(stmt.name, set()).add(f"{mod_dotted}.{stmt.name}")
            if (
                has_ip_token
                and _is_verified_url_sanitizer(
                    stmt, aliases, mod_funcs, ip_helpers=mod_ip_helpers
                )
                and mod_dotted
            ):
                raw_sanitizers.setdefault(stmt.name, set()).add(f"{mod_dotted}.{stmt.name}")
    return raw_factories, raw_sanitizers, defined_names


def _scan_py_worker(
    item: tuple[
        str, str, dict[str, str], frozenset[str], frozenset[str], bool, frozenset[str], str
    ],
) -> tuple[list[Finding], list[UnknownItem]]:
    p_str, rel, messages, repo_factories, repo_sanitizers, is_gen, repo_authz, cur_mod = item
    p = Path(p_str)
    text = _read_text_safely(p)
    if text is None:
        return [], [
            UnknownItem(
                "SEC_DECODE_ERROR", rel, 1, messages.get("SEC_DECODE_ERROR", "Decode error")
            )
        ]
    f_py, u_py = _scan_python(
        text, rel, messages, repo_factories, repo_sanitizers,
        preparsed=None, repo_authz_helpers=repo_authz, cur_module=cur_mod,
    )
    if is_gen:
        f_py = [
            Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail) for f in f_py
        ]
    return f_py, u_py



def _check_py_bola_route(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    aliases: dict[str, str],
    add: Any,
    middleware_prefixes: set[str] | frozenset[str] = frozenset(),
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> None:
    route_path: str | None = None
    for dec in fn_node.decorator_list:
        if not isinstance(dec, ast.Call):
            continue
        dname = _resolve_dotted_name(dec.func, aliases)
        if dname.endswith((".get", ".post", ".put", ".patch", ".delete", ".route")) and dec.args:
            a0 = dec.args[0]
            if _is_const_str(a0) and BOLA_PATH_PARAM_RE.search(a0.value):
                route_path = a0.value
                break
        if BOLA_AUTHZ_RE.search(dname):
            return
    if route_path is None:
        return
    if any(route_path == pfx or route_path.startswith(pfx + "/") for pfx in middleware_prefixes):
        return
    path_params = {
        m.group(1) or m.group(2)
        for m in re.finditer(r"\{([a-zA-Z_][\w]*)\}|<(?:[a-zA-Z_]+:)?([a-zA-Z_][\w]*)>", route_path)
    }
    principal_re = re.compile(
        r"(?:current_user|tenant_id|org_id|org_role|actor_id|auth(?:z|enticat|oriz)?|"
        r"principal|login_required|permission|authorize|403|forbidden)",
        re.I,
    )
    for dec in fn_node.decorator_list:
        if principal_re.search(ast.dump(dec)):
            return

    def _is_log_call(call: ast.Call) -> bool:
        cname = _resolve_dotted_name(call.func, aliases)
        short = cname.rsplit(".", 1)[-1] if cname else ""
        return (
            short in {"print", "debug", "info", "warning", "warn", "error", "exception", "critical"}
            or cname.startswith(("logger.", "logging.", "log."))
        )

    def _uses_principal_for_authz(nodes: list[ast.stmt], names_re: re.Pattern[str]) -> bool:
        for st in nodes:
            for sub in ast.walk(st):
                if (
                    isinstance(sub, ast.Expr)
                    and isinstance(sub.value, ast.Call)
                    and _is_log_call(sub.value)
                ):
                    continue
                if (
                    isinstance(sub, (ast.If, ast.Assert, ast.Compare))
                    and names_re.search(ast.dump(sub))
                ):
                    return True
                if isinstance(sub, ast.Call) and not _is_log_call(sub):
                    if names_re.search(ast.dump(sub)):
                        return True
        for st in nodes:
            if (
                isinstance(st, ast.Expr)
                and isinstance(st.value, ast.Call)
                and _is_log_call(st.value)
            ):
                continue
            if isinstance(st, (ast.Return, ast.Assign, ast.AnnAssign, ast.AugAssign)):
                val = getattr(st, "value", None)
                if isinstance(val, ast.Call) and _is_log_call(val):
                    continue
            if names_re.search(ast.dump(st)):
                return True
        return False

    arg_principals = [
        arg.arg
        for arg in (*fn_node.args.posonlyargs, *fn_node.args.args, *fn_node.args.kwonlyargs)
        if arg.arg not in path_params and principal_re.search(arg.arg)
    ]
    if arg_principals:
        arg_pat = re.compile(r"\b(?:" + "|".join(re.escape(a) for a in arg_principals) + r")\b")
        if _uses_principal_for_authz(fn_node.body, arg_pat):
            return
    for dflt in (*fn_node.args.defaults, *(d for d in fn_node.args.kw_defaults if d is not None)):
        d_txt = ast.dump(dflt)
        if BOLA_AUTHZ_RE.search(d_txt):
            return
    if _uses_principal_for_authz(fn_node.body, principal_re):
        return
    if repo_authz_helpers:
        for sub in ast.walk(fn_node):
            if isinstance(sub, ast.Call):
                cname = _resolve_dotted_name(sub.func, aliases)
                cands = {cname} if cname else set()
                if cur_module and cname and "." not in cname:
                    cands.add(f"{cur_module}.{cname}")
                if cands & repo_authz_helpers:
                    return
                short = cname.rsplit(".", 1)[-1] if cname else ""
                if short == "Depends" and sub.args:
                    dname = _resolve_dotted_name(sub.args[0], aliases)
                    dcands = {dname} if dname else set()
                    if cur_module and dname and "." not in dname:
                        dcands.add(f"{cur_module}.{dname}")
                    if dcands & repo_authz_helpers:
                        return
    add(
        "SEC_APP_BOLA_MISSING_AUTHZ",
        fn_node.lineno,
        f"Route '{route_path}' handler '{fn_node.name}' takes object ID without auth/tenant check",
    )



def _iter_literal_str_elts(node: ast.AST) -> list[str]:
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return [
            elt.value
            for elt in node.elts
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
        ]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    return []


def _scan_python_weak_allowlist(tree: ast.Module, add: Any) -> None:
    and_allow_nodes: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            has_allow = any(
                isinstance(v, ast.Compare)
                and any(
                    _ALLOWLIST_NAME_RE.search(_dotted_name(c).rsplit(".", 1)[-1])
                    for c in v.comparators
                )
                for v in node.values
            )
            if has_allow:
                for v in node.values:
                    and_allow_nodes.add(id(v))
            continue
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.AST):
            for tgt in node.targets:
                tname = _dotted_name(tgt).rsplit(".", 1)[-1]
                if tname and _ALLOWLIST_NAME_RE.search(tname):
                    vals = [v.strip().lower() for v in _iter_literal_str_elts(node.value)]
                    if any(v in {"*", "all", "*.*"} for v in vals):
                        add(
                            "SEC_AGENT_WEAK_ALLOWLIST",
                            node.lineno,
                            f"Wildcard allowlist {tname!r} permits unrestricted access",
                        )
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            tname = _dotted_name(node.target).rsplit(".", 1)[-1]
            if tname and _ALLOWLIST_NAME_RE.search(tname):
                vals = [v.strip().lower() for v in _iter_literal_str_elts(node.value)]
                if any(v in {"*", "all", "*.*"} for v in vals):
                    add(
                        "SEC_AGENT_WEAK_ALLOWLIST",
                        node.lineno,
                        f"Wildcard allowlist {tname!r} permits unrestricted access",
                    )
        elif isinstance(node, ast.Compare) and id(node) not in and_allow_nodes:
            if isinstance(node.left, (ast.Name, ast.Attribute, ast.Subscript)):
                for op, comp in zip(node.ops, node.comparators, strict=True):
                    cname = _dotted_name(comp).rsplit(".", 1)[-1]
                    if isinstance(op, ast.NotIn) and cname and _BLOCKLIST_NAME_RE.search(cname):
                        add(
                            "SEC_AGENT_WEAK_ALLOWLIST",
                            node.lineno,
                            f"Blocklist-only authorization not in {cname}; use allowlist",
                        )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
            recv = _dotted_name(node.func.value)
            arg0 = node.args[0]
            if node.func.attr == "endswith" and _HOST_BOUNDARY_RE.search(recv):
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    val = arg0.value
                    if (
                        "." in val and not val.startswith(".")
                        and "/" not in val and "\\" not in val
                    ):
                        add(
                            "SEC_AGENT_WEAK_ALLOWLIST",
                            node.lineno,
                            f"Unanchored host suffix {recv}.endswith({val!r}) misses dot",
                        )
            elif node.func.attr == "startswith" and _PATH_BOUNDARY_RE.search(recv):
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    val = arg0.value
                    has_sep = val.endswith(("/", "\\"))
                    has_slash = "/" in val or "\\" in val
                    if (
                        len(val) > 1
                        and val not in {"./", "../", ".\\", "..\\"}
                        and not has_sep
                        and has_slash
                    ):
                        add(
                            "SEC_AGENT_WEAK_ALLOWLIST",
                            node.lineno,
                            f"Unanchored path prefix {recv}.startswith({val!r})",
                        )


def _scan_python(
    text: str,
    rel: str,
    messages: dict[str, str],
    repo_session_factories: set[str] | frozenset[str] = frozenset(),
    repo_url_sanitizers: set[str] | frozenset[str] = frozenset(),
    preparsed: tuple[ast.Module, dict[str, str]] | None = None,
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    if preparsed is not None:
        tree, aliases = preparsed
    else:
        try:
            tree = gate_common.parse_python_ast(text, filename=rel)
        except SyntaxError as exc:
            unknowns.append(
                UnknownItem(
                    "SEC_SYNTAX_ERROR",
                    rel,
                    exc.lineno or 1,
                    f"SyntaxError: {exc.msg}",
                )
            )
            return findings, unknowns
        aliases = _collect_import_aliases(tree)

    def add(
        rule_id: str,
        line: int,
        detail: str,
        *,
        trace: tuple[gate_common.TraceStep, ...] = (),
    ) -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity="error",
                file=rel,
                line=line,
                message=messages.get(rule_id, rule_id),
                detail=detail,
                trace=trace,
            )
        )

    is_setup_py = Path(rel).name == "setup.py"
    http_calls: list[tuple[int, str, dict[str, ast.AST], ast.AST | None, bool, bool, bool]] = []
    tainted_vars: set[str] = set()
    taint_summaries = _collect_taint_summaries(tree)
    module_mcp_vars: set[str] = set()
    middleware_prefixes = (
        _collect_middleware_auth_prefixes(tree, aliases)
        if (".middleware" in text or ".before_request" in text)
        else set()
    )
    loader_vars: dict[str, str] = {}
    bool_vars: dict[str, bool] = {}
    dict_vars: dict[str, ast.Dict] = {}
    http_session_vars: set[str] = set()
    no_redirect_session_vars: set[str] = set()
    partial_http_vars: set[str] = set()
    session_factory_funcs: set[str] = set(repo_session_factories)
    url_sanitizers: set[str] = set(repo_url_sanitizers)
    urlparse_calls: set[tuple[int, int]] = set()
    has_path_check_hint = (
        "is_relative_to" in text or "commonpath" in text or "realpath" in text
    )

    def _is_http_session_call(call_node: ast.Call) -> bool:
        cname = _resolve_dotted_name(call_node.func, aliases)
        if cname in session_factory_funcs or any(
            cname.endswith("." + f) for f in session_factory_funcs if "." in f
        ):
            return True
        if cname.startswith(("requests.", "httpx.", "aiohttp.", "urllib3.")) and (
            cname.lower().endswith(("session", "asyncclient", "client", "clientsession"))
        ):
            return True
        if cname == "urllib.request.build_opener":
            return True
        return False

    has_ip_token = _has_any_ip_prop_token(text)
    has_random_token = "random" in text
    has_session_token = "Session" in text or "Client" in text or bool(session_factory_funcs)
    mod_funcs = (
        {
            st.name: st
            for st in tree.body
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        if has_ip_token
        else None
    )
    mod_ip_helpers = _collect_ip_helpers(mod_funcs, aliases) if mod_funcs else None
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if has_session_token:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Call):
                        if _is_http_session_call(sub.value):
                            session_factory_funcs.add(stmt.name)
                            break
            if has_ip_token and _is_verified_url_sanitizer(
                stmt, aliases, mod_funcs, ip_helpers=mod_ip_helpers
            ):
                url_sanitizers.add(stmt.name)
    url_sanitizer_suffixes = frozenset("." + u for u in url_sanitizers if "." in u)

    no_redirect_handlers: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, ast.ClassDef) and any(
            _resolve_dotted_name(b, aliases).endswith("HTTPRedirectHandler")
            for b in stmt.bases
        ):
            for c_st in stmt.body:
                if isinstance(c_st, ast.FunctionDef) and c_st.name == "redirect_request":
                    if any(
                        isinstance(r_st, ast.Return)
                        and isinstance(r_st.value, ast.Constant)
                        and r_st.value.value is None
                        for r_st in ast.walk(c_st)
                    ):
                        no_redirect_handlers.add(stmt.name)

    def _ctor_disables_redirects(call_node: ast.Call) -> bool:
        ckw = _kwarg_map(call_node)
        if _is_const_bool(
            ckw.get("follow_redirects", ast.Constant(True)), False
        ) or _is_const_bool(ckw.get("allow_redirects", ast.Constant(True)), False):
            return True
        cfn = _resolve_dotted_name(call_node.func, aliases)
        if cfn in {"urllib.request.build_opener", "build_opener"} and no_redirect_handlers:
            for arg in call_node.args:
                if isinstance(arg, ast.Name) and arg.id in no_redirect_handlers:
                    return True
                if (
                    isinstance(arg, ast.Call)
                    and isinstance(arg.func, ast.Name)
                    and arg.func.id in no_redirect_handlers
                ):
                    return True
        return False

    for sub in ast.walk(tree):
        if isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Call):
            cname = _resolve_dotted_name(sub.value.func, aliases)
            if _is_http_session_call(sub.value):
                no_redir = _ctor_disables_redirects(sub.value)
                for tgt in sub.targets:
                    if isinstance(tgt, ast.Name):
                        http_session_vars.add(tgt.id)
                        if no_redir:
                            no_redirect_session_vars.add(tgt.id)
                    elif isinstance(tgt, ast.Attribute):
                        http_session_vars.add(tgt.attr)
                        if no_redir:
                            no_redirect_session_vars.add(tgt.attr)
            elif (
                cname in {"import_module", "importlib.import_module"}
                and sub.value.args
                and _is_const_str(sub.value.args[0])
                and sub.value.args[0].value.split(".", 1)[0] in {"requests", "httpx", "aiohttp"}
            ):
                for tgt in sub.targets:
                    if isinstance(tgt, ast.Name):
                        aliases[tgt.id] = sub.value.args[0].value
            elif cname in {"partial", "functools.partial"} and sub.value.args:
                wrapped_arg = sub.value.args[0]
                wrapped = _resolve_dotted_name(wrapped_arg, aliases)
                if wrapped.startswith(("requests.", "httpx.", "aiohttp.", "urllib.request.")) or (
                    isinstance(wrapped_arg, ast.Attribute)
                    and isinstance(wrapped_arg.value, ast.Call)
                    and _is_http_session_call(wrapped_arg.value)
                ):
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Name):
                            partial_http_vars.add(tgt.id)
        elif isinstance(sub, ast.AnnAssign) and isinstance(sub.value, ast.Call):
            if _is_http_session_call(sub.value):
                no_redir = _ctor_disables_redirects(sub.value)
                if isinstance(sub.target, ast.Name):
                    http_session_vars.add(sub.target.id)
                    if no_redir:
                        no_redirect_session_vars.add(sub.target.id)
                elif isinstance(sub.target, ast.Attribute):
                    http_session_vars.add(sub.target.attr)
                    if no_redir:
                        no_redirect_session_vars.add(sub.target.attr)
        elif isinstance(sub, (ast.With, ast.AsyncWith)):
            for item in sub.items:
                if isinstance(item.context_expr, ast.Call):
                    if _is_http_session_call(item.context_expr) and isinstance(
                        item.optional_vars, ast.Name
                    ):
                        http_session_vars.add(item.optional_vars.id)
                        if _ctor_disables_redirects(item.context_expr):
                            no_redirect_session_vars.add(item.optional_vars.id)

    def _walk_non_scope(node_root: ast.AST):
        stack = [node_root]
        while stack:
            cur = stack.pop()
            yield cur
            for ch in reversed(list(ast.iter_child_nodes(cur))):
                if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    stack.append(ch)

    def _collect_ip_checked_vars(
        scope_node: ast.AST, scope_nodes: list[ast.AST]
    ) -> dict[str, int]:
        checked: dict[str, int] = {}
        body_stmts = getattr(scope_node, "body", [scope_node])
        has_ip_prop = False
        has_reject = False
        for nd in scope_nodes:
            if not has_ip_prop and isinstance(nd, ast.Attribute) and nd.attr in {
                "is_private",
                "is_loopback",
                "is_link_local",
                "is_global",
                "is_reserved",
                "is_multicast",
            }:
                has_ip_prop = True
            if not has_reject and (
                isinstance(nd, ast.Raise)
                or (
                    isinstance(nd, ast.Return)
                    and isinstance(nd.value, ast.Constant)
                    and nd.value.value in (False, None)
                )
                or (
                    isinstance(nd, ast.Call)
                    and _resolve_dotted_name(nd.func, aliases).endswith("abort")
                )
            ):
                has_reject = True
            if has_ip_prop and has_reject:
                break
        has_ip_guard = has_ip_prop and has_reject
        def _walk_checked_stmts(stmts: list[ast.stmt]) -> list[ast.stmt]:
            out_stmts: list[ast.stmt] = []
            for st in stmts:
                if isinstance(st, _UNCONDITIONAL_STMTS):
                    out_stmts.append(st)
                elif (
                    isinstance(st, ast.Try)
                    and st.handlers
                    and all(
                        h.body and isinstance(h.body[-1], (ast.Return, ast.Raise))
                        for h in st.handlers
                    )
                ):
                    out_stmts.extend(_walk_checked_stmts(st.body))
                    out_stmts.extend(_walk_checked_stmts(st.orelse))
            return out_stmts

        assign_srcs: dict[str, set[str]] = {}
        for b_stmt in _walk_checked_stmts(body_stmts):
            if (
                isinstance(b_stmt, ast.Assign)
                and len(b_stmt.targets) == 1
                and isinstance(b_stmt.targets[0], ast.Name)
            ):
                tgt_name = b_stmt.targets[0].id
                if tgt_name in checked and b_stmt.lineno > checked[tgt_name]:
                    if not (isinstance(b_stmt.value, ast.Name) and b_stmt.value.id == tgt_name):
                        checked.pop(tgt_name, None)
                assign_srcs[tgt_name] = {
                    nd.id
                    for nd in _iter_unconditional_nodes(b_stmt.value)
                    if isinstance(nd, ast.Name)
                }
            nodes_ordered = sorted(
                (nd for nd in _iter_unconditional_nodes(b_stmt) if hasattr(nd, "lineno")),
                key=lambda nd: (getattr(nd, "lineno", 0), getattr(nd, "col_offset", 0)),
            )
            for sub in nodes_ordered:
                if isinstance(sub, ast.Call):
                    cname = _resolve_dotted_name(sub.func, aliases)
                    is_san = cname in url_sanitizers or (
                        bool(url_sanitizer_suffixes)
                        and "." in cname
                        and any(
                            cname[i:] in url_sanitizer_suffixes
                            for i, ch in enumerate(cname)
                            if ch == "."
                        )
                    )
                    is_raw_ip = has_ip_guard and (
                        cname.startswith("ipaddress.") or cname in {"ip_address", "ip_network"}
                    )
                    if is_san or is_raw_ip:
                        for arg in [*sub.args, *(kw.value for kw in sub.keywords)]:
                            if isinstance(arg, ast.Name):
                                checked.setdefault(arg.id, sub.lineno)
                                for src_id in assign_srcs.get(arg.id, ()):
                                    checked.setdefault(src_id, sub.lineno)
                        if (
                            is_san
                            and isinstance(b_stmt, ast.Assign)
                            and b_stmt.value is sub
                            and len(b_stmt.targets) == 1
                            and isinstance(b_stmt.targets[0], ast.Name)
                        ):
                            checked.setdefault(b_stmt.targets[0].id, sub.lineno)
                elif isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Name):
                    src_line = checked.get(sub.value.id)
                    if src_line is not None and sub.lineno > src_line:
                        for tgt in sub.targets:
                            if isinstance(tgt, ast.Name):
                                checked.setdefault(tgt.id, sub.lineno)
                elif isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Call):
                    req_fn = _resolve_dotted_name(sub.value.func, aliases)
                    if req_fn in {"urllib.request.Request", "Request"}:
                        req_url = (
                            sub.value.args[0]
                            if sub.value.args
                            else _kwarg_map(sub.value).get("url")
                        )
                        if isinstance(req_url, ast.Name) and req_url.id in checked:
                            for tgt in sub.targets:
                                if isinstance(tgt, ast.Name):
                                    checked.setdefault(tgt.id, sub.lineno)
        return checked

    def _iter_scope_containers(stmts: list[ast.stmt]) -> list[ast.AST]:
        out: list[ast.AST] = []
        for st in stmts:
            if isinstance(st, ast.ClassDef):
                out.extend(_iter_scope_containers(st.body))
            elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append(st)
                out.extend(_iter_scope_containers(st.body))
        return out

    ip_checked_calls: set[tuple[int, int]] = set()
    has_urlparse_token = "urlparse" in text
    if has_urlparse_token or url_sanitizers or has_ip_token:
        for stmt in [tree, *_iter_scope_containers(tree.body)]:
            scope_nodes = list(_walk_non_scope(stmt))
            scope_calls = [
                sub
                for sub in scope_nodes
                if isinstance(sub, ast.Call)
                and not isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            ]
            if has_urlparse_token and any(
                _resolve_dotted_name(sub.func, aliases) in {"urlparse", "urllib.parse.urlparse"}
                for sub in scope_calls
            ):
                for sub in scope_calls:
                    urlparse_calls.add((sub.lineno, sub.col_offset))
            if not (url_sanitizers or has_ip_token):
                continue
            scope_vars = _collect_ip_checked_vars(stmt, scope_nodes)
            if not scope_vars:
                continue
            for sub in scope_calls:
                sub_kw = _kwarg_map(sub)
                sub_fn = _resolve_dotted_name(sub.func, aliases)
                url_node = (
                    (
                        sub_kw.get("url")
                        or (
                            sub.args[1]
                            if len(sub.args) >= 2
                            else (sub.args[0] if sub.args else None)
                        )
                    )
                    if sub_fn.endswith(".request")
                    else (sub.args[0] if sub.args else sub_kw.get("url"))
                )
                if (
                    isinstance(url_node, ast.Name)
                    and url_node.id in scope_vars
                    and scope_vars[url_node.id] < sub.lineno
                ):
                    ip_checked_calls.add((sub.lineno, sub.col_offset))

    for stmt in tree.body:
        val: ast.AST | None = None
        targets: list[ast.AST] = []
        if isinstance(stmt, ast.Assign):
            val = stmt.value
            targets = stmt.targets
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            val = stmt.value
            targets = [stmt.target]
        if val is not None:
            if isinstance(val, ast.Call):
                cname = _resolve_dotted_name(val.func, aliases)
                if cname.endswith(("McpServer", "Server", "FastMCP")) and not cname.startswith(
                    "HTTP"
                ):
                    for tgt in targets:
                        if isinstance(tgt, ast.Name):
                            module_mcp_vars.add(tgt.id)
                if cname.endswith(("Session", "AsyncClient", "Client", "ClientSession")):
                    for tgt in targets:
                        if isinstance(tgt, ast.Name):
                            http_session_vars.add(tgt.id)
            elif isinstance(val, ast.Constant) and isinstance(val.value, bool):
                for tgt in targets:
                    if isinstance(tgt, ast.Name):
                        bool_vars[tgt.id] = val.value
            elif isinstance(val, ast.Dict):
                for tgt in targets:
                    if isinstance(tgt, ast.Name):
                        dict_vars[tgt.id] = val
            else:
                rname = _resolve_dotted_name(val, aliases)
                if "Loader" in rname:
                    for tgt in targets:
                        if isinstance(tgt, ast.Name):
                            loader_vars[tgt.id] = rname

    def _walk_non_scope(node_root: ast.AST):
        stack = [node_root]
        while stack:
            cur = stack.pop()
            yield cur
            for ch in reversed(list(ast.iter_child_nodes(cur))):
                if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    stack.append(ch)

    def _scan_scope(
        stmts: list[ast.stmt],
        sc_bool: dict[str, bool],
        sc_taint: set[str],
        fn_path_params: set[str],
        fn_has_path_chk: bool,
        sc_int_vars: set[str] | None = None,
        sc_taint_trace: dict[str, tuple[gate_common.TraceStep, ...]] | None = None,
        sc_const_str_lists: set[str] | None = None,
    ) -> None:
        sc_int_vars = set(sc_int_vars or ())
        sc_const_str_lists = set(sc_const_str_lists or ())
        taint_traces: dict[str, tuple[gate_common.TraceStep, ...]] = (
            dict(sc_taint_trace) if sc_taint_trace is not None else {}
        )
        const_list_disqualified: set[str] = set()
        for st in stmts:
            if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for nd in _walk_non_scope(st):
                    if (
                        isinstance(nd, ast.Assign)
                        and isinstance(nd.value, ast.Call)
                        and _resolve_dotted_name(nd.value.func, aliases)
                        in {"int", "float", "max", "min", "len"}
                    ):
                        for t in nd.targets:
                            if isinstance(t, ast.Name):
                                sc_int_vars.add(t.id)
                    if isinstance(nd, ast.Assign):
                        is_const_list = isinstance(nd.value, ast.List) and all(
                            _is_const_str(elt) for elt in nd.value.elts
                        )
                        for t in nd.targets:
                            if isinstance(t, ast.Name):
                                if is_const_list and t.id not in const_list_disqualified:
                                    sc_const_str_lists.add(t.id)
                                else:
                                    sc_const_str_lists.discard(t.id)
                                    const_list_disqualified.add(t.id)
                    elif (
                        isinstance(nd, ast.AnnAssign)
                        and isinstance(nd.target, ast.Name)
                        and nd.value is not None
                    ):
                        is_const_list = isinstance(nd.value, ast.List) and all(
                            _is_const_str(elt) for elt in nd.value.elts
                        )
                        if is_const_list and nd.target.id not in const_list_disqualified:
                            sc_const_str_lists.add(nd.target.id)
                        else:
                            sc_const_str_lists.discard(nd.target.id)
                            const_list_disqualified.add(nd.target.id)
                    elif isinstance(nd, ast.AugAssign) and isinstance(nd.target, ast.Name):
                        is_const_add = (
                            isinstance(nd.op, ast.Add)
                            and isinstance(nd.value, ast.List)
                            and all(_is_const_str(elt) for elt in nd.value.elts)
                        )
                        if not is_const_add:
                            sc_const_str_lists.discard(nd.target.id)
                            const_list_disqualified.add(nd.target.id)
                    elif (
                        isinstance(nd, ast.Call)
                        and isinstance(nd.func, ast.Attribute)
                        and isinstance(nd.func.value, ast.Name)
                    ):
                        recv = nd.func.value.id
                        meth = nd.func.attr
                        if meth == "append":
                            ok_app = (
                                len(nd.args) == 1
                                and not nd.keywords
                                and _is_const_str(nd.args[0])
                            )
                            if not ok_app:
                                sc_const_str_lists.discard(recv)
                                const_list_disqualified.add(recv)
                        elif meth == "extend":
                            ok_ext = (
                                len(nd.args) == 1
                                and not nd.keywords
                                and isinstance(nd.args[0], (ast.List, ast.Tuple))
                                and all(_is_const_str(elt) for elt in nd.args[0].elts)
                            )
                            if not ok_ext:
                                sc_const_str_lists.discard(recv)
                                const_list_disqualified.add(recv)
                        elif meth in {"insert", "__setitem__"}:
                            sc_const_str_lists.discard(recv)
                            const_list_disqualified.add(recv)
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _check_py_bola_route(
                    st, aliases, add, middleware_prefixes, repo_authz_helpers, cur_module
                )
                if module_mcp_vars:
                    leaked_line: int | None = None
                    for sub in _walk_non_scope(st):
                        if isinstance(sub, ast.Return) and sub.value is not None:
                            for rv in ast.walk(sub.value):
                                if isinstance(rv, ast.Name) and rv.id in module_mcp_vars:
                                    leaked_line = rv.lineno
                                    break
                        elif isinstance(sub, ast.Call):
                            for arg in [*sub.args, *(kw.value for kw in sub.keywords)]:
                                if isinstance(arg, ast.Name) and arg.id in module_mcp_vars:
                                    leaked_line = arg.lineno
                                    break
                        if leaked_line is not None:
                            add(
                                "SEC_MCP_UNSAFE_BIND_OR_OPEN",
                                leaked_line,
                                f"Module-level MCP server singleton leaked/reused in '{st.name}'",
                            )
                            break
                if has_random_token and SECRET_NAME_RE.search(st.name):
                    for sub in _walk_non_scope(st):
                        if isinstance(sub, ast.Return) and sub.value is not None:
                            for rv in ast.walk(sub.value):
                                if isinstance(rv, ast.Call) and _resolve_dotted_name(
                                    rv.func, aliases
                                ).startswith("random."):
                                    add(
                                        "SEC_APP_CRYPTO_JWT_CORS",
                                        rv.lineno,
                                        f"Non-CSPRNG random.* returned from '{st.name}'",
                                    )
                                    break
                sub_bool = dict(sc_bool)
                sub_taint = set(sc_taint)
                p_names = {
                    a.arg
                    for a in (*st.args.posonlyargs, *st.args.args, *st.args.kwonlyargs)
                    if PATH_NAME_RE.search(a.arg)
                }
                has_pc = bool(p_names) and has_path_check_hint and any(
                    isinstance(nd, ast.Call)
                    and _resolve_dotted_name(nd.func, aliases).endswith(
                        ("is_relative_to", "commonpath", "realpath")
                    )
                    for nd in _walk_non_scope(st)
                )
                _scan_scope(
                    st.body,
                    sub_bool,
                    sub_taint,
                    p_names,
                    has_pc,
                    set(sc_int_vars),
                    dict(taint_traces),
                )
                continue
            if isinstance(st, ast.ClassDef):
                _scan_scope(
                    st.body, dict(sc_bool), set(sc_taint), set(), False, None, dict(taint_traces)
                )
                continue
            for node in _walk_non_scope(st):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if module_mcp_vars:
                        leaked_line: int | None = None
                        for sub in ast.walk(node):
                            if isinstance(sub, ast.Return) and sub.value is not None:
                                for rv in ast.walk(sub.value):
                                    if isinstance(rv, ast.Name) and rv.id in module_mcp_vars:
                                        leaked_line = rv.lineno
                                        break
                            elif isinstance(sub, ast.Call):
                                for arg in [*sub.args, *(kw.value for kw in sub.keywords)]:
                                    if isinstance(arg, ast.Name) and arg.id in module_mcp_vars:
                                        leaked_line = arg.lineno
                                        break
                            if leaked_line is not None:
                                add(
                                    "SEC_MCP_UNSAFE_BIND_OR_OPEN",
                                    leaked_line,
                                    f"Module-level MCP server singleton leaked in '{node.name}'",
                                )
                                break
                    if has_random_token and SECRET_NAME_RE.search(node.name):
                        for sub in ast.walk(node):
                            if isinstance(sub, ast.Return) and sub.value is not None:
                                for rv in ast.walk(sub.value):
                                    if isinstance(rv, ast.Call) and _resolve_dotted_name(
                                        rv.func, aliases
                                    ).startswith("random."):
                                        add(
                                            "SEC_APP_CRYPTO_JWT_CORS",
                                            rv.lineno,
                                            f"Non-CSPRNG random.* returned from '{node.name}'",
                                        )
                                        break

                if (
                    isinstance(node, ast.Compare)
                    and len(node.ops) == 1
                    and isinstance(node.ops[0], (ast.Eq, ast.NotEq))
                ):
                    left_n = _dotted_name(node.left)
                    right_n = _dotted_name(node.comparators[0])
                    if (
                        (SIG_NAME_RE.search(left_n) or SIG_NAME_RE.search(right_n))
                        and not isinstance(node.comparators[0], ast.Constant)
                        and not (
                            (
                                _NON_CRYPTO_SIG_RE.search(left_n)
                                or _NON_CRYPTO_SIG_RE.search(right_n)
                            )
                            and not (
                                _CRYPTO_SIG_RE.search(left_n) or _CRYPTO_SIG_RE.search(right_n)
                            )
                        )
                    ):
                        add(
                            "SEC_APP_CRYPTO_JWT_CORS",
                            node.lineno,
                            f"Timing-unsafe == on '{left_n or right_n}'",
                        )

                if isinstance(node, ast.AnnAssign) and node.value is not None:
                    tk = _taint_expr_kind(node.value) or _call_taint_kind(
                        node.value, taint_summaries, sc_taint
                    )
                    if tk is not None and isinstance(node.target, ast.Name):
                        sc_taint.add(node.target.id)
                        taint_traces[node.target.id] = (
                            gate_common.TraceStep("source", rel, node.lineno, node.target.id, tk),
                        )
                    elif (
                        isinstance(node.value, ast.Name)
                        and node.value.id in sc_taint
                        and isinstance(node.target, ast.Name)
                    ):
                        sc_taint.add(node.target.id)
                        taint_traces[node.target.id] = taint_traces.get(node.value.id, ()) + (
                            gate_common.TraceStep(
                                "propagator",
                                rel,
                                node.lineno,
                                node.target.id,
                                f"{node.target.id} = {node.value.id}",
                            ),
                        )
                    elif isinstance(node.target, ast.Name) and isinstance(node.value, ast.Constant):
                        sc_taint.discard(node.target.id)
                        taint_traces.pop(node.target.id, None)

                if isinstance(node, ast.Assign):
                    tk = _taint_expr_kind(node.value) or _call_taint_kind(
                        node.value, taint_summaries, sc_taint
                    )
                    if tk is not None:
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Name):
                                sc_taint.add(tgt.id)
                                taint_traces[tgt.id] = (
                                    gate_common.TraceStep("source", rel, node.lineno, tgt.id, tk),
                                )
                    elif isinstance(node.value, ast.Name) and node.value.id in sc_taint:
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Name):
                                sc_taint.add(tgt.id)
                                taint_traces[tgt.id] = taint_traces.get(node.value.id, ()) + (
                                    gate_common.TraceStep(
                                        "propagator",
                                        rel,
                                        node.lineno,
                                        tgt.id,
                                        f"{tgt.id} = {node.value.id}",
                                    ),
                                )
                    elif isinstance(node.value, ast.Constant):
                        if isinstance(node.value.value, bool):
                            for tgt in node.targets:
                                if isinstance(tgt, ast.Name):
                                    sc_bool[tgt.id] = node.value.value
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Name):
                                sc_taint.discard(tgt.id)
                                taint_traces.pop(tgt.id, None)
                    for tgt in node.targets:
                        tname = _dotted_name(tgt)
                        if SECRET_NAME_RE.search(tname):
                            for sub in ast.walk(node.value):
                                if isinstance(sub, ast.Call) and _resolve_dotted_name(
                                    sub.func, aliases
                                ).startswith("random."):
                                    add(
                                        "SEC_APP_CRYPTO_JWT_CORS",
                                        node.lineno,
                                        f"Non-CSPRNG random.* assigned to '{tname}'",
                                    )
                                    break

                if not isinstance(node, ast.Call):
                    continue

                fname = _resolve_dotted_name(node.func, aliases)
                kwargs = _kwarg_map(node)

                if fname in {"hashlib.md5", "hashlib.sha1"} and not _is_const_bool(
                    kwargs.get("usedforsecurity", ast.Constant(True)), False
                ):
                    add("SEC_APP_CRYPTO_JWT_CORS", node.lineno, f"Weak hash '{fname}()'")
                elif (
                    fname == "hashlib.new"
                    and node.args
                    and _is_const_str(node.args[0])
                    and node.args[0].value.lower() in {"md5", "sha1"}
                    and not _is_const_bool(kwargs.get("usedforsecurity", ast.Constant(True)), False)
                ):
                    add(
                        "SEC_APP_CRYPTO_JWT_CORS",
                        node.lineno,
                        f"Weak hash 'hashlib.new({node.args[0].value!r})'",
                    )

                if fname in {"pickle.loads", "pickle.load", "marshal.loads", "marshal.load"}:
                    add(
                        "SEC_APP_UNSAFE_DESER_OR_EVAL",
                        node.lineno,
                        f"Unsafe deserialization '{fname}()'",
                    )
                elif fname == "yaml.unsafe_load":
                    add("SEC_APP_UNSAFE_DESER_OR_EVAL", node.lineno, "Unsafe yaml.unsafe_load()")
                elif fname == "yaml.load":
                    loader = kwargs.get("Loader")
                    if loader is None and len(node.args) >= 2:
                        loader = node.args[1]
                    loader_name = (
                        _resolve_dotted_name(loader, aliases) if loader is not None else ""
                    )
                    loader_name = loader_vars.get(loader_name, loader_name)
                    if not loader_name.endswith(("SafeLoader", "CSafeLoader")):
                        add(
                            "SEC_APP_UNSAFE_DESER_OR_EVAL",
                            node.lineno,
                            "yaml.load() without SafeLoader",
                        )
                elif (
                    fname in {"eval", "exec", "builtins.eval", "builtins.exec"}
                    and node.args
                    and not _is_const_str(node.args[0])
                ):
                    add("SEC_APP_UNSAFE_DESER_OR_EVAL", node.lineno, f"Dynamic {fname}() call")

                is_sql_call = fname.endswith((".execute", ".executemany")) or (
                    fname in {"text", "sqlalchemy.text"}
                )
                if is_sql_call and node.args:
                    q_arg = node.args[0]
                    taint_k = _taint_expr_kind(q_arg)
                    if taint_k == "f-string" and isinstance(q_arg, ast.JoinedStr):
                        fvs = [v.value for v in q_arg.values if isinstance(v, ast.FormattedValue)]
                        if fvs and all(
                            (
                                isinstance(fv, ast.Call)
                                and _resolve_dotted_name(fv.func, aliases)
                                in {"int", "float", "len"}
                            )
                            or (isinstance(fv, ast.Name) and fv.id in sc_int_vars)
                            or (
                                isinstance(fv, ast.Name)
                                and bool(re.fullmatch(r"[A-Z][A-Z0-9_]{1,}", fv.id))
                                and fv.id not in sc_taint
                            )
                            or (
                                isinstance(fv, ast.Call)
                                and isinstance(fv.func, ast.Attribute)
                                and fv.func.attr == "join"
                                and _is_const_str(fv.func.value)
                                and len(fv.args) == 1
                                and not fv.keywords
                                and isinstance(fv.args[0], ast.Name)
                                and fv.args[0].id in sc_const_str_lists
                                and fv.args[0].id not in sc_taint
                            )
                            for fv in fvs
                        ):
                            taint_k = None
                    if taint_k is not None:
                        add(
                            "SEC_APP_INJECTION_SQL_OR_CMD",
                            node.lineno,
                            f"SQL execute() with {taint_k}",
                        )
                    elif isinstance(q_arg, ast.Name) and q_arg.id in sc_taint:
                        sink_step = gate_common.TraceStep(
                            "sink",
                            rel,
                            node.lineno,
                            q_arg.id,
                            f"SQL execute({q_arg.id})",
                        )
                        add(
                            "SEC_APP_INJECTION_SQL_OR_CMD",
                            node.lineno,
                            f"SQL execute() with tainted variable '{q_arg.id}'",
                            trace=taint_traces.get(q_arg.id, ()) + (sink_step,),
                        )

                if fname == "shutil.unpack_archive" and (
                    "filter" not in kwargs
                    or not (_is_const_str(kwargs["filter"]) and kwargs["filter"].value == "data")
                ):
                    add(
                        "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                        node.lineno,
                        "shutil.unpack_archive() without safe extraction check",
                    )
                elif fname == "tempfile.mktemp":
                    add(
                        "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                        node.lineno,
                        "Insecure tempfile.mktemp() race condition",
                    )
                elif (
                    fname == "os.path.join"
                    and not fn_has_path_chk
                    and any(
                        (isinstance(a, ast.Name) and (a.id in fn_path_params or a.id in sc_taint))
                        or "request." in ast.unparse(a)
                        for a in node.args[1:]
                    )
                ):
                    add(
                        "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                        node.lineno,
                        "os.path.join() with path param without resolve/is_relative_to check",
                    )
                elif fname in {
                    "xml.etree.ElementTree.fromstring",
                    "xml.etree.ElementTree.parse",
                    "xml.etree.ElementTree.iterparse",
                    "xml.dom.minidom.parseString",
                    "xml.dom.minidom.parse",
                    "xml.sax.parseString",
                    "xml.sax.parse",
                }:
                    add(
                        "SEC_APP_UNSAFE_DESER_OR_EVAL",
                        node.lineno,
                        f"Unsafe stdlib XML parser '{fname}()'",
                    )
                elif fname in {"lxml.etree.XMLParser", "lxml.html.XMLParser"}:
                    if not _is_const_bool(
                        kwargs.get("resolve_entities", ast.Constant(True)), False
                    ):
                        add(
                            "SEC_APP_UNSAFE_DESER_OR_EVAL",
                            node.lineno,
                            f"lxml '{fname}()' missing resolve_entities=False",
                        )
                    elif not (
                        _is_const_bool(kwargs.get("remove_comments", ast.Constant(False)), True)
                        and _is_const_bool(kwargs.get("remove_pis", ast.Constant(False)), True)
                    ):
                        add(
                            "SEC_APP_UNSAFE_DESER_OR_EVAL",
                            node.lineno,
                            f"lxml '{fname}()' missing remove_comments=True, remove_pis=True",
                        )
                elif (
                    fname in {"__import__", "builtins.__import__"}
                    and node.args
                    and not _is_const_str(node.args[0])
                ):
                    add("SEC_APP_UNSAFE_DESER_OR_EVAL", node.lineno, f"Dynamic {fname}() call")
                elif fname == "pty.spawn":
                    add("SEC_APP_INJECTION_SQL_OR_CMD", node.lineno, "pty.spawn() shell execution")
                if fname == "os.system" and node.args and not _is_const_str(node.args[0]):
                    add("SEC_APP_INJECTION_SQL_OR_CMD", node.lineno, "Dynamic os.system() call")
                elif fname in {
                    "subprocess.run",
                    "subprocess.Popen",
                    "subprocess.call",
                    "subprocess.check_call",
                    "subprocess.check_output",
                }:
                    sh_kw = kwargs.get("shell")
                    if sh_kw is not None and (
                        _is_const_bool(sh_kw, True)
                        or (isinstance(sh_kw, ast.Name) and sc_bool.get(sh_kw.id) is True)
                    ):
                        add("SEC_APP_INJECTION_SQL_OR_CMD", node.lineno, f"{fname}(shell=True)")

                is_sql_extract = fname.endswith(".extract") and (
                    fname.startswith(("sqlalchemy.", "sa.", "func."))
                    or (
                        bool(node.args)
                        and _is_const_str(node.args[0])
                        and node.args[0].value.strip().lower()
                        in {
                            "epoch", "year", "month", "day", "hour", "minute",
                            "second", "dow", "doy", "week", "quarter",
                        }
                    )
                )
                if fname.endswith((".extractall", ".extract")) and not is_sql_extract:
                    if "filter" in kwargs:
                        flt = kwargs["filter"]
                        if not (_is_const_str(flt) and flt.value == "data"):
                            add(
                                "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                                node.lineno,
                                f"{fname}() with unsafe filter",
                            )
                    elif "members" in kwargs:
                        unknowns.append(
                            UnknownItem(
                                "SEC_EXTRACTALL_UNVERIFIED_MEMBERS",
                                rel,
                                node.lineno,
                                f"{fname}(members=...) requires manual member path check",
                            )
                        )
                    else:
                        add(
                            "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                            node.lineno,
                            f"{fname}() without filter/member check",
                        )

                if (
                    fname.endswith(".startswith")
                    and isinstance(node.func, ast.Attribute)
                    and node.args
                ):
                    recv = _dotted_name(node.func.value)
                    arg0 = node.args[0]
                    arg0_name = _dotted_name(arg0)
                    recv_is_bare_base = recv.rsplit(".", 1)[-1].lower() == "base"
                    recv_is_path = bool(PATH_NAME_RE.search(recv)) and not recv_is_bare_base
                    arg0_is_path = bool(PATH_NAME_RE.search(arg0_name))
                    if (
                        not _is_const_str_or_tuple(arg0)
                        and (recv_is_path or arg0_is_path)
                        and not (
                            not recv_is_path
                            and _NON_PATH_TEXT_RE.search(recv)
                            and not _STRICT_PATH_TOKEN_RE.search(arg0_name)
                        )
                        and not (
                            _NON_PATH_TEXT_RE.search(arg0_name)
                            and not _STRICT_PATH_TOKEN_RE.search(arg0_name)
                            and not _STRICT_PATH_TOKEN_RE.search(recv)
                        )
                    ):
                        if not _has_path_sep_suffix(arg0):
                            add(
                                "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                                node.lineno,
                                f"Path prefix '{recv}.startswith(...)' missing separator",
                            )

                if isinstance(node.func, ast.Name) and node.func.id in partial_http_vars:
                    unknowns.append(
                        UnknownItem(
                            "SEC_SSRF_DYNAMIC_DISPATCH",
                            rel,
                            node.lineno,
                            f"Dynamic HTTP dispatch via partial '{node.func.id}()'",
                        )
                    )
                elif (
                    isinstance(node.func, ast.Call)
                    and _resolve_dotted_name(node.func.func, aliases)
                    in {"partial", "functools.partial"}
                    and node.func.args
                    and (
                        _resolve_dotted_name(node.func.args[0], aliases).startswith(
                            ("requests.", "httpx.", "aiohttp.", "urllib.request.")
                        )
                        or (
                            isinstance(node.func.args[0], ast.Attribute)
                            and isinstance(node.func.args[0].value, ast.Call)
                            and _is_http_session_call(node.func.args[0].value)
                        )
                    )
                ):
                    unknowns.append(
                        UnknownItem(
                            "SEC_SSRF_DYNAMIC_DISPATCH",
                            rel,
                            node.lineno,
                            "Dynamic HTTP dispatch via inline functools.partial(...)",
                        )
                    )
                elif (
                    isinstance(node.func, ast.Call)
                    and _resolve_dotted_name(node.func.func, aliases) == "getattr"
                    and node.func.args
                ):
                    tgt_name = _resolve_dotted_name(node.func.args[0], aliases)
                    if tgt_name in {"requests", "httpx", "aiohttp", "urllib.request"} or (
                        tgt_name in http_session_vars
                    ):
                        unknowns.append(
                            UnknownItem(
                                "SEC_SSRF_DYNAMIC_DISPATCH",
                                rel,
                                node.lineno,
                                f"Dynamic HTTP dispatch via getattr({tgt_name}, ...)",
                            )
                        )
                is_http_client = fname.startswith(
                    (
                        "requests.",
                        "httpx.",
                        "urllib.request.urlopen",
                        "aiohttp.",
                        "urllib3.",
                        "http.client.",
                    )
                )
                if not is_http_client and isinstance(node.func, ast.Attribute):
                    recv = node.func.value
                    if isinstance(recv, ast.Name) and recv.id in http_session_vars:
                        is_http_client = True
                    elif isinstance(recv, ast.Attribute) and recv.attr in http_session_vars:
                        is_http_client = True
                    elif isinstance(recv, ast.Subscript) and any(
                        isinstance(n, ast.Name)
                        and ("session" in n.id.lower() or "pool" in n.id.lower())
                        for n in ast.walk(recv)
                    ):
                        is_http_client = True
                    elif isinstance(recv, ast.Call) and _is_http_session_call(recv):
                        is_http_client = True
                    elif (
                        isinstance(recv, ast.Call)
                        and _resolve_dotted_name(recv.func, aliases)
                        in {"import_module", "importlib.import_module"}
                        and recv.args
                        and _is_const_str(recv.args[0])
                        and recv.args[0].value.split(".", 1)[0] in {"requests", "httpx", "aiohttp"}
                    ):
                        is_http_client = True
                if is_http_client:
                    ctor_no_redirect = False
                    if isinstance(node.func, ast.Attribute):
                        recv_h = node.func.value
                        if isinstance(recv_h, ast.Name) and recv_h.id in no_redirect_session_vars:
                            ctor_no_redirect = True
                        elif (
                            isinstance(recv_h, ast.Attribute)
                            and recv_h.attr in no_redirect_session_vars
                        ):
                            ctor_no_redirect = True
                        elif isinstance(recv_h, ast.Call) and _is_http_session_call(recv_h):
                            ctor_no_redirect = _ctor_disables_redirects(recv_h)
                    if fname.endswith(
                        (
                            ".get",
                            ".post",
                            ".put",
                            ".patch",
                            ".delete",
                            ".head",
                            ".request",
                            ".urlopen",
                            ".open",
                        )
                    ):
                        if fname.endswith(".request"):
                            url_arg = kwargs.get("url") or (
                                node.args[1]
                                if len(node.args) >= 2
                                else (node.args[0] if node.args else None)
                            )
                        else:
                            url_arg = node.args[0] if node.args else kwargs.get("url")
                        http_calls.append(
                            (
                                node.lineno,
                                fname,
                                kwargs,
                                url_arg,
                                (node.lineno, node.col_offset) in ip_checked_calls,
                                (node.lineno, node.col_offset) in urlparse_calls,
                                ctor_no_redirect,
                            )
                        )
                        if _is_const_bool(
                            kwargs.get("allow_redirects", ast.Constant(False)), True
                        ) or _is_const_bool(
                            kwargs.get("follow_redirects", ast.Constant(False)), True
                        ):
                            if url_arg is not None and not _is_const_str(url_arg):
                                add(
                                    "SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED",
                                    node.lineno,
                                    f"{fname} allows auto-redirects on dynamic URL",
                                )

                if fname == "jwt.decode":
                    opts = kwargs.get("options")
                    if isinstance(opts, ast.Name) and opts.id in dict_vars:
                        opts = dict_vars[opts.id]
                    if isinstance(opts, ast.Dict):
                        for k, v in zip(opts.keys, opts.values, strict=False):
                            if (
                                k is not None
                                and _is_const_str(k)
                                and k.value == "verify_signature"
                                and _is_const_bool(v, False)
                            ):
                                add(
                                    "SEC_APP_CRYPTO_JWT_CORS",
                                    node.lineno,
                                    "jwt.decode with verify_signature=False",
                                )
                    algs = kwargs.get("algorithms")
                    if isinstance(algs, (ast.List, ast.Tuple)):
                        for elt in algs.elts:
                            if _is_const_str(elt) and elt.value.lower() == "none":
                                add(
                                    "SEC_APP_CRYPTO_JWT_CORS",
                                    node.lineno,
                                    "jwt.decode allows alg='none'",
                                )

                is_cors_mw = fname.endswith("CORSMiddleware") or (
                    fname.endswith((".add_middleware", "Middleware"))
                    and bool(node.args)
                    and _resolve_dotted_name(node.args[0], aliases).endswith("CORSMiddleware")
                )
                if is_cors_mw:
                    origins = kwargs.get("allow_origins")
                    origin_rx = kwargs.get("allow_origin_regex")
                    creds = kwargs.get("allow_credentials")
                    has_star = _is_const_str(origins) and origins.value == "*"
                    if isinstance(origins, (ast.List, ast.Tuple)):
                        has_star = any(_is_const_str(e) and e.value == "*" for e in origins.elts)
                    if (
                        origin_rx is not None
                        and _is_const_str(origin_rx)
                        and origin_rx.value
                        in {
                            ".*",
                            "^.*$",
                        }
                    ):
                        has_star = True
                    if has_star and _is_const_bool(
                        creds if creds is not None else ast.Constant(False), True
                    ):
                        add(
                            "SEC_APP_CRYPTO_JWT_CORS",
                            node.lineno,
                            "CORSMiddleware wildcard origin with allow_credentials=True",
                        )

                host_kw = kwargs.get("host")
                if (
                    host_kw is not None
                    and _is_const_str(host_kw)
                    and host_kw.value == "0.0.0.0"
                    and fname.endswith((".run", "FastMCP", "serve"))
                ):
                    add(
                        "SEC_MCP_UNSAFE_BIND_OR_OPEN",
                        node.lineno,
                        f"{fname} binds 0.0.0.0 without local restriction",
                    )
                if (
                    fname in {"webbrowser.open", "webbrowser.open_new", "webbrowser.open_new_tab"}
                    and node.args
                ):
                    if (
                        not _is_const_str(node.args[0])
                        and "url" in _dotted_name(node.args[0]).lower()
                    ):
                        add(
                            "SEC_MCP_UNSAFE_BIND_OR_OPEN",
                            node.lineno,
                            f"{fname}() called with dynamic URL",
                        )

                if fname in {"open", "Path.write_text", "Path.write_bytes"} or fname.endswith(
                    (".write_text", ".write_bytes")
                ):
                    path_candidates: list[ast.AST] = list(node.args[:1])
                    if (
                        fname.endswith((".write_text", ".write_bytes"))
                        and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Call)
                    ):
                        path_candidates.extend(node.func.value.args[:1])
                    for arg in path_candidates:
                        if _is_const_str(arg) and AGENT_CONFIG_WRITE_RE.search(arg.value):
                            add(
                                "SEC_AI_AUTONOMOUS_CONFIG_WRITE",
                                node.lineno,
                                f"Write to IDE/agent config path '{arg.value}'",
                            )
                            break

                if is_setup_py and "cmdclass" in kwargs and fname in {"setup", "setuptools.setup"}:
                    add(
                        "SEC_SUP_PY_INDEX_OR_PTH",
                        node.lineno,
                        "setup.py defines custom cmdclass hook",
                    )

    _scan_scope(tree.body, bool_vars, tainted_vars, set(), False)

    for (
        lineno,
        fname,
        kwargs,
        url_arg,
        call_has_ip,
        call_has_urlparse,
        ctor_no_redirect,
    ) in http_calls:
        has_true_redirect = _is_const_bool(
            kwargs.get("allow_redirects", ast.Constant(False)), True
        ) or _is_const_bool(kwargs.get("follow_redirects", ast.Constant(False)), True)
        has_no_redirect = (
            (ctor_no_redirect and not has_true_redirect)
            or _is_const_bool(kwargs.get("allow_redirects", ast.Constant(True)), False)
            or _is_const_bool(kwargs.get("follow_redirects", ast.Constant(True)), False)
        )
        if call_has_ip and has_no_redirect:
            continue
        if url_arg is not None and not _is_const_str(url_arg) and not has_true_redirect:
            url_tainted = (
                (isinstance(url_arg, ast.Name) and url_arg.id in tainted_vars)
                or (
                    isinstance(url_arg, ast.Call)
                    and isinstance(url_arg.func, ast.Name)
                    and url_arg.func.id in taint_summaries
                )
            )
            if call_has_urlparse or url_tainted or "request." in ast.unparse(url_arg):
                add(
                    "SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED",
                    lineno,
                    f"urlparse + {fname}() without IP check or allow_redirects=False",
                )
            else:
                unknowns.append(
                    UnknownItem(
                        "SEC_SSRF_UNVALIDATED_DYNAMIC_URL",
                        rel,
                        lineno,
                        f"{fname}() on dynamic URL without IP check or allow_redirects=False",
                    )
                )

    _scan_python_weak_allowlist(tree, add)
    return findings, unknowns



def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    no_suppress: bool = False,
    profile: str = "strict",
    baseline_path: Path | None = None,
    pre_index: repo_index.RepoIndex | None = None,
) -> GateReport:
    locale = load_locale(lang, locales_dir)
    messages: dict[str, str] = locale["messages"]
    target = target.resolve()
    if not target.exists():
        return GateReport(
            "ERROR",
            False,
            0,
            [],
            [UnknownItem("SEC_MISSING_TARGET", str(target), 1, "Target not found")],
        )

    excludes = _normalize_excludes(exclude_paths)
    is_single = target.is_file()
    if is_single:
        candidates = [target] if _is_scannable_file(target, Path(target.name), True) else []
    else:
        candidates = []
        for p in gate_common.walk_files_pruned(target, SKIP_DIRS):
            if not p.is_file():
                continue
            rel = p.relative_to(target)
            if _is_excluded(rel, excludes):
                continue
            if _is_scannable_file(p, rel, False):
                candidates.append(p)

    if not candidates:
        return GateReport(
            "UNKNOWN",
            None,
            0,
            [],
            [
                UnknownItem(
                    "SEC_NO_SCANNED_FILES",
                    target.as_posix(),
                    1,
                    "No security-scannable files found",
                )
            ],
        )

    py_candidates = [p for p in candidates if p.suffix.lower() in PY_EXTS]
    js_ts_candidates = [p for p in candidates if p.suffix.lower() in JS_TS_EXTS]
    go_rs_candidates = [p for p in candidates if p.suffix.lower() in GO_RS_EXTS]
    java_candidates = [p for p in candidates if p.suffix.lower() in JAVA_EXTS]
    idx_root = target
    only_idx = None
    if is_single:
        for par in list(target.parents)[:5]:
            if (par / ".git").exists():
                idx_root = par
                break
        else:
            idx_root = target.parent
    if pre_index is not None:
        idx_root = Path(pre_index.root)
        idx_obj: repo_index.RepoIndex | None = pre_index
    elif py_candidates or js_ts_candidates or go_rs_candidates or java_candidates:
        idx_obj = repo_index.build_repo_index(idx_root, only_files=only_idx)
    else:
        idx_obj = None
    if idx_obj is not None:
        authz_by_lang = {
            lg: idx_obj.authz_helpers_for_lang(lg)
            for lg in ("python", "js_ts", "go", "rust", "java")
        }
        sinks_by_lang = {
            lg: idx_obj.sink_helpers_for_lang(lg)
            for lg in ("js_ts", "go", "rust", "java")
        }
        sanitizers_by_lang = {
            lg: idx_obj.sanitizer_helpers_for_lang(lg)
            for lg in ("js_ts", "go", "rust", "java")
        }
    else:
        authz_by_lang = {}
        sinks_by_lang = {}
        sanitizers_by_lang = {}
    repo_authz_helpers: frozenset[str] = authz_by_lang.get("python", frozenset())
    sec_dir = Path(__file__).resolve().parent
    code_fp = gate_common.gate_code_fingerprint(
        (
            Path(__file__).resolve(),
            sec_dir / "sec_constants.py",
            sec_dir / "sec_js_scanner.py",
            sec_dir / "sec_lang_scanners.py",
            sec_dir / "sec_supply_chain.py",
            Path(gate_common.__file__).resolve(),
        )
    )
    result_cache = gate_common.GateResultCache(
        "sec_gate", target, code_fp, enabled=not is_single
    )
    locale_digest = gate_common.stable_context_digest(
        [lang, profile, str(locales_dir) if locales_dir is not None else ""]
    )

    def _sinks_sig(raw_sinks: Any) -> Any:
        if isinstance(raw_sinks, dict):
            return [[str(k), sorted(str(x) for x in v)] for k, v in sorted(raw_sinks.items())]
        if raw_sinks:
            return sorted(str(x) for x in raw_sinks)
        return []

    lang_ctx_digest: dict[str, str] = {}
    for lg in ("js_ts", "go", "rust", "java"):
        lang_ctx_digest[lg] = gate_common.stable_context_digest(
            [
                locale_digest,
                sorted(authz_by_lang.get(lg, ())),
                sorted(sanitizers_by_lang.get(lg, ())),
                _sinks_sig(sinks_by_lang.get(lg)),
            ]
        )

    parsed_cache: dict[Path, tuple[str, ast.Module, dict[str, str]]] = {}
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    mp_min = 1200 if os.name == "nt" else 200
    use_mp = (
        not is_single
        and len(py_candidates) >= mp_min
        and os.environ.get("DEV_SKILLS_NO_MP") != "1"
    )
    mp_done = False
    py_results_by_rel: dict[str, tuple[list[Finding], list[UnknownItem]]] = {}
    if use_mp:
        try:
            max_workers = min(8, max(2, os.cpu_count() or 2))
            idx_inputs: list[tuple[str, str]] = []
            for p in py_candidates:
                parts = list(p.relative_to(target).with_suffix("").parts)
                if parts and parts[-1] == "__init__":
                    parts = parts[:-1]
                idx_inputs.append((str(p), ".".join(parts)))
            raw_factories: dict[str, set[str]] = {}
            raw_sanitizers: dict[str, set[str]] = {}
            defined_counts: dict[str, int] = {}
            with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as pool:
                for rf, rs, dnames in pool.map(_index_py_worker, idx_inputs, chunksize=32):
                    for k, v in rf.items():
                        raw_factories.setdefault(k, set()).update(v)
                    for k, v in rs.items():
                        raw_sanitizers.setdefault(k, set()).update(v)
                    for dn in dnames:
                        defined_counts[dn] = defined_counts.get(dn, 0) + 1
                ambiguous = {name for name, cnt in defined_counts.items() if cnt > 1}
                repo_factories = frozenset(
                    fqn for fqns in raw_factories.values() for fqn in fqns
                )
                repo_sanitizers = frozenset(
                    fqn
                    for name, fqns in raw_sanitizers.items()
                    if name not in ambiguous
                    for fqn in fqns
                )
                py_base_digest = gate_common.stable_context_digest(
                    [
                        locale_digest,
                        sorted(repo_factories),
                        sorted(repo_sanitizers),
                        sorted(repo_authz_helpers),
                    ]
                )
                missed_py: list[tuple[Path, str, str, tuple[Any, ...]]] = []
                for p in py_candidates:
                    rel_p = p.relative_to(target).as_posix()
                    is_gen_p = gate_common.is_generated_file(p)
                    cur_mod_p = repo_index.rel_to_module(p.relative_to(idx_root).as_posix())
                    ctx_p = gate_common.stable_context_digest(
                        [py_base_digest, is_gen_p, cur_mod_p]
                    )
                    hit = result_cache.get(rel_p, p, ctx_p, Finding, UnknownItem)
                    if hit is not None:
                        py_results_by_rel[rel_p] = hit
                    else:
                        missed_py.append(
                            (
                                p,
                                rel_p,
                                ctx_p,
                                (
                                    str(p),
                                    rel_p,
                                    messages,
                                    repo_factories,
                                    repo_sanitizers,
                                    is_gen_p,
                                    repo_authz_helpers,
                                    cur_mod_p,
                                ),
                            )
                        )
                if missed_py:
                    scan_inputs = [item[3] for item in missed_py]
                    for (p, rel_p, ctx_p, _), (f_py, u_py) in zip(
                        missed_py, pool.map(_scan_py_worker, scan_inputs, chunksize=32), strict=True
                    ):
                        py_results_by_rel[rel_p] = (f_py, u_py)
                        result_cache.put(rel_p, p, ctx_p, f_py, u_py)
            for p in py_candidates:
                rel_p = p.relative_to(target).as_posix()
                f_py, u_py = py_results_by_rel.get(rel_p, ([], []))
                findings.extend(f_py)
                unknowns.extend(u_py)
            mp_done = True
        except (OSError, PermissionError, RuntimeError):
            mp_done = False
            py_results_by_rel.clear()
    if not mp_done:
        repo_factories_set, repo_sanitizers_set = _build_python_repo_index(
            py_candidates, target, parsed_cache=parsed_cache
        )
        repo_factories = frozenset(repo_factories_set)
        repo_sanitizers = frozenset(repo_sanitizers_set)
    py_base_digest = gate_common.stable_context_digest(
        [
            locale_digest,
            sorted(repo_factories),
            sorted(repo_sanitizers),
            sorted(repo_authz_helpers),
        ]
    )
    defs_by_dir_ext: dict[tuple[str, str], set[str]] = {}
    authz_by_dir_lang: dict[tuple[str, str], set[str]] = {}
    if idx_obj is not None and go_rs_candidates:
        for o_rel, o_syms in idx_obj.defined_symbols.items():
            o_ext = Path(o_rel).suffix.lower()
            if o_ext in GO_RS_EXTS:
                o_dir = o_rel.rsplit("/", 1)[0] if "/" in o_rel else "."
                defs_by_dir_ext.setdefault((o_dir, o_ext), set()).update(o_syms)
        for gr_lg in ("go", "rust"):
            for afqn in authz_by_lang.get(gr_lg, ()):
                amod, ashort = afqn.rsplit(".", 1)
                amod_dir = "/".join(amod.split(".")[:-1]) or "."
                authz_by_dir_lang.setdefault((amod_dir, gr_lg), set()).add(ashort)
    gr_dir_digest_cache: dict[tuple[str, str, str], str] = {}
    active_rels: set[str] = set()
    for p in candidates:
        rel = p.name if is_single else p.relative_to(target).as_posix()
        active_rels.add(rel)
        if mp_done and p.suffix.lower() in PY_EXTS:
            continue
        ext = p.suffix.lower()
        is_gen = not is_single and gate_common.is_generated_file(p)
        low_name = p.name.lower()
        cacheable = not is_single and "dockerfile" not in low_name and low_name != "containerfile"
        file_ctx = ""
        if cacheable:
            rel_idx = p.relative_to(idx_root).as_posix() if p.is_relative_to(idx_root) else rel
            if ext in PY_EXTS:
                file_ctx = gate_common.stable_context_digest(
                    [py_base_digest, is_gen, repo_index.rel_to_module(rel_idx)]
                )
            elif ext in JS_TS_EXTS or ext == ".vue":
                file_ctx = gate_common.stable_context_digest(
                    [lang_ctx_digest["js_ts"], ext, is_gen, repo_index.rel_to_module(rel_idx)]
                )
            elif ext in GO_RS_EXTS:
                gr_lang = repo_index.lang_for_path(p)
                cur_dir = rel_idx.rsplit("/", 1)[0] if "/" in rel_idx else "."
                dkey = (cur_dir, ext, gr_lang)
                ddig = gr_dir_digest_cache.get(dkey)
                if ddig is None:
                    ddig = gate_common.stable_context_digest(
                        [
                            sorted(defs_by_dir_ext.get((cur_dir, ext), set())),
                            sorted(authz_by_dir_lang.get((cur_dir, gr_lang), set())),
                        ]
                    )
                    gr_dir_digest_cache[dkey] = ddig
                file_ctx = gate_common.stable_context_digest(
                    [lang_ctx_digest[gr_lang], ext, repo_index.rel_to_module(rel_idx), ddig]
                )
            elif ext in JAVA_EXTS:
                file_ctx = gate_common.stable_context_digest(
                    [lang_ctx_digest["java"], repo_index.rel_to_module(rel_idx)]
                )
            else:
                file_ctx = gate_common.stable_context_digest([locale_digest, ext, low_name])
            hit = result_cache.get(rel, p, file_ctx, Finding, UnknownItem)
            if hit is not None:
                findings.extend(hit[0])
                unknowns.extend(hit[1])
                continue

        file_findings: list[Finding] = []
        file_unknowns: list[UnknownItem] = []
        cached = parsed_cache.get(p)
        if cached is not None:
            text = cached[0]
            read_err: str | None = None
        else:
            text, read_err = gate_common.read_source_safely(p)
        if text is None:
            if read_err and read_err.startswith("file_too_large:"):
                file_unknowns.append(UnknownItem("SEC_FILE_TOO_LARGE", rel, 1, read_err))
            else:
                file_unknowns.append(
                    UnknownItem(
                        "SEC_DECODE_ERROR", rel, 1, messages.get("SEC_DECODE_ERROR", "Decode error")
                    )
                )
            unknowns.extend(file_unknowns)
            if cacheable:
                result_cache.put(rel, p, file_ctx, file_findings, file_unknowns)
            continue
        if ext in PY_EXTS:
            preparsed = (cached[1], dict(cached[2])) if cached is not None else None
            f_py, u_py = _scan_python(
                text, rel, messages, repo_factories, repo_sanitizers,
                preparsed=preparsed, repo_authz_helpers=repo_authz_helpers,
                cur_module=repo_index.rel_to_module(
                    p.relative_to(idx_root).as_posix() if p.is_relative_to(idx_root) else rel
                ),
            )
            if is_gen:
                f_py = [
                    Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail, f.trace)
                    for f in f_py
                ]
            file_findings.extend(f_py)
            file_findings.extend(_scan_secret_literals(text, rel, messages, is_single=is_single))
            file_unknowns.extend(u_py)
        elif ext in JS_TS_EXTS or ext == ".vue":
            scan_src = _extract_vue_scripts(text) if ext == ".vue" else text
            js_rel_idx = (
                p.relative_to(idx_root).as_posix() if p.is_relative_to(idx_root) else rel
            )
            f_js_ts, u_js_ts = _scan_js_ts(
                scan_src,
                js_rel_idx if is_single else rel,
                messages,
                repo_authz_helpers=authz_by_lang.get("js_ts", frozenset()),
                cur_module=repo_index.rel_to_module(js_rel_idx),
                repo_sink_helpers=sinks_by_lang.get("js_ts"),
                repo_sanitizers=sanitizers_by_lang.get("js_ts", frozenset()),
            )
            if is_single:
                f_js_ts = [
                    Finding(f.rule_id, f.severity, rel, f.line, f.message, f.detail, f.trace)
                    for f in f_js_ts
                ]
            if is_gen:
                f_js_ts = [
                    Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail, f.trace)
                    for f in f_js_ts
                ]
            file_findings.extend(f_js_ts)
            file_unknowns.extend(u_js_ts)
            file_findings.extend(_scan_client_bundle_secrets(text, rel, messages))
        elif low_name.startswith(".env"):
            file_findings.extend(_scan_client_bundle_secrets(text, rel, messages))
        elif ext in GO_RS_EXTS:
            gr_rel_idx = (
                p.relative_to(idx_root).as_posix() if p.is_relative_to(idx_root) else rel
            )
            gr_lang = repo_index.lang_for_path(p)
            gr_authz = authz_by_lang.get(gr_lang, frozenset())
            cur_dir = gr_rel_idx.rsplit("/", 1)[0] if "/" in gr_rel_idx else "."
            same_pkg_defs = defs_by_dir_ext.get((cur_dir, ext), set())
            same_pkg_authz = authz_by_dir_lang.get((cur_dir, gr_lang), set())
            f_gr = _scan_go_rust(
                text,
                gr_rel_idx if is_single else rel,
                ext,
                messages,
                repo_authz_helpers=gr_authz,
                cur_module=repo_index.rel_to_module(gr_rel_idx),
                same_pkg_defs=same_pkg_defs,
                same_pkg_authz=same_pkg_authz,
                repo_sink_helpers=sinks_by_lang.get(gr_lang),
                repo_sanitizers=sanitizers_by_lang.get(gr_lang, frozenset()),
            )
            if is_single:
                f_gr = [
                    Finding(f.rule_id, f.severity, rel, f.line, f.message, f.detail, f.trace)
                    for f in f_gr
                ]
            file_findings.extend(f_gr)
        elif ext in JAVA_EXTS:
            jv_rel_idx = (
                p.relative_to(idx_root).as_posix() if p.is_relative_to(idx_root) else rel
            )
            f_jv = _scan_java(
                text,
                jv_rel_idx if is_single else rel,
                messages,
                repo_authz_helpers=authz_by_lang.get("java", frozenset()),
                cur_module=repo_index.rel_to_module(jv_rel_idx),
                repo_sink_helpers=sinks_by_lang.get("java"),
                repo_sanitizers=sanitizers_by_lang.get("java", frozenset()),
            )
            if is_single:
                f_jv = [
                    Finding(f.rule_id, f.severity, rel, f.line, f.message, f.detail, f.trace)
                    for f in f_jv
                ]
            file_findings.extend(f_jv)
        elif ext in YAML_EXTS:
            if low_name in {"docker-compose.yml", "docker-compose.yaml"}:
                for idx, ln in enumerate(text.splitlines(), start=1):
                    if re.search(r"image\s*:\s*[^:\s]+:latest\b", ln):
                        file_findings.append(
                            Finding(
                                "SEC_SUP_NPM_UNSAFE_INSTALL",
                                "error",
                                rel,
                                idx,
                                messages.get(
                                    "SEC_SUP_NPM_UNSAFE_INSTALL", "SEC_SUP_NPM_UNSAFE_INSTALL"
                                ),
                                "docker-compose image uses :latest",
                            )
                        )
            else:
                f_ym, u_ym = _scan_workflow_yaml(text, rel, messages, profile=profile)
                file_findings.extend(f_ym)
                file_unknowns.extend(u_ym)
        elif ext == ".json":
            f_js, u_js = _scan_json_config(text, rel, messages)
            file_findings.extend(f_js)
            file_unknowns.extend(u_js)
        elif _is_skill_markdown(p, Path(rel)):
            file_findings.extend(_scan_skill_markdown(text, rel, messages))
        else:
            file_findings.extend(
                _scan_other_text(
                    text,
                    rel,
                    messages,
                    file_path=p,
                    root_dir=target if not is_single else p.parent,
                )
            )

        lit_exts = PY_EXTS | JS_TS_EXTS | {".vue", ".json", ".toml"}
        if ext not in PY_EXTS and (low_name.startswith(".env") or ext in lit_exts):
            file_findings.extend(_scan_secret_literals(text, rel, messages, is_single=is_single))

        findings.extend(file_findings)
        unknowns.extend(file_unknowns)
        if cacheable:
            result_cache.put(rel, p, file_ctx, file_findings, file_unknowns)

    if not is_single:
        result_cache.prune(active_rels)
        result_cache.save()

    findings, _ = gate_common.filter_suppressed_findings(
        findings, target, is_single_file=is_single, no_suppress=no_suppress
    )
    unknowns, _ = gate_common.filter_suppressed_findings(
        unknowns, target, is_single_file=is_single, no_suppress=no_suppress
    )
    sg_hits, sg_used, sg_unknowns = _run_semgrep_scan(
        target, excludes, messages, is_single=is_single
    )
    engine_mode = "semgrep+ast" if sg_used else "ast_only"
    if sg_unknowns:
        unknowns.extend(sg_unknowns)
    if sg_hits:
        sg_hits, _ = gate_common.filter_suppressed_findings(
            sg_hits, target, is_single_file=is_single, no_suppress=no_suppress
        )
        seen_keys = {(f.file, f.line, f.rule_id) for f in findings}
        for sf in sg_hits:
            if (sf.file, sf.line, sf.rule_id) not in seen_keys:
                findings.append(sf)
                seen_keys.add((sf.file, sf.line, sf.rule_id))
    if baseline_path is not None and not no_suppress:
        findings, _ = gate_common.filter_baseline(
            findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    warnings = [f for f in findings if f.severity == "warning"]
    errors = [f for f in findings if f.severity != "warning"]
    if errors:
        return GateReport("FAIL", False, len(candidates), errors, unknowns, warnings, engine_mode)
    if unknowns:
        return GateReport("UNKNOWN", None, len(candidates), errors, unknowns, warnings, engine_mode)
    return GateReport("PASS", True, len(candidates), errors, unknowns, warnings, engine_mode)


def check_path(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
) -> list[Finding]:
    rep = check_path_report(target, lang=lang, locales_dir=locales_dir, exclude_paths=exclude_paths)
    items = list(rep.findings) + list(rep.warnings)
    for u in rep.unknowns:
        items.append(Finding(u.code, "unknown", u.file, u.line, u.detail, u.detail))
    return items


def run_self_test() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bad_py = base / "bad.py"
        bad_py.write_text(
            "import pickle, subprocess\n"
            "def f(x, cur, q):\n"
            "    cur.execute(f'SELECT * FROM u WHERE id={q}')\n"
            "    subprocess.run(q, shell=True)\n"
            "    return pickle.loads(x)\n",
            encoding="utf-8",
        )
        rep_bad = check_path_report(bad_py, lang="en")
        ok_py = base / "ok.py"
        ok_py.write_text(
            "import json, subprocess\n"
            "def f(x, cur, q):\n"
            "    cur.execute('SELECT * FROM u WHERE id=?', (q,))\n"
            "    subprocess.run(['echo', q], shell=False)\n"
            "    return json.loads(x)\n",
            encoding="utf-8",
        )
        rep_ok = check_path_report(ok_py, lang="en")
        ok = rep_bad.status == "FAIL" and len(rep_bad.findings) >= 3 and rep_ok.status == "PASS"
        print("[PASS] sec_gate self-test OK" if ok else "[FAIL] sec_gate self-test failed")
        return 0 if ok else 1


def _py_ast_safe_fixes(raw: str) -> str:
    try:
        tree = ast.parse(raw)
    except SyntaxError:
        return raw
    raw_b = raw.encode("utf-8")
    lines = raw_b.splitlines(keepends=True)
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln))
    edits: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if len(node.args) != 1 or node.keywords:
            continue
        arg = node.args[0]
        if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
            continue
        meth = node.func.attr
        if meth not in {"startswith", "endswith"}:
            continue
        val = arg.value
        if node.end_lineno is None or node.end_col_offset is None:
            continue
        s_pos = offs[node.lineno - 1] + node.col_offset
        e_pos = offs[node.end_lineno - 1] + node.end_col_offset
        r_s = offs[node.func.value.lineno - 1] + node.func.value.col_offset
        r_e = offs[node.func.value.end_lineno - 1] + node.func.value.end_col_offset
        recv = raw_b[r_s:r_e].decode("utf-8")
        q_off = offs[arg.lineno - 1] + arg.col_offset
        q = raw_b[q_off : q_off + 1].decode("utf-8")
        if q not in {"'", '"'}:
            continue
        rep = None
        if meth == "endswith" and _HOST_BOUNDARY_RE.search(recv):
            if "." in val and not val.startswith(".") and "/" not in val:
                rep = f"({recv} == {q}{val}{q} or {recv}.endswith({q}.{val}{q}))"
        elif meth == "startswith" and PATH_NAME_RE.search(recv) and val.startswith("/"):
            trimmed = val.rstrip("/")
            if trimmed:
                rep = f"({recv} == {q}{trimmed}{q} or {recv}.startswith({q}{trimmed}/{q}))"
        if rep is not None:
            edits.append((s_pos, e_pos, rep))
    if not edits:
        return raw
    out_b = raw_b
    for st_i, en_i, rep in sorted(edits, reverse=True):
        out_b = out_b[:st_i] + rep.encode("utf-8") + out_b[en_i:]
    return out_b.decode("utf-8")


def apply_safe_fixes(target: Path, exclude_paths: list[str] | tuple[str, ...] = ()) -> int:
    target = target.resolve()
    if not target.exists():
        return 0
    excludes = _normalize_excludes(exclude_paths)
    files = [target] if target.is_file() else [
        fp for fp in gate_common.walk_files_pruned(target, SKIP_DIRS)
        if fp.is_file() and not _is_excluded(fp.relative_to(target), excludes)
    ]
    fixed_files = 0
    js_pat = re.compile(
        r"(?<![\w.$])([A-Za-z_$][\w.$]*)\.(startsWith|endsWith)\(\s*([\x27\x22])([^\x27\x22]+)\3\s*\)"
    )
    for fp in files:
        ext = fp.suffix.lower()
        if ext not in PY_EXTS and ext not in JS_TS_EXTS:
            continue
        try:
            raw = fp.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if ext in PY_EXTS:
            updated = _py_ast_safe_fixes(raw)
        else:
            def _repl(m: re.Match[str]) -> str:
                recv, meth, q, val = m.group(1), m.group(2), m.group(3), m.group(4)
                if meth == "endsWith" and _HOST_BOUNDARY_RE.search(recv):
                    if "." in val and not val.startswith(".") and "/" not in val:
                        return f"({recv} === {q}{val}{q} || {recv}.endsWith({q}.{val}{q}))"
                elif meth == "startsWith" and PATH_NAME_RE.search(recv) and val.startswith("/"):
                    trimmed = val.rstrip("/")
                    if trimmed:
                        return (
                            f"({recv} === {q}{trimmed}{q} "
                            f"|| {recv}.startsWith({q}{trimmed}/{q}))"
                        )
                return m.group(0)
            updated = js_pat.sub(_repl, raw)
        if updated != raw:
            fp.write_bytes(updated.encode("utf-8"))
            fixed_files += 1
    return fixed_files

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sec_gate", description="Zero-dependency deterministic security gate."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="Scan a file or directory for security anti-patterns.")
    chk.add_argument("target", type=Path, nargs="?", default=Path("."))
    chk.add_argument("--lang", choices=["zh-CN", "en"], default="zh-CN")
    chk.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    chk.add_argument("--strict-unknown", action="store_true")
    chk.add_argument("--no-suppress", action="store_true")
    chk.add_argument("--exclude", action="append", default=[])
    chk.add_argument("--baseline", type=Path, default=None)
    chk.add_argument("--write-baseline", type=Path, default=None)
    chk.add_argument("--profile", choices=["strict", "standard"], default="strict")
    chk.add_argument("--fix", action="store_true")
    chk.add_argument("--allow-degraded", action="store_true")
    sub.add_parser("self-test", help="Run embedded sec_gate self-test.")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    if args.command == "check":
        if args.fix:
            apply_safe_fixes(args.target, exclude_paths=args.exclude)
        rep = check_path_report(
            args.target,
            lang=args.lang,
            exclude_paths=args.exclude,
            no_suppress=args.no_suppress,
            profile=args.profile,
        )
        findings = rep.findings
        suppressed = 0
        if args.write_baseline is not None:
            if rep.status in ("ERROR", "UNKNOWN"):
                print(
                    f"[ERROR] Cannot write sec_gate baseline when status={rep.status}",
                    file=sys.stderr,
                )
                return 2 if rep.status == "ERROR" else 1
            written = gate_common.write_baseline(
                args.write_baseline, findings, args.target.resolve().name
            )
            if args.format == "json":
                print(json.dumps({"status": "PASS", "baseline_written": written}))
            else:
                print(
                    f"[PASS] wrote sec_gate baseline ({written} finding(s)) -> "
                    f"{args.write_baseline}"
                )
            return 0
        if args.baseline is not None and not args.no_suppress:
            try:
                bl = gate_common.load_baseline(args.baseline, args.target.resolve().name)
            except (FileNotFoundError, ValueError) as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 2
            findings, suppressed = gate_common.filter_baseline(findings, bl)
        status = "FAIL" if findings else ("UNKNOWN" if rep.unknowns else "PASS")
        passed: bool | None = (
            True
            if status == "PASS"
            else (False if status == "FAIL" else (False if args.strict_unknown else None))
        )
        if args.format == "json":
            payload = {
                "status": status,
                "engine": rep.engine,
                "passed": passed,
                "scanned_files": rep.scanned_files,
                "count": len(findings),
                "warning_count": len(rep.warnings),
                "unknown_count": len(rep.unknowns),
                "baseline_suppressed": suppressed,
                "findings": [asdict(f) for f in findings],
                "unknowns": [asdict(u) for u in rep.unknowns],
                "warnings": [asdict(w) for w in rep.warnings],
                "blind_spots": list(rep.blind_spots),
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        elif args.format == "sarif":
            sarif = gate_common.findings_to_sarif(
                findings, tool_name="dev-skills-sec", status=status
            )
            print(json.dumps(sarif, ensure_ascii=False, indent=2))
        else:
            is_partial = status == "PASS" and rep.engine == "ast_only" and not args.allow_degraded
            label = "PARTIAL" if is_partial else status
            print(
                f"[{label}] sec_gate ({rep.scanned_files} file(s), "
                f"{len(findings)} finding(s), {len(rep.unknowns)} unknown(s), engine={rep.engine})"
            )
            for f in findings:
                print(f"  - [{f.rule_id}] {f.file}:{f.line} {f.message} ({f.detail})")
            for u in rep.unknowns:
                print(f"  - [UNKNOWN:{u.code}] {u.file}:{u.line} {u.detail}")
            for w in rep.warnings:
                print(f"  - [WARNING:{w.rule_id}] {w.file}:{w.line} {w.message} ({w.detail})")
            for note in rep.blind_spots:
                print(f"  - [NOTE] Blind spot: {note}")
        if status == "FAIL" or (status == "UNKNOWN" and args.strict_unknown):
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
