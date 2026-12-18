from __future__ import annotations

import argparse
import ast
import builtins as _py_builtins
import concurrent.futures
import json
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import gate_common
import repo_index
from be_constants import (  # noqa: F401
    BE_RULE_IDS,
    HTTP_CLIENT_CTORS,
    HTTP_VERBS,
    INPROCESS_TRANSPORT_SUFFIXES,
    SECRET_KEY_RE,
    SKIP_DIRS,
    SUBPROCESS_FUNCS,
    TEST_ENV_RE,
    UNLISTED_HTTP_CLIENT_CTORS,
    Finding,
    GateReport,
    UnknownItem,
    _read_be_source,
    load_locale,
)
from be_lang_scanners import (  # noqa: F401
    JS_TS_EXTENSIONS,
    _scan_go_file,
    _scan_java_file,
    _scan_js_ts_file,
    _scan_rust_file,
)


def _is_test_file(rel_path: Path, root_is_test_dir: bool = False) -> bool:
    if root_is_test_dir:
        return True
    parts = {part.lower() for part in rel_path.parts[:-1]}
    if parts & {"tests", "test", "__tests__"}:
        return True
    name = rel_path.name.lower()
    return (
        name.startswith("test_") or name.endswith("_test.py") or name in {"test.py", "conftest.py"}
    )


def _build_import_map(tree: ast.AST, cur_module: str = "") -> dict[str, str]:
    aliases: dict[str, str] = {}
    mod_parts = cur_module.split(".") if cur_module else []

    def _iter_scope_nodes(stmts_in: list[ast.stmt]):
        for st_in in stmts_in:
            if isinstance(st_in, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            stack = [st_in]
            while stack:
                cur = stack.pop()
                yield cur
                for ch in reversed(list(ast.iter_child_nodes(cur))):
                    if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        stack.append(ch)

    iter_nodes = (
        _iter_scope_nodes(tree)
        if isinstance(tree, list)
        else _iter_scope_nodes(getattr(tree, "body", [tree]))
    )
    for node in iter_nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                if alias.asname:
                    aliases[local] = alias.name
                else:
                    aliases[local] = local
        elif isinstance(node, ast.ImportFrom):
            base_mod = node.module or ""
            if node.level > 0 and mod_parts:
                up = mod_parts[: -node.level] if node.level <= len(mod_parts) else []
                base_mod = ".".join([*up, base_mod]) if base_mod else ".".join(up)
            if not base_mod:
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"{base_mod}.{alias.name}"
    return aliases


def _resolve_dotted(node: ast.AST, aliases: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        parent = _resolve_dotted(node.value, aliases)
        return f"{parent}.{node.attr}" if parent else None
    return None


def _has_non_none_timeout(call: ast.Call) -> tuple[bool, bool, bool]:
    """Return (has_valid_timeout, has_kwargs_unpack, explicit_none)."""
    has_kwargs = False
    for kw in call.keywords:
        if kw.arg is None:
            has_kwargs = True
        elif kw.arg == "timeout":
            if isinstance(kw.value, ast.Constant) and kw.value.value is None:
                return False, False, True
            return True, False, False
    return False, has_kwargs, False


def _is_inprocess_transport_ctor(ctor: str | None) -> bool:
    if not ctor:
        return False
    return ctor in {"ASGITransport", "WSGITransport", "MockTransport"} or ctor.endswith(
        INPROCESS_TRANSPORT_SUFFIXES
    )


def _is_inprocess_http_client(
    call: ast.Call, aliases: dict[str, str], inprocess_transports: set[str]
) -> bool:
    for kw in call.keywords:
        if kw.arg == "app" and not (isinstance(kw.value, ast.Constant) and kw.value.value is None):
            return True
        if kw.arg == "transport":
            if isinstance(kw.value, ast.Call):
                ctor = _resolve_dotted(kw.value.func, aliases)
                if _is_inprocess_transport_ctor(ctor):
                    return True
            elif isinstance(kw.value, ast.Name) and kw.value.id in inprocess_transports:
                return True
    return False


def _has_dynamic_transport(call: ast.Call, inprocess_transports: set[str]) -> bool:
    for kw in call.keywords:
        if kw.arg == "transport":
            if isinstance(kw.value, ast.Name) and kw.value.id not in inprocess_transports:
                return True
            if not isinstance(kw.value, ast.Call):
                return True
    return False


def _collect_bindings(
    tree: ast.AST, aliases: dict[str, str]
) -> tuple[dict[str, bool], dict[str, bool], set[str], set[str], set[str]]:
    """Collect one-hop bindings:
    - http_clients: var_name -> True if ctor has valid timeout or in-process transport
    - bool_vars: var_name -> constant bool value
    - test_env_vars: var_names bound to TESTING/TEST_MODE env vars
    - inprocess_transports: var_names bound to ASGI/WSGI/Mock transports
    - dynamic_transport_clients: var_names of httpx clients with unresolvable transport=
    """
    http_clients: dict[str, bool] = {}
    bool_vars: dict[str, bool] = {}
    test_env_vars: set[str] = set()
    inprocess_transports: set[str] = set()
    dynamic_transport_clients: set[str] = set()
    unlisted_http_clients: set[str] = set()

    def _target_key(target: ast.AST) -> str | None:
        if isinstance(target, ast.Name):
            return target.id
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            return f"{target.value.id}.{target.attr}"
        return None

    def _record_assign(target: ast.AST, value: ast.AST) -> None:
        name = _target_key(target)
        if name is None:
            return
        if isinstance(value, ast.Constant) and isinstance(value.value, bool):
            bool_vars[name] = value.value
            return
        if isinstance(value, ast.Call):
            ctor = _resolve_dotted(value.func, aliases)
            if _is_inprocess_transport_ctor(ctor):
                inprocess_transports.add(name)
                return
            if ctor in HTTP_CLIENT_CTORS:
                has_to, _, _ = _has_non_none_timeout(value)
                inproc = _is_inprocess_http_client(value, aliases, inprocess_transports)
                if (
                    not has_to
                    and not inproc
                    and _has_dynamic_transport(value, inprocess_transports)
                ):
                    dynamic_transport_clients.add(name)
                http_clients[name] = (has_to or inproc) if ctor != "requests.Session" else False
                return
            if ctor in UNLISTED_HTTP_CLIENT_CTORS:
                has_to, _, _ = _has_non_none_timeout(value)
                has_pos = ctor.startswith("http.client.") and len(value.args) >= 3
                if not has_to and not has_pos:
                    unlisted_http_clients.add(name)
                return
        for sub in ast.walk(value):
            env_key = _extract_env_key(sub, aliases)
            if env_key and TEST_ENV_RE.match(env_key):
                test_env_vars.add(name)
                break

    def _iter_scope(stmts_in):
        for st_in in stmts_in:
            if isinstance(st_in, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            stk = [st_in]
            while stk:
                cur = stk.pop()
                yield cur
                for ch in reversed(list(ast.iter_child_nodes(cur))):
                    if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        stk.append(ch)

    nodes_it = (
        _iter_scope(tree) if isinstance(tree, list) else _iter_scope(getattr(tree, "body", [tree]))
    )
    for node in nodes_it:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                _record_assign(tgt, node.value)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            _record_assign(node.target, node.value)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    _record_assign(item.optional_vars, item.context_expr)
    return (
        http_clients,
        bool_vars,
        test_env_vars,
        inprocess_transports,
        dynamic_transport_clients,
        unlisted_http_clients,
    )


def _is_broad_exception(exc_type: ast.expr | None, aliases: dict[str, str] | None = None) -> bool:
    if exc_type is None:
        return True
    if aliases is not None and exc_type is not None:
        d_exc = _resolve_dotted(exc_type, aliases)
        if d_exc in {"Exception", "BaseException", "builtins.Exception", "builtins.BaseException"}:
            return True
    if isinstance(exc_type, ast.Name):
        return exc_type.id in {"Exception", "BaseException"}
    if isinstance(exc_type, ast.Tuple):
        return any(
            isinstance(elt, ast.Name) and elt.id in {"Exception", "BaseException"}
            for elt in exc_type.elts
        )
    return False


def _is_trivial_swallow_stmt(stmt: ast.stmt) -> bool:
    if isinstance(stmt, (ast.Pass, ast.Continue)):
        return True
    if (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and stmt.value.value is Ellipsis
    ):
        return True
    if isinstance(stmt, ast.Return):
        val = stmt.value
        if val is None:
            return True
        if isinstance(val, ast.Constant) and val.value in (None, "", False, 0):
            return True
        if isinstance(val, (ast.List, ast.Dict, ast.Tuple)) and not (
            val.keys if isinstance(val, ast.Dict) else val.elts
        ):
            return True
        if (
            isinstance(val, ast.Call)
            and isinstance(val.func, ast.Name)
            and val.func.id in {"list", "dict", "set", "tuple"}
            and not val.args
            and not val.keywords
        ):
            return True
    return False


def _is_logging_only_expr(stmt: ast.stmt) -> bool:
    if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
        return False
    func = stmt.value.func
    if isinstance(func, ast.Name) and func.id in {"print", "log"}:
        return True
    if isinstance(func, ast.Attribute) and func.attr in {
        "debug",
        "info",
        "warning",
        "warn",
        "error",
        "exception",
        "critical",
        "log",
    }:
        return True
    return False


_CLEANUP_CALL_ATTRS = frozenset(
    {
        "close",
        "aclose",
        "unlink",
        "rmtree",
        "remove",
        "kill",
        "terminate",
        "wait",
        "shutdown",
        "cleanup",
        "dispose",
        "release",
        "flush",
    }
)


def _is_cleanup_try_body(body: list[ast.stmt]) -> bool:
    """Return True when try-body only performs 1-2 best-effort resource cleanup calls."""
    if not body or len(body) > 2:
        return False
    for stmt in body:
        if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
            return False
        func = stmt.value.func
        attr = (
            func.attr
            if isinstance(func, ast.Attribute)
            else (func.id if isinstance(func, ast.Name) else "")
        )
        if attr not in _CLEANUP_CALL_ATTRS:
            return False
    return True


def _is_silent_swallow_body(body: list[ast.stmt]) -> bool:
    if not body:
        return True
    if any(isinstance(s, ast.Raise) for s in body):
        return False
    has_swallow_terminator = False
    has_logging = False
    has_return = False
    for stmt in body:
        if _is_trivial_swallow_stmt(stmt):
            has_swallow_terminator = True
            if isinstance(stmt, ast.Return):
                has_return = True
        elif _is_logging_only_expr(stmt):
            has_logging = True
        else:
            return False
    if has_logging and has_return:
        return False
    return has_swallow_terminator


def _is_mutable_default(node: ast.expr | None) -> bool:
    if node is None:
        return False
    if isinstance(node, (ast.List, ast.Dict, ast.Set)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"list", "dict", "set"}
    return False


def _extract_env_key(node: ast.AST, aliases: dict[str, str]) -> str | None:
    if isinstance(node, ast.Call):
        name = _resolve_dotted(node.func, aliases)
        if name in {"os.getenv", "os.environ.get"}:
            key_node: ast.expr | None = node.args[0] if node.args else None
            if key_node is None:
                for kw in node.keywords:
                    if kw.arg == "key":
                        key_node = kw.value
                        break
            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                return key_node.value
    if (
        isinstance(node, ast.Subscript)
        and _resolve_dotted(node.value, aliases) == "os.environ"
        and isinstance(node.slice, ast.Constant)
        and isinstance(node.slice.value, str)
    ):
        return node.slice.value
    return None


def _is_http_call(
    node: ast.Call,
    aliases: dict[str, str],
    http_clients: dict[str, bool],
    inprocess_transports: set[str],
    dynamic_transport_clients: set[str],
) -> tuple[bool, str, bool, bool]:
    """Return (is_http, label, client_has_default_timeout, has_dynamic_transport)."""
    dotted = _resolve_dotted(node.func, aliases)
    if dotted is not None:
        parts = dotted.split(".")
        if len(parts) >= 2 and parts[0] in {"requests", "httpx"} and parts[-1] in HTTP_VERBS:
            return True, dotted, False, False
        if dotted in {"urllib.request.urlopen", "urlopen"}:
            return True, dotted, False, False
    if isinstance(node.func, ast.Attribute) and node.func.attr in HTTP_VERBS:
        recv = node.func.value
        recv_key = (
            recv.id
            if isinstance(recv, ast.Name)
            else (
                f"{recv.value.id}.{recv.attr}"
                if isinstance(recv, ast.Attribute) and isinstance(recv.value, ast.Name)
                else None
            )
        )
        if recv_key and recv_key in http_clients:
            return (
                True,
                f"{recv_key}.{node.func.attr}",
                http_clients[recv_key],
                recv_key in dynamic_transport_clients,
            )
        if isinstance(recv, ast.Call):
            ctor = _resolve_dotted(recv.func, aliases)
            if ctor in HTTP_CLIENT_CTORS:
                has_to, _, _ = _has_non_none_timeout(recv)
                inproc = _is_inprocess_http_client(recv, aliases, inprocess_transports)
                dyn_t = (
                    not has_to and not inproc and _has_dynamic_transport(recv, inprocess_transports)
                )
                default_ok = (has_to or inproc) if ctor != "requests.Session" else False
                return True, f"{ctor}().{node.func.attr}", default_ok, dyn_t
    return False, "", False, False


def _check_test_expr(
    expr: ast.AST,
    aliases: dict[str, str],
    test_env_vars: set[str],
) -> str | None:
    for sub in ast.walk(expr):
        env_key = _extract_env_key(sub, aliases)
        if env_key and TEST_ENV_RE.match(env_key):
            return env_key
        if isinstance(sub, ast.Name) and sub.id in test_env_vars:
            return sub.id
    return None


RESOURCE_LEAK_CTORS = {
    "open",
    "builtins.open",
    "sqlite3.connect",
    "httpx.Client",
    "httpx.AsyncClient",
    "aiohttp.ClientSession",
    "requests.Session",
    "requests.sessions.Session",
}


def _scan_py_resource_leaks(
    stmts: list[ast.stmt],
    aliases: dict[str, str],
    rel_str: str,
    messages: dict[str, str],
    findings: list[Finding],
) -> None:
    if not stmts:
        return
    managed: set[str] = set()
    closed_or_returned: set[str] = set()
    opened: list[tuple[str, int, str]] = []

    def _walk_local(ns: list[ast.stmt], in_with: bool = False) -> None:
        for st in ns:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(st, (ast.With, ast.AsyncWith)):
                for it in st.items:
                    if isinstance(it.optional_vars, ast.Name):
                        managed.add(it.optional_vars.id)
                _walk_local(st.body, in_with=True)
                continue
            for sub in ast.walk(st):
                if isinstance(sub, ast.Return) and sub.value is not None:
                    for rv in ast.walk(sub.value):
                        if isinstance(rv, ast.Name):
                            closed_or_returned.add(rv.id)
                elif isinstance(sub, ast.Call):
                    if isinstance(sub.func, ast.Attribute) and sub.func.attr in {"close", "aclose"}:
                        if isinstance(sub.func.value, ast.Name):
                            closed_or_returned.add(sub.func.value.id)
                elif isinstance(sub, ast.Expr) and isinstance(sub.value, ast.Call):
                    cname = _resolve_dotted(sub.value.func, aliases)
                    if cname and cname.endswith(".create_task"):
                        findings.append(
                            Finding(
                                "BE_UNCLOSED_RESOURCE_OR_LEAK",
                                "error",
                                rel_str,
                                sub.lineno,
                                messages["BE_UNCLOSED_RESOURCE_OR_LEAK"],
                                f"Unreferenced {cname}() fire-and-forget task",
                            )
                        )
            if not in_with and isinstance(st, ast.Assign) and isinstance(st.value, ast.Call):
                cname = _resolve_dotted(st.value.func, aliases)
                if cname in RESOURCE_LEAK_CTORS:
                    is_inproc_kw = cname in {"httpx.Client", "httpx.AsyncClient"} and any(
                        kw.arg in {"app", "transport"} for kw in st.value.keywords
                    )
                    if not is_inproc_kw:
                        for tgt in st.targets:
                            if isinstance(tgt, ast.Name):
                                opened.append((tgt.id, st.lineno, cname))
            for child_attr in ("body", "orelse", "finalbody"):
                child = getattr(st, child_attr, None)
                if isinstance(child, list):
                    _walk_local(child, in_with=in_with)
            if isinstance(st, ast.Try):
                for h in st.handlers:
                    _walk_local(h.body, in_with=in_with)

    _walk_local(stmts)
    for var_name, ln, cname in opened:
        if var_name not in managed and var_name not in closed_or_returned:
            findings.append(
                Finding(
                    "BE_UNCLOSED_RESOURCE_OR_LEAK",
                    "error",
                    rel_str,
                    ln,
                    messages["BE_UNCLOSED_RESOURCE_OR_LEAK"],
                    f"{var_name} = {cname}(...) opened outside with/async with without close()",
                )
            )


_PROD_MOCK_MOD_RE = re.compile(
    r"(?:^|\.)(?:mocks|__mocks__|fixtures|seeds|faker|factory_boy|pytest)(?:\.|$)"
    r"|^unittest\.mock(?:\.|$)",
    re.I,
)
_LOOPBACK_URL_RE = re.compile(r"^https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)\b", re.I)
_IO_AUTH_EXC_NAMES = {
    "RequestException",
    "HTTPError",
    "TimeoutError",
    "ConnectionError",
    "SQLAlchemyError",
    "PermissionError",
}


def _is_io_auth_exception(exc_node: ast.expr | None, aliases: dict[str, str]) -> bool:
    if exc_node is None:
        return False
    elts = exc_node.elts if isinstance(exc_node, ast.Tuple) else [exc_node]
    for el in elts:
        name = _resolve_dotted(el, aliases)
        if name and name.split(".")[-1] in _IO_AUTH_EXC_NAMES:
            return True
    return False


def _scan_py_batch_and_error_leaks(
    tree: ast.AST,
    source: str,
    rel_str: str,
    messages: dict[str, str],
    findings: list[Finding],
) -> None:
    batch_fn_re = re.compile(
        r"(?:worker|poll|advance|process_?batch|run_?batch|sweep|drain|tick)", re.I
    )
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and batch_fn_re.search(fn.name):
            for st in fn.body:
                if isinstance(st, (ast.For, ast.AsyncFor)):
                    has_try = any(isinstance(n, ast.Try) for n in ast.walk(st))
                    has_io = any(
                        isinstance(n, ast.Await)
                        or (
                            isinstance(n, ast.Call)
                            and isinstance(n.func, ast.Attribute)
                            and n.func.attr in {"execute", "query", "post", "get"}
                        )
                        for n in ast.walk(st)
                    )
                    if has_io and not has_try:
                        findings.append(
                            Finding(
                                "BE_BATCH_UNISOLATED_LOOP",
                                "error",
                                rel_str,
                                st.lineno,
                                messages["BE_BATCH_UNISOLATED_LOOP"],
                                f"unisolated batch loop in {fn.name}",
                            )
                        )
    for idx, line in enumerate(source.splitlines(), 1):
        if re.search(
            r"(?:HTTPException\s*\([^)]*detail\s*=\s*str\(|JSONResponse\s*\([^)]*(?:str\(|traceback\.format_exc))",
            line,
        ):
            findings.append(
                Finding(
                    "BE_RAW_ERROR_LEAK",
                    "error",
                    rel_str,
                    idx,
                    messages["BE_RAW_ERROR_LEAK"],
                    "raw exception detail returned in HTTP response",
                )
            )


def _scan_py_prod_boundary(
    tree: ast.Module,
    source: str,
    rel_str: str,
    aliases: dict[str, str],
    messages: dict[str, str],
    findings: list[Finding],
) -> None:
    if rel_str.startswith(("scripts/", "examples/", "evals/")) or Path(rel_str).name in {
        "be_gate.py",
        "sec_gate.py",
        "db_gate.py",
        "test_gate.py",
        "deliver_gate.py",
    }:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for al in node.names:
                if _PROD_MOCK_MOD_RE.search(al.name):
                    findings.append(
                        Finding(
                            "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
                            "error",
                            rel_str,
                            node.lineno,
                            messages["BE_PROD_MOCK_OR_FIXTURE_IMPORT"],
                            al.name,
                        )
                    )
        elif isinstance(node, ast.ImportFrom) and node.module:
            if _PROD_MOCK_MOD_RE.search(node.module):
                findings.append(
                    Finding(
                        "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
                        "error",
                        rel_str,
                        node.lineno,
                        messages["BE_PROD_MOCK_OR_FIXTURE_IMPORT"],
                        node.module,
                    )
                )
        elif isinstance(node, ast.Call):
            cname = _resolve_dotted(node.func, aliases)
            if cname in {"os.getenv", "os.environ.get"} and len(node.args) >= 2:
                dflt = node.args[1]
                if isinstance(dflt, ast.Constant) and isinstance(dflt.value, str):
                    if _LOOPBACK_URL_RE.match(dflt.value):
                        findings.append(
                            Finding(
                                "BE_PROD_LOCALHOST_OR_LOOPBACK",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_PROD_LOCALHOST_OR_LOOPBACK"],
                                dflt.value[:60],
                            )
                        )
        elif isinstance(node, ast.Assign):
            if (
                isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
                and _LOOPBACK_URL_RE.match(node.value.value)
            ):
                for tgt in node.targets:
                    tname = _resolve_dotted(tgt, aliases).lower()
                    if any(k in tname for k in ("redirect_uri", "callback_url")):
                        findings.append(
                            Finding(
                                "BE_PROD_LOCALHOST_OR_LOOPBACK",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_PROD_LOCALHOST_OR_LOOPBACK"],
                                node.value.value[:60],
                            )
                        )
    if re.search(r"\bALL_SCOPES\b", source) and (
        re.search(r"\b(?:get_current_user|bypass|allow_dev)\b", source, re.I)
        or "auth" in rel_str.lower()
    ):
        for m in re.finditer(r"\bALL_SCOPES\b", source):
            findings.append(
                Finding(
                    "BE_AUTH_DEV_BYPASS",
                    "error",
                    rel_str,
                    source[: m.start()].count("\n") + 1,
                    messages["BE_AUTH_DEV_BYPASS"],
                    "ALL_SCOPES in auth path",
                )
            )




_PY_BUILTIN_NAMES: frozenset[str] = frozenset(dir(_py_builtins))
_PY_STDLIB_CONTAINER_METHODS: frozenset[str] = frozenset(
    {
        "get",
        "post",
        "put",
        "delete",
        "patch",
        "request",
        "items",
        "keys",
        "values",
        "add",
        "discard",
        "update",
        "pop",
        "popitem",
        "setdefault",
        "append",
        "extend",
        "insert",
        "remove",
        "clear",
        "copy",
        "sort",
        "reverse",
        "index",
        "count",
        "split",
        "rsplit",
        "splitlines",
        "strip",
        "lstrip",
        "rstrip",
        "join",
        "replace",
        "format",
        "encode",
        "decode",
        "lower",
        "upper",
        "startswith",
        "endswith",
        "find",
        "rfind",
        "isdigit",
        "isalpha",
        "isalnum",
        "isspace",
    }
)


def _scan_python_file(
    path: Path,
    rel_path: Path,
    messages: dict[str, str],
    root_is_test_dir: bool = False,
    repo_io_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    rel_str = rel_path.as_posix()
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    source, read_unk = _read_be_source(path, rel_str, messages)
    if source is None:
        return [], [read_unk] if read_unk is not None else []
    try:
        tree = gate_common.parse_python_ast_cached(path, source)
    except SyntaxError as exc:
        unknowns.append(UnknownItem("BE_PARSE_ERROR", rel_str, 1, str(exc)[:120]))
        return findings, unknowns

    is_test = _is_test_file(rel_path, root_is_test_dir)
    aliases = _build_import_map(tree, cur_module)
    local_defs = {
        n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    mod_binds = _collect_bindings(tree.body, aliases)
    if not is_test:
        _scan_py_resource_leaks(tree.body, aliases, rel_str, messages, findings)
        _scan_py_prod_boundary(tree, source, rel_str, aliases, messages, findings)
        _scan_py_batch_and_error_leaks(tree, source, rel_str, messages, findings)

    def _walk_scope_stmts(
        stmts_in: list[ast.stmt],
        cur_binds: tuple[Any, ...],
        in_loop: bool,
        in_raises_doc: bool = False,
    ) -> None:
        (
            http_clients,
            bool_vars,
            test_env_vars,
            inprocess_transports,
            dynamic_transport_clients,
            unlisted_http_clients,
        ) = cur_binds

        _COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)

        def _is_retry_lp(nd: ast.AST) -> bool:
            if not isinstance(nd, (ast.For, ast.AsyncFor)):
                return False
            td = ast.dump(nd.target) + " " + ast.dump(nd.iter)
            _bounded_re = r"(?:retry|retries|attempt|attempts|backoff|redirect|redirects|hop|hops)"
            if not re.search(_bounded_re, td, re.I):
                return False
            if (
                isinstance(nd.iter, ast.Call)
                and (_resolve_dotted(nd.iter.func, aliases) or "").rsplit(".", 1)[-1] == "range"
                and len(nd.iter.args) == 1
                and (
                    (
                        isinstance(nd.iter.args[0], ast.Constant)
                        and isinstance(nd.iter.args[0].value, int)
                        and 1 <= nd.iter.args[0].value <= 10
                    )
                    or bool(re.search(_bounded_re, ast.dump(nd.iter.args[0]), re.I))
                )
            ):
                return True
            for sub in ast.walk(nd):
                if (
                    isinstance(sub, ast.Call)
                    and (_resolve_dotted(sub.func, aliases) or "").rsplit(".", 1)[-1] == "sleep"
                ):
                    return True
                if isinstance(sub, ast.Name) and "backoff" in sub.id.lower():
                    return True
            return False

        def _iter_ns(nd: ast.AST, lp: bool):
            yield nd, lp
            if isinstance(nd, (ast.For, ast.AsyncFor)):
                yield from _iter_ns(nd.iter, lp)
                next_lp = lp or (not _is_retry_lp(nd))
                yield from _iter_ns(nd.target, next_lp)
                for ch in reversed(nd.body + nd.orelse):
                    if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        yield from _iter_ns(ch, next_lp)
                return
            if isinstance(nd, _COMP_NODES):
                for idx_g, g in enumerate(nd.generators):
                    yield from _iter_ns(g.iter, lp if idx_g == 0 else True)
                    yield from _iter_ns(g.target, True)
                    for if_nd in g.ifs:
                        yield from _iter_ns(if_nd, True)
                for fn_attr in ("elt", "key", "value"):
                    sub_el = getattr(nd, fn_attr, None)
                    if sub_el is not None:
                        yield from _iter_ns(sub_el, True)
                return
            next_lp = lp or isinstance(nd, ast.While)
            for ch in reversed(list(ast.iter_child_nodes(nd))):
                if not isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    yield from _iter_ns(ch, next_lp)

        for st_in in stmts_in:
            if isinstance(st_in, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not is_test:
                    _scan_py_resource_leaks(st_in.body, aliases, rel_str, messages, findings)
                defaults = list(st_in.args.defaults) + list(st_in.args.kw_defaults)
                if any(_is_mutable_default(d) for d in defaults):
                    findings.append(
                        Finding(
                            "BE_MUTABLE_DEFAULT_ARG",
                            "error",
                            rel_str,
                            st_in.lineno,
                            messages["BE_MUTABLE_DEFAULT_ARG"],
                            f"def {st_in.name}(...)",
                        )
                    )
                loc_b = _collect_bindings(st_in.body, aliases)
                merged = (
                    {**http_clients, **loc_b[0]},
                    {**bool_vars, **loc_b[1]},
                    test_env_vars | loc_b[2],
                    inprocess_transports | loc_b[3],
                    dynamic_transport_clients | loc_b[4],
                    unlisted_http_clients | loc_b[5],
                )
                doc_str = ast.get_docstring(st_in) or ""
                fn_raises_doc = bool(re.search(r"\bRaises\s*:", doc_str, re.I))
                _walk_scope_stmts(st_in.body, merged, False, fn_raises_doc)
                continue
            if isinstance(st_in, ast.ClassDef):
                cls_http = dict(http_clients)
                cls_bool = dict(bool_vars)
                cls_tenv = set(test_env_vars)
                cls_inproc = set(inprocess_transports)
                cls_dyn = set(dynamic_transport_clients)
                cls_unlisted = set(unlisted_http_clients)
                for m_st in st_in.body:
                    if isinstance(m_st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        mb = _collect_bindings(m_st.body, aliases)
                        cls_http.update({k: v for k, v in mb[0].items() if k.startswith("self.")})
                        cls_bool.update({k: v for k, v in mb[1].items() if k.startswith("self.")})
                        cls_tenv.update(k for k in mb[2] if k.startswith("self."))
                        cls_inproc.update(k for k in mb[3] if k.startswith("self."))
                        cls_dyn.update(k for k in mb[4] if k.startswith("self."))
                        cls_unlisted.update(k for k in mb[5] if k.startswith("self."))
                _walk_scope_stmts(
                    st_in.body,
                    (cls_http, cls_bool, cls_tenv, cls_inproc, cls_dyn, cls_unlisted),
                    False,
                )
                continue
            cleanup_handler_lines: set[int] = set()
            for node, cur_in_loop in _iter_ns(st_in, in_loop):
                if isinstance(node, ast.Try):
                    if _is_cleanup_try_body(node.body):
                        for h in node.handlers:
                            if h.type is not None:
                                cleanup_handler_lines.add(h.lineno)
                    for fb_stmt in node.finalbody:
                        for fb_sub in ast.walk(fb_stmt):
                            if isinstance(fb_sub, ast.Try):
                                for h in fb_sub.handlers:
                                    if h.type is not None:
                                        cleanup_handler_lines.add(h.lineno)
                if isinstance(node, ast.ExceptHandler):
                    if node.lineno in cleanup_handler_lines:
                        continue
                    if node.type is None or (
                        _is_broad_exception(node.type, aliases)
                        and _is_silent_swallow_body(node.body)
                    ):
                        detail = "bare except:" if node.type is None else "silent broad except"
                        findings.append(
                            Finding(
                                "BE_BARE_OR_SILENT_EXCEPT",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_BARE_OR_SILENT_EXCEPT"],
                                detail,
                            )
                        )
                    elif (
                        not is_test
                        and _is_silent_swallow_body(node.body)
                        and (in_raises_doc or _is_io_auth_exception(node.type, aliases))
                    ):
                        findings.append(
                            Finding(
                                "BE_SILENT_EXCEPTION_FALLBACK",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_SILENT_EXCEPTION_FALLBACK"],
                                "silent exception fallback",
                            )
                        )

                elif isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and not is_test:
                    if len(node.values) >= 2:
                        env_key = _extract_env_key(node.values[0], aliases)
                        if env_key and SECRET_KEY_RE.search(env_key):
                            rhs = node.values[1]
                            if (
                                isinstance(rhs, ast.Constant)
                                and isinstance(rhs.value, str)
                                and rhs.value
                            ):
                                findings.append(
                                    Finding(
                                        "BE_HARDCODED_SECRET_FALLBACK",
                                        "error",
                                        rel_str,
                                        node.lineno,
                                        messages["BE_HARDCODED_SECRET_FALLBACK"],
                                        f"{env_key!r} or <non-empty literal>",
                                    )
                                )
                            elif not (isinstance(rhs, ast.Constant) and rhs.value in ("", None)):
                                unknowns.append(
                                    UnknownItem(
                                        "BE_SECRET_DYNAMIC_FALLBACK",
                                        rel_str,
                                        node.lineno,
                                        f"{env_key!r} or <dynamic fallback>",
                                    )
                                )

                elif isinstance(node, ast.Call):
                    # 1. HTTP client calls missing explicit non-None timeout
                    is_http, http_label, client_has_to, dyn_transport = _is_http_call(
                        node, aliases, http_clients, inprocess_transports, dynamic_transport_clients
                    )
                    if not is_http and not _has_non_none_timeout(node)[0]:
                        dotted_call = _resolve_dotted(node.func, aliases)
                        if dotted_call == "aiohttp.request":
                            unknowns.append(
                                UnknownItem(
                                    "BE_HTTP_UNLISTED_CLIENT",
                                    rel_str,
                                    node.lineno,
                                    f"{dotted_call} (unlisted HTTP client; verify timeout)",
                                )
                            )
                        elif isinstance(node.func, ast.Attribute) and node.func.attr in HTTP_VERBS:
                            recv = node.func.value
                            recv_key = (
                                recv.id
                                if isinstance(recv, ast.Name)
                                else (
                                    f"{recv.value.id}.{recv.attr}"
                                    if isinstance(recv, ast.Attribute)
                                    and isinstance(recv.value, ast.Name)
                                    else None
                                )
                            )
                            inline_ctor = (
                                _resolve_dotted(recv.func, aliases)
                                if isinstance(recv, ast.Call)
                                else None
                            )
                            if recv_key and recv_key in unlisted_http_clients:
                                unknowns.append(
                                    UnknownItem(
                                        "BE_HTTP_UNLISTED_CLIENT",
                                        rel_str,
                                        node.lineno,
                                        f"{recv_key}.{node.func.attr} "
                                        "(unlisted HTTP client; verify timeout)",
                                    )
                                )
                            elif (
                                inline_ctor in UNLISTED_HTTP_CLIENT_CTORS
                                and not _has_non_none_timeout(recv)[0]
                            ):
                                unknowns.append(
                                    UnknownItem(
                                        "BE_HTTP_UNLISTED_CLIENT",
                                        rel_str,
                                        node.lineno,
                                        f"{inline_ctor}().{node.func.attr} "
                                        "(unlisted HTTP client; verify timeout)",
                                    )
                                )
                    if is_http and cur_in_loop and not is_test:
                        findings.append(
                            Finding(
                                "BE_N_PLUS_ONE_LOOP_IO",
                                "error",
                                rel_str,
                                node.lineno,
                                messages.get("BE_N_PLUS_ONE_LOOP_IO", "N+1 HTTP call inside loop"),
                                f"{http_label} inside loop",
                            )
                        )
                    elif cur_in_loop and not is_test and repo_io_helpers:
                        io_cname = _resolve_dotted(node.func, aliases)
                        io_short = io_cname.rsplit(".", 1)[-1] if io_cname else ""
                        cands = {io_cname} if io_cname else set()
                        if cur_module and io_cname and "." not in io_cname:
                            cands.add(f"{cur_module}.{io_cname}")
                        is_dao_get = (
                            isinstance(node.func, ast.Attribute)
                            and io_short == "get"
                            and bool(
                                re.search(
                                    r"(?:^|[._])(?:repo|db|dao|store|service|model)s?\b",
                                    io_cname or "",
                                    re.I,
                                )
                            )
                        )
                        is_builtin_call = (
                            isinstance(node.func, ast.Name)
                            and node.func.id in _PY_BUILTIN_NAMES
                            and node.func.id not in aliases
                            and node.func.id not in local_defs
                        )
                        if (
                            not is_builtin_call
                            and (
                                (cands & repo_io_helpers)
                                or (
                                    isinstance(node.func, ast.Attribute)
                                    and io_short in repo_io_helpers
                                )
                            )
                            and (
                                isinstance(node.func, ast.Name)
                                or is_dao_get
                                or (
                                    isinstance(node.func, ast.Attribute)
                                    and io_short not in _PY_STDLIB_CONTAINER_METHODS
                                )
                            )
                        ):
                            findings.append(
                                Finding(
                                    "BE_N_PLUS_ONE_LOOP_IO",
                                    "error",
                                    rel_str,
                                    node.lineno,
                                    messages.get(
                                        "BE_N_PLUS_ONE_LOOP_IO", "N+1 I/O helper inside loop"
                                    ),
                                    f"{io_cname} inside loop (cross-function I/O)",
                                )
                            )
                    if is_http and not is_test:
                        has_to, has_kwargs, explicit_none = _has_non_none_timeout(node)
                        has_pos_to = (
                            http_label.endswith("urlopen")
                            and len(node.args) >= 3
                            and not (
                                isinstance(node.args[2], ast.Constant)
                                and node.args[2].value is None
                            )
                        )
                        if explicit_none:
                            findings.append(
                                Finding(
                                    "BE_HTTP_MISSING_TIMEOUT",
                                    "error",
                                    rel_str,
                                    node.lineno,
                                    messages["BE_HTTP_MISSING_TIMEOUT"],
                                    f"{http_label}(..., timeout=None) disables timeout",
                                )
                            )
                        elif not client_has_to and not has_to and not has_pos_to:
                            if dyn_transport:
                                unknowns.append(
                                    UnknownItem(
                                        "BE_HTTP_DYNAMIC_TRANSPORT",
                                        rel_str,
                                        node.lineno,
                                        f"{http_label}(...) dynamic transport= not static",
                                    )
                                )
                            elif has_kwargs:
                                unknowns.append(
                                    UnknownItem(
                                        "BE_HTTP_DYNAMIC_KWARGS",
                                        rel_str,
                                        node.lineno,
                                        f"{http_label}(**kwargs) timeout not statically resolvable",
                                    )
                                )
                            else:
                                findings.append(
                                    Finding(
                                        "BE_HTTP_MISSING_TIMEOUT",
                                        "error",
                                        rel_str,
                                        node.lineno,
                                        messages["BE_HTTP_MISSING_TIMEOUT"],
                                        f"{http_label}(...) missing non-None timeout=",
                                    )
                                )
                        elif client_has_to and has_kwargs and not has_to:
                            unknowns.append(
                                UnknownItem(
                                    "BE_HTTP_DYNAMIC_KWARGS",
                                    rel_str,
                                    node.lineno,
                                    f"{http_label}(**kwargs) may override client timeout",
                                )
                            )

                    dotted = _resolve_dotted(node.func, aliases)
                    if dotted is None:
                        continue

                    # 2. Shell execution: subprocess(..., shell=True), os.system, asyncio shell
                    if dotted in {"os.system", "os.popen", "asyncio.create_subprocess_shell"}:
                        findings.append(
                            Finding(
                                "BE_SUBPROCESS_SHELL_TRUE",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_SUBPROCESS_SHELL_TRUE"],
                                f"{dotted}(...)",
                            )
                        )
                    elif dotted in {"subprocess.getoutput", "subprocess.getstatusoutput"}:
                        findings.append(
                            Finding(
                                "BE_SUBPROCESS_SHELL_TRUE",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_SUBPROCESS_SHELL_TRUE"],
                                f"{dotted}(...)",
                            )
                        )
                    elif (
                        dotted.startswith("subprocess.")
                        and dotted.split(".")[-1] in SUBPROCESS_FUNCS
                    ):
                        shell_kw = next((kw for kw in node.keywords if kw.arg == "shell"), None)
                        has_kwargs = any(kw.arg is None for kw in node.keywords)
                        if shell_kw is not None:
                            val = shell_kw.value
                            is_true = (isinstance(val, ast.Constant) and val.value is True) or (
                                isinstance(val, ast.Name) and bool_vars.get(val.id) is True
                            )
                            is_false = (
                                isinstance(val, ast.Constant) and val.value in (False, None, 0)
                            ) or (isinstance(val, ast.Name) and bool_vars.get(val.id) is False)
                            if is_true:
                                findings.append(
                                    Finding(
                                        "BE_SUBPROCESS_SHELL_TRUE",
                                        "error",
                                        rel_str,
                                        node.lineno,
                                        messages["BE_SUBPROCESS_SHELL_TRUE"],
                                        f"{dotted}(..., shell=True)",
                                    )
                                )
                            elif not is_false:
                                unknowns.append(
                                    UnknownItem(
                                        "BE_SUBPROCESS_DYNAMIC_SHELL",
                                        rel_str,
                                        node.lineno,
                                        f"{dotted}(..., shell=<dynamic>)",
                                    )
                                )
                        if (
                            dotted.split(".")[-1] != "Popen"
                            and not has_kwargs
                            and not any(kw.arg == "timeout" for kw in node.keywords)
                            and re.search(
                                r"\b(?:ffmpeg|ffprobe|gs|soffice|pdftoppm|convert|curl|wget|playwright|chromium|tar|unzip|zip)\b",
                                ast.unparse(node),
                                re.I,
                            )
                        ):
                            findings.append(
                                Finding(
                                    "BE_SUBPROCESS_NO_TIMEOUT",
                                    "error",
                                    rel_str,
                                    node.lineno,
                                    messages["BE_SUBPROCESS_NO_TIMEOUT"],
                                    f"{dotted}(...) missing timeout",
                                )
                            )
                        elif has_kwargs:
                            unknowns.append(
                                UnknownItem(
                                    "BE_SUBPROCESS_DYNAMIC_SHELL",
                                    rel_str,
                                    node.lineno,
                                    f"{dotted}(..., **kwargs) shell flag not statically resolvable",
                                )
                            )

                    # 3. Secret env fallback: os.getenv / os.environ.get
                    if dotted in {"os.getenv", "os.environ.get"}:
                        arg0: ast.expr | None = node.args[0] if node.args else None
                        default_node: ast.expr | None = (
                            node.args[1] if len(node.args) >= 2 else None
                        )
                        for kw in node.keywords:
                            if kw.arg == "key" and arg0 is None:
                                arg0 = kw.value
                            elif kw.arg == "default" and default_node is None:
                                default_node = kw.value
                    if (
                        dotted in {"os.getenv", "os.environ.get"}
                        and arg0 is not None
                        and not is_test
                    ):
                        if default_node is not None:
                            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                                if SECRET_KEY_RE.search(arg0.value):
                                    if isinstance(default_node, ast.Constant):
                                        if (
                                            isinstance(default_node.value, str)
                                            and default_node.value != ""
                                        ):
                                            findings.append(
                                                Finding(
                                                    "BE_HARDCODED_SECRET_FALLBACK",
                                                    "error",
                                                    rel_str,
                                                    node.lineno,
                                                    messages["BE_HARDCODED_SECRET_FALLBACK"],
                                                    f"{dotted}({arg0.value!r}, "
                                                    "<non-empty literal>)",
                                                )
                                            )
                                    else:
                                        unknowns.append(
                                            UnknownItem(
                                                "BE_SECRET_DYNAMIC_FALLBACK",
                                                rel_str,
                                                node.lineno,
                                                f"{dotted}({arg0.value!r}, <dynamic default>)",
                                            )
                                        )
                            else:
                                unknowns.append(
                                    UnknownItem(
                                        "BE_SECRET_DYNAMIC_KEY",
                                        rel_str,
                                        node.lineno,
                                        f"{dotted}(<dynamic key>, <default>)",
                                    )
                                )

                elif isinstance(node, (ast.With, ast.AsyncWith)):
                    for w_it in node.items:
                        if isinstance(w_it.context_expr, ast.Call) and _resolve_dotted(
                            w_it.context_expr.func, aliases
                        ) in {"contextlib.suppress", "suppress"}:
                            if not w_it.context_expr.args or any(
                                _is_broad_exception(a, aliases) for a in w_it.context_expr.args
                            ):
                                findings.append(
                                    Finding(
                                        "BE_BARE_OR_SILENT_EXCEPT",
                                        "error",
                                        rel_str,
                                        node.lineno,
                                        messages["BE_BARE_OR_SILENT_EXCEPT"],
                                        "contextlib.suppress broad/empty exception",
                                    )
                                )
                elif isinstance(node, ast.Match) and not is_test:
                    hit = _check_test_expr(node.subject, aliases, test_env_vars)
                    if hit:
                        findings.append(
                            Finding(
                                "BE_PROD_TEST_MODE_BRANCH",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_PROD_TEST_MODE_BRANCH"],
                                f"env={hit}",
                            )
                        )
                elif isinstance(node, (ast.If, ast.IfExp, ast.While)) and not is_test:
                    hit = _check_test_expr(node.test, aliases, test_env_vars)
                    if hit:
                        findings.append(
                            Finding(
                                "BE_PROD_TEST_MODE_BRANCH",
                                "error",
                                rel_str,
                                node.lineno,
                                messages["BE_PROD_TEST_MODE_BRANCH"],
                                f"env={hit}",
                            )
                        )

    _walk_scope_stmts(tree.body, mod_binds, False)
    if not is_test:
        findings.extend(_scan_py_readability_warnings(tree, rel_str, messages))
        findings.extend(_scan_py_commented_dead_code(source, rel_str, messages))
    return findings, unknowns


_CONTROL_FLOW_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.Match,
)


def _max_control_nesting(stmts: list[ast.stmt], depth: int = 0) -> int:
    peak = depth
    for st in stmts:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(st, _CONTROL_FLOW_NODES):
            inner_depth = depth + 1
            peak = max(peak, inner_depth)
            for child_attr in ("body", "finalbody"):
                child_list = getattr(st, child_attr, None)
                if isinstance(child_list, list):
                    peak = max(peak, _max_control_nesting(child_list, inner_depth))
            if isinstance(st, ast.If) and st.orelse:
                is_elif = (
                    len(st.orelse) == 1
                    and isinstance(st.orelse[0], ast.If)
                    and st.orelse[0].col_offset == st.col_offset
                )
                peak = max(peak, _max_control_nesting(st.orelse, depth if is_elif else inner_depth))
            elif hasattr(st, "orelse") and isinstance(st.orelse, list) and st.orelse:
                peak = max(peak, _max_control_nesting(st.orelse, inner_depth))
            if isinstance(st, ast.Try):
                for h in st.handlers:
                    peak = max(peak, _max_control_nesting(h.body, inner_depth))
            elif isinstance(st, ast.Match):
                for case in st.cases:
                    peak = max(peak, _max_control_nesting(case.body, inner_depth))
    return peak


def _scan_py_readability_warnings(
    tree: ast.Module, rel_str: str, messages: dict[str, str]
) -> list[Finding]:
    warnings: list[Finding] = []
    msg = messages.get(
        "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
        "Function exceeds readability budget; simplify nesting or extract cohesive helpers",
    )
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        span = (node.end_lineno or node.lineno) - node.lineno + 1
        nesting = _max_control_nesting(node.body)
        params = [
            a.arg
            for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
            if a.arg not in {"self", "cls"}
        ]
        reasons: list[str] = []
        if span > 80:
            reasons.append(f"{span} lines > 80")
        if nesting > 4:
            reasons.append(f"nesting {nesting} > 4")
        if len(params) > 6:
            reasons.append(f"{len(params)} params > 6")
        if reasons:
            warnings.append(
                Finding(
                    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                    "warning",
                    rel_str,
                    node.lineno,
                    msg,
                    f"{node.name}(): {', '.join(reasons)}",
                )
            )
    return warnings


_COMMENTED_CODE_RE = re.compile(
    r"^\s*(?:(?:async\s+)?def\s+\w+\s*\(|class\s+\w+.*:|return\b|if\s+.+:|elif\s+.+:|"
    r"else\s*:|for\s+.+\bin\b.+:|while\s+.+:|try\s*:|except\b.*:|from\s+\S+\s+import\b|"
    r"import\s+[A-Za-z_]\w*|[A-Za-z_]\w*\s*=\s*[^=\n]+|"
    r"[A-Za-z_]\w*(?:\.\w+)*\([^)]*\)\s*$)"
)


def _scan_py_commented_dead_code(
    source: str, rel_str: str, messages: dict[str, str]
) -> list[Finding]:
    warnings: list[Finding] = []
    msg = messages.get(
        "BE_COMMENTED_DEAD_CODE",
        "Remove commented-out dead code blocks; rely on git history instead",
    )
    run_start = 0
    run_len = 0

    def _flush() -> None:
        if run_len >= 5:
            warnings.append(
                Finding(
                    "BE_COMMENTED_DEAD_CODE",
                    "warning",
                    rel_str,
                    run_start,
                    msg,
                    f"{run_len} consecutive commented-out code lines",
                )
            )

    for idx, raw_ln in enumerate(source.splitlines(), start=1):
        stripped = raw_ln.lstrip()
        if stripped.startswith("#"):
            body = stripped[1:]
            if "http://" not in body and "https://" not in body and _COMMENTED_CODE_RE.match(body):
                if run_len == 0:
                    run_start = idx
                run_len += 1
                continue
        _flush()
        run_start = 0
        run_len = 0
    _flush()
    return warnings


def _norm_rel_prefix(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.strip("/")


def _is_excluded_py(rel: Path, excludes: list[str]) -> bool:
    norm = _norm_rel_prefix(rel.as_posix())
    return any(norm == pref or norm.startswith(pref + "/") for pref in excludes)





def _collect_backend_files(
    target: Path, exclude_paths: list[str] | tuple[str, ...] = ()
) -> list[tuple[Path, Path]]:
    excludes = [_norm_rel_prefix(p) for p in exclude_paths if p and p.strip()]
    if target.is_file():
        ext = target.suffix.lower()
        if ext in {".py", ".go", ".rs", ".java"} or (
            ext in JS_TS_EXTENSIONS and not target.name.endswith(".d.ts")
        ):
            return [(target, Path(target.name))]
        return []
    files: list[tuple[Path, Path]] = []
    for p in gate_common.walk_files_pruned(target, SKIP_DIRS):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in {".py", ".go", ".rs", ".java"} and (
            ext not in JS_TS_EXTENSIONS or p.name.endswith(".d.ts")
        ):
            continue
        rel = p.relative_to(target)
        if _is_excluded_py(rel, excludes) or gate_common.is_non_prod_path(rel):
            continue
        files.append((p, rel))
    return files


def _scan_backend_worker(
    args: tuple[str, str, dict[str, str], bool, bool, frozenset[str], str],
) -> tuple[list[Finding], list[UnknownItem]]:
    p_str, rel_path, messages, root_is_test_dir, is_gen, repo_io_helpers, cur_mod = args
    py_path = Path(p_str)
    ext = py_path.suffix.lower()
    if ext == ".py":
        f_list, u_list = _scan_python_file(
            py_path,
            rel_path,
            messages,
            root_is_test_dir,
            repo_io_helpers=repo_io_helpers,
            cur_module=cur_mod,
        )
    elif ext == ".go":
        f_list, u_list = _scan_go_file(
            py_path,
            rel_path,
            messages,
            root_is_test_dir,
            repo_io_helpers=repo_io_helpers,
            cur_module=cur_mod,
        )
    elif ext == ".rs":
        f_list, u_list = _scan_rust_file(
            py_path,
            rel_path,
            messages,
            root_is_test_dir,
            repo_io_helpers=repo_io_helpers,
            cur_module=cur_mod,
        )
    elif ext == ".java":
        f_list, u_list = _scan_java_file(
            py_path,
            rel_path,
            messages,
            root_is_test_dir,
            repo_io_helpers=repo_io_helpers,
            cur_module=cur_mod,
        )
    else:
        f_list, u_list = _scan_js_ts_file(
            py_path,
            rel_path,
            messages,
            root_is_test_dir,
            repo_io_helpers=repo_io_helpers,
            cur_module=cur_mod,
        )
    if is_gen:
        f_list = [
            Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail) for f in f_list
        ]
    return f_list, u_list


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    baseline_path: Path | None = None,
    no_suppress: bool = False,
    pre_index: repo_index.RepoIndex | None = None,
) -> GateReport:
    target = target.resolve()
    locale = load_locale(lang, locales_dir=locales_dir)
    messages: dict[str, str] = locale["messages"]
    if not target.exists():
        return GateReport(
            status="ERROR",
            passed=False,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem(
                    "BE_TARGET_NOT_FOUND",
                    target.as_posix(),
                    0,
                    messages.get("BE_TARGET_NOT_FOUND", "target path not found"),
                )
            ],
        )

    py_files = _collect_backend_files(target, exclude_paths=exclude_paths)
    if not py_files:
        return GateReport(
            status="UNKNOWN",
            passed=None,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem(
                    "BE_NO_SCANNED_FILES",
                    target.as_posix(),
                    0,
                    messages.get("BE_NO_SCANNED_FILES", "no backend source files"),
                )
            ],
        )

    py_abs = [
        p
        for p, _ in py_files
        if p.suffix.lower() in {".py", ".go", ".rs", ".java", *JS_TS_EXTENSIONS}
    ]
    idx_root = target
    only_idx = None
    if target.is_file():
        for par in list(target.parents)[:5]:
            if (par / ".git").exists():
                idx_root = par
                break
        else:
            idx_root = target.parent
    if pre_index is not None:
        idx_obj = pre_index
        idx_root = Path(pre_index.root)
    elif py_abs:
        idx_obj = repo_index.build_repo_index(idx_root, only_files=only_idx)
    else:
        idx_obj = None
    if idx_obj is not None:
        io_by_lang: dict[str, frozenset[str]] = {
            lg: idx_obj.io_helpers_for_lang(lg) for lg in ("python", "js_ts", "go", "rust", "java")
        }
    else:
        io_by_lang = {}
    all_findings: list[Finding] = []
    all_unknowns: list[UnknownItem] = []
    root_is_test_dir = target.is_dir() and target.name.lower() in {"tests", "test", "__tests__"}
    is_dir_target = not target.is_file()
    be_dir = Path(__file__).resolve().parent
    code_fp = gate_common.gate_code_fingerprint(
        (
            Path(__file__).resolve(),
            be_dir / "be_constants.py",
            be_dir / "be_lang_scanners.py",
            Path(gate_common.__file__).resolve(),
        )
    )
    result_cache = gate_common.GateResultCache(
        "be_gate", target, code_fp, enabled=is_dir_target
    )
    locale_digest = gate_common.stable_context_digest(
        [lang, str(locales_dir) if locales_dir is not None else ""]
    )
    io_digest_by_lang = {
        lg: gate_common.stable_context_digest(sorted(vals))
        for lg, vals in io_by_lang.items()
    }
    results_by_rel: dict[str, tuple[list[Finding], list[UnknownItem]]] = {}
    missed: list[tuple[Path, str, str, tuple[Any, ...]]] = []
    active_rels: set[str] = set()
    for py_path, rel_path in py_files:
        rel_key = rel_path.as_posix() if isinstance(rel_path, Path) else str(rel_path)
        active_rels.add(rel_key)
        is_gen = is_dir_target and gate_common.is_generated_file(py_path)
        file_lang = repo_index.lang_for_path(py_path)
        cur_mod = repo_index.rel_to_module(
            py_path.relative_to(idx_root).as_posix()
            if py_path.is_relative_to(idx_root)
            else rel_key
        )
        ctx_digest = gate_common.stable_context_digest(
            [
                locale_digest,
                root_is_test_dir,
                is_gen,
                file_lang,
                cur_mod,
                io_digest_by_lang.get(file_lang, ""),
            ]
        )
        hit = result_cache.get(rel_key, py_path, ctx_digest, Finding, UnknownItem)
        if hit is not None:
            results_by_rel[rel_key] = hit
            continue
        task = (
            str(py_path),
            rel_path,
            messages,
            root_is_test_dir,
            is_gen,
            io_by_lang.get(file_lang, frozenset()),
            cur_mod,
        )
        missed.append((py_path, rel_key, ctx_digest, task))

    mp_min = 1200 if os.name == "nt" else 200
    use_mp = (
        is_dir_target
        and len(missed) >= mp_min
        and os.environ.get("DEV_SKILLS_NO_MP") != "1"
    )
    mp_done = False
    if use_mp:
        try:
            max_workers = min(8, max(2, os.cpu_count() or 2))
            tasks = [item[3] for item in missed]
            with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as pool:
                for (py_path, rel_key, ctx_digest, _), (f_list, u_list) in zip(
                    missed, pool.map(_scan_backend_worker, tasks, chunksize=32), strict=True
                ):
                    results_by_rel[rel_key] = (f_list, u_list)
                    result_cache.put(rel_key, py_path, ctx_digest, f_list, u_list)
            mp_done = True
        except (OSError, RuntimeError):
            for _, rel_key, _, _ in missed:
                results_by_rel.pop(rel_key, None)
    if not mp_done:
        for py_path, rel_key, ctx_digest, task in missed:
            f_list, u_list = _scan_backend_worker(task)
            results_by_rel[rel_key] = (f_list, u_list)
            result_cache.put(rel_key, py_path, ctx_digest, f_list, u_list)

    for _, rel_path in py_files:
        rel_key = rel_path.as_posix() if isinstance(rel_path, Path) else str(rel_path)
        f_list, u_list = results_by_rel.get(rel_key, ([], []))
        all_findings.extend(f_list)
        all_unknowns.extend(u_list)

    if is_dir_target:
        result_cache.prune(active_rels)
        result_cache.save()

    all_findings, _ = gate_common.filter_suppressed_findings(
        all_findings, target, is_single_file=target.is_file(), no_suppress=no_suppress
    )
    if baseline_path is not None:
        all_findings, _ = gate_common.filter_baseline(
            all_findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    all_warnings = [f for f in all_findings if f.severity == "warning"]
    all_errors = [f for f in all_findings if f.severity != "warning"]
    all_errors.sort(key=lambda x: (x.file, x.line, x.rule_id))
    all_warnings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    all_unknowns.sort(key=lambda x: (x.file, x.line, x.code))
    all_findings = all_errors
    if all_findings:
        status = "FAIL"
    elif all_unknowns:
        status = "UNKNOWN"
    else:
        status = "PASS"
    return GateReport(
        status=status,
        passed=(True if status == "PASS" else (None if status == "UNKNOWN" else False)),
        scanned_files=len(py_files),
        findings=all_findings,
        unknowns=all_unknowns,
        warnings=all_warnings,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="be_gate",
        description="Zero-dependency AST static quality gate for Python backends.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="Scan Python backend files for structural/safety defects.")
    chk.add_argument("target", nargs="?", default=".", help="File or directory to scan.")
    chk.add_argument("--lang", default="zh-CN", help="Locale pack name in locales/.")
    chk.add_argument(
        "--strict-unknown",
        action="store_true",
        help="Exit non-zero when status is UNKNOWN.",
    )
    chk.add_argument(
        "--format", choices=["text", "json", "sarif"], default="text", help="Output format."
    )
    chk.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Repeatable relative path prefix to exclude (e.g. vendor).",
    )
    chk.add_argument("--no-suppress", action="store_true", help="Ignore gate-ignore comments.")
    chk.add_argument("--baseline", type=Path, default=None, help="Baseline JSON to suppress.")
    chk.add_argument(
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
        bad = base / "bad.py"
        bad.write_text("import requests\nrequests.get('https://x.test')\n", encoding="utf-8")
        good = base / "good.py"
        good.write_text(
            "import requests\nrequests.get('https://x.test', timeout=5)\n", encoding="utf-8"
        )
        r_bad = check_path_report(bad, lang=lang)
        r_good = check_path_report(good, lang=lang)
        r_miss = check_path_report(base / "missing.py", lang=lang)
        ok = r_bad.status == "FAIL" and r_good.status == "PASS" and r_miss.status == "ERROR"
        print("[PASS] be_gate self-test OK" if ok else "[FAIL] be_gate self-test failed")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    if args.command == "check":
        try:
            report = check_path_report(
                Path(args.target),
                lang=args.lang,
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
                    print(f"[ERROR] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
                return 2
            if report.status == "UNKNOWN" and args.strict_unknown:
                for u in report.unknowns:
                    print(f"[UNKNOWN] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
                return 1
            written = gate_common.write_baseline(
                args.write_baseline, report.findings, root_id=Path(args.target).resolve().name
            )
            print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
            return 0

        if report.status == "UNKNOWN":
            effective_pass: bool | None = False if args.strict_unknown else None
        else:
            effective_pass = report.passed
        payload = {
            "status": report.status,
            "passed": effective_pass,
            "scanned_files": report.scanned_files,
            "count": len(report.findings),
            "warning_count": len(report.warnings),
            "unknown_count": len(report.unknowns),
            "findings": [asdict(f) for f in report.findings],
            "unknowns": [asdict(u) for u in report.unknowns],
            "warnings": [asdict(w) for w in report.warnings],
        }
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        elif args.format == "sarif":
            sarif = gate_common.findings_to_sarif(
                report.findings, tool_name="dev-skills-be", status=report.status
            )
            print(json.dumps(sarif, ensure_ascii=False, indent=2))
        else:
            if report.status == "PASS":
                print(f"[PASS] backend gate clean ({args.lang}, {report.scanned_files} file(s))")
            else:
                for f in report.findings:
                    print(f"[FAIL] {f.rule_id} {f.file}:{f.line} - {f.message} ({f.detail})")
                for u in report.unknowns:
                    tag = "ERROR" if report.status == "ERROR" else "UNKNOWN"
                    print(f"[{tag}] {u.code} {u.file}:{u.line} - {u.detail}")
                if report.findings:
                    print(f"Total findings: {len(report.findings)}")
        if report.status == "ERROR":
            return 2
        if report.status == "FAIL":
            return 1
        if report.status == "UNKNOWN" and args.strict_unknown:
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
