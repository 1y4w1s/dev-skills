from __future__ import annotations

import argparse
import ast
import builtins as _py_builtins
import concurrent.futures
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import gate_common
import repo_index

BE_RULE_IDS = (
    "BE_BARE_OR_SILENT_EXCEPT",
    "BE_HTTP_MISSING_TIMEOUT",
    "BE_SUBPROCESS_SHELL_TRUE",
    "BE_HARDCODED_SECRET_FALLBACK",
    "BE_MUTABLE_DEFAULT_ARG",
    "BE_PROD_TEST_MODE_BRANCH",
    "BE_N_PLUS_ONE_LOOP_IO",
    "BE_UNCLOSED_RESOURCE_OR_LEAK",
    "BE_FOREACH_ASYNC",
    "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
    "BE_RUST_UNWRAP_IN_PROD",
    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
    "BE_COMMENTED_DEAD_CODE",
    "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
    "BE_PROD_LOCALHOST_OR_LOOPBACK",
    "BE_SILENT_EXCEPTION_FALLBACK",
    "BE_AUTH_DEV_BYPASS",
    "BE_JSONB_STRINGIFY_EQUALITY",
    "BE_BATCH_UNISOLATED_LOOP",
    "BE_RAW_ERROR_LEAK",
    "BE_QUOTA_ERROR_CONFLATION",
    "BE_SUBPROCESS_NO_TIMEOUT",
)

HTTP_VERBS = {
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
    "options",
    "request",
    "stream",
    "send",
    "urlopen",
}
HTTP_CLIENT_CTORS = {
    "requests.Session",
    "requests.sessions.Session",
    "httpx.Client",
    "httpx.AsyncClient",
    "httpx._client.Client",
    "httpx._client.AsyncClient",
}
SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output"}
SECRET_KEY_RE = re.compile(
    r"(?:^|_)(?:SECRET|TOKEN|PASSWORD|PASSWD|PASS|API_KEY|PRIVATE_KEY|CREDENTIAL)(?:$|_)",
    re.IGNORECASE,
)
TEST_ENV_RE = re.compile(
    r"^(?:TESTING|TEST_MODE|IS_TEST|PYTEST_CURRENT_TEST)$",
    re.IGNORECASE,
)
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    "dist",
    "build",
    ".mypy_cache",
    "docs_src",
    "vendor",
    "third_party",
    "manual-testing-sandbox",
}
INPROCESS_TRANSPORT_SUFFIXES = (".ASGITransport", ".WSGITransport", ".MockTransport")
UNLISTED_HTTP_CLIENT_CTORS = {
    "aiohttp.ClientSession",
    "urllib3.PoolManager",
    "urllib3.HTTPConnectionPool",
    "urllib3.HTTPSConnectionPool",
    "http.client.HTTPConnection",
    "http.client.HTTPSConnection",
}


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str


@dataclass(frozen=True)
class UnknownItem:
    code: str
    file: str
    line: int
    detail: str


@dataclass(frozen=True)
class GateReport:
    status: str
    passed: bool | None
    scanned_files: int
    findings: list[Finding]
    unknowns: list[UnknownItem]
    warnings: list[Finding] = field(default_factory=list)


def load_locale(lang: str, locales_dir: Path | None = None) -> dict[str, Any]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    return json.loads(target.read_text(encoding="utf-8"))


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


def _read_be_source(
    path: Path, rel_str: str, messages: dict[str, str]
) -> tuple[str | None, UnknownItem | None]:
    text, err = gate_common.read_source_safely(path)
    if text is not None:
        return text, None
    if err and err.startswith("file_too_large:"):
        return None, UnknownItem("BE_FILE_TOO_LARGE", rel_str, 1, err)
    return None, UnknownItem(
        "BE_DECODE_ERROR",
        rel_str,
        1,
        messages.get("BE_DECODE_ERROR", (err or "decode error")[:120]),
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


JS_TS_EXTENSIONS = {".ts", ".js", ".mjs", ".cjs", ".mts", ".cts"}
JS_FETCH_RE = re.compile(r"(?<![.\w$])fetch(?:\s*\?.|\s*\.\s*call)?\s*\(")
JS_SILENT_CATCH_RE = re.compile(
    r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*(?:return(?:\s+(?:null|undefined))?\s*;?\s*)?\}"
)


def _is_js_test_file(rel_path: Path, root_is_test_dir: bool = False) -> bool:
    if root_is_test_dir:
        return True
    parts = {part.lower() for part in rel_path.parts[:-1]}
    test_dirs = {
        "tests",
        "test",
        "__tests__",
        "__mocks__",
        "playwright",
        "cypress",
        "e2e",
        "fixtures",
    }
    if parts & test_dirs:
        return True
    name = rel_path.name.lower()
    if "/public/libs/" in f"/{rel_path.as_posix().lower()}":
        return True
    return (
        ".test." in name
        or ".spec." in name
        or ".mock." in name
        or ".mocks." in name
        or name.endswith((".min.js", ".min.mjs", ".bundle.js", ".iife.js"))
    )


def _strip_js_comments_keep_lines(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    in_str: str | None = None
    while i < n:
        ch = text[i]
        if in_str is not None:
            if ch == "\\" and i + 1 < n:
                out.append("\n" if text[i + 1] == "\n" else "  ")
                i += 2
                continue
            if ch == in_str:
                in_str = None
                out.append(ch)
            else:
                out.append("\n" if ch == "\n" else " ")
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] not in ("/", "*"):
            tail = "".join(out).rstrip()
            is_regex_start = (
                not tail
                or tail[-1] in "=(,[{:;!?&|~^+"
                or tail.endswith("=>")
                or bool(
                    re.search(
                        r"\b(?:return|case|typeof|in|of|throw|yield|await|delete|void|else)$",
                        tail,
                    )
                )
            )
            if is_regex_start:
                out.append(ch)
                i += 1
                in_cc = False
                while i < n and text[i] != "\n":
                    rc = text[i]
                    if rc == "\\" and i + 1 < n and text[i + 1] != "\n":
                        out.append("  ")
                        i += 2
                        continue
                    if rc == "[":
                        in_cc = True
                    elif rc == "]":
                        in_cc = False
                    elif rc == "/" and not in_cc:
                        out.append(rc)
                        i += 1
                        break
                    out.append(" ")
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


def _has_valid_fetch_signal(call_body: str, pre_ctx: str = "") -> bool:
    inner = call_body[1:-1] if len(call_body) >= 2 else ""
    args: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in inner:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            args.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    if buf:
        args.append("".join(buf).strip())
    if len(args) < 2:
        return False
    opts = args[1]
    if not opts.startswith("{"):
        return bool(re.search(r"\b(?:signal|timeout)\b|AbortSignal\.timeout", opts))
    top_chars: list[str] = []
    brace_depth = 0
    for ch in opts:
        if ch == "{":
            brace_depth += 1
            if brace_depth == 1:
                continue
        elif ch == "}":
            if brace_depth == 1:
                brace_depth = 0
                break
            brace_depth = max(0, brace_depth - 1)
        if brace_depth == 1:
            top_chars.append(ch)
    top_opts = "".join(top_chars)
    m = re.search(r"\b(?:signal|timeout)\b(?:\s*:\s*([^,}]+))?", top_opts)
    if not m:
        if pre_ctx:
            for spread_var in re.findall(r"\.\.\.\s*([A-Za-z_$][\w$]*)", top_opts):
                v = re.escape(spread_var)
                if re.search(
                    rf"\b(?:const|let|var)\s+{v}\b[\s\S]{{0,600}}\b(?:signal|timeout)\s*:",
                    pre_ctx,
                ) or re.search(rf"\b{v}\.(?:signal|timeout)\s*=", pre_ctx):
                    return True
        return False
    val = (m.group(1) or "").strip()
    if not m.group(1):
        return True
    val = re.sub(r"\s+as\s+[A-Za-z0-9_$.<>|&\s]+$", "", val).strip()
    while len(val) >= 2 and val.startswith("(") and val.endswith(")"):
        val = val[1:-1].strip()
    val = re.sub(r"\s+as\s+[A-Za-z0-9_$.<>|&\s]+$", "", val).strip()
    return val not in ("", "null", "undefined", "void 0")


def _scan_js_ts_file(
    js_path: Path,
    rel_path: Path,
    messages: dict[str, str],
    root_is_test_dir: bool = False,
    repo_io_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    rel_str = rel_path.as_posix()
    raw, read_unk = _read_be_source(js_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    cleaned = _strip_js_comments_keep_lines(raw)
    findings: list[Finding] = []
    if _is_js_test_file(rel_path, root_is_test_dir):
        return findings, []

    js_fetch_aliases = re.findall(
        r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*fetch\b", cleaned
    )
    alias_pat = (
        rf"({chr(124).join(re.escape(a) for a in js_fetch_aliases)})\s*\("
        if js_fetch_aliases
        else None
    )
    js_http_pat = re.compile(
        r"(?<![.\w$])(?:fetch(?:\s*\?.|\s*\.\s*call)?|got"
        r"|axios\.(?:get|post|put|patch|delete|request)|undici\.request)\s*\("
    )
    for m in js_http_pat.finditer(cleaned):
        start = m.end() - 1
        depth = 0
        end = start
        while end < len(cleaned):
            ch = cleaned[end]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            end += 1
        call_body = cleaned[start : end + 1]
        pre_ctx = cleaned[max(0, m.start() - 2500) : m.start()]
        if not _has_valid_fetch_signal(call_body, pre_ctx):
            line_no = cleaned[: m.start()].count("\n") + 1
            findings.append(
                Finding(
                    "BE_HTTP_MISSING_TIMEOUT",
                    "error",
                    rel_str,
                    line_no,
                    messages["BE_HTTP_MISSING_TIMEOUT"],
                    "fetch() missing signal / AbortSignal.timeout",
                )
            )
    silent_fallback_lines: set[int] = set()
    for m_catch in re.finditer(
        r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*return\s+(?:\[\]|\{\}|null|0|false|''|\"\")\s*;?\s*\}",
        cleaned,
    ):
        c_line = cleaned[: m_catch.start()].count("\n") + 1
        silent_fallback_lines.add(c_line)
        findings.append(
            Finding(
                "BE_SILENT_EXCEPTION_FALLBACK",
                "error",
                rel_str,
                c_line,
                messages["BE_SILENT_EXCEPTION_FALLBACK"],
                "catch returns silent constant fallback",
            )
        )
    _js_cleanup_call_re = re.compile(
        r"\.(?:close|aclose|destroy|kill|end|stop|unlink|rm|rmSync|cleanup|release|dispose|disconnect|abort)\s*\([^)]*\)\s*$"
    )
    _js_cleanup_try_re = re.compile(
        r"\btry\s*\{[^}]{0,160}\.(?:close|aclose|destroy|kill|end|stop|unlink|rm|rmSync|cleanup|release|dispose|disconnect|abort)\s*\([^}]*\}\s*$"
    )
    for m in JS_SILENT_CATCH_RE.finditer(cleaned):
        line_no = cleaned[: m.start()].count("\n") + 1
        if line_no in silent_fallback_lines:
            continue
        pre_ctx = cleaned[max(0, m.start() - 220) : m.start()]
        if re.search(r"\bfinally\s*\{[^}]*$", pre_ctx) or _js_cleanup_try_re.search(pre_ctx):
            continue
        findings.append(
            Finding(
                "BE_BARE_OR_SILENT_EXCEPT",
                "error",
                rel_str,
                line_no,
                messages["BE_BARE_OR_SILENT_EXCEPT"],
                "empty or silent catch block",
            )
        )
    if alias_pat:
        for m_al in re.finditer(alias_pat, cleaned):
            line_no = cleaned[: m_al.start()].count("\n") + 1
            findings.append(
                Finding(
                    "BE_HTTP_MISSING_TIMEOUT",
                    "error",
                    rel_str,
                    line_no,
                    messages["BE_HTTP_MISSING_TIMEOUT"],
                    "aliased fetch() missing signal / timeout",
                )
            )
    for m_ca in re.finditer(
        r"\.catch\s*\(\s*(?:\(\s*[A-Za-z_$]?[\w$]*\s*\)|[A-Za-z_$][\w$]*)\s*=>\s*(?:\{\}|null|undefined)\s*\)",
        cleaned,
    ):
        pre_ca = cleaned[max(0, m_ca.start() - 160) : m_ca.start()]
        if _js_cleanup_call_re.search(pre_ca) or re.search(r"\bfinally\s*\{[^}]*$", pre_ca):
            continue
        findings.append(
            Finding(
                "BE_BARE_OR_SILENT_EXCEPT",
                "error",
                rel_str,
                cleaned[: m_ca.start()].count("\n") + 1,
                messages["BE_BARE_OR_SILENT_EXCEPT"],
                "silent .catch() handler",
            )
        )
    for m_fe in re.finditer(r"\.forEach\s*\(\s*async\b", cleaned):
        findings.append(
            Finding(
                "BE_FOREACH_ASYNC",
                "error",
                rel_str,
                cleaned[: m_fe.start()].count("\n") + 1,
                messages.get("BE_FOREACH_ASYNC", "Avoid async callback in Array.forEach()"),
                "Array.forEach(async ...) does not await callbacks; use for..of or Promise.all",
            )
        )
    js_peak = _max_brace_nesting(cleaned)
    if js_peak > 6:
        findings.append(
            Finding(
                "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                "warning",
                rel_str,
                1,
                messages.get(
                    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                    "High nesting depth in JS/TS module; simplify control flow",
                ),
                f"max brace nesting {js_peak} > 6",
            )
        )
    js_imports = repo_index.resolve_js_imports(raw, rel_str) if repo_io_helpers else {}
    js_loop_re = re.compile(r"\b(?:for|while)\s*\([^)]*\)\s*\{")
    js_io_re = re.compile(
        r"\bawait\s+(?:fetch|axios\.\w+|got|undici\.request|(?:db|prisma|pool)\.\w+)\s*\("
    )
    for m_lp in js_loop_re.finditer(cleaned):
        if re.search(r"\b(?:retry|retries|backoff)\b", m_lp.group(0), re.I) or re.search(
            r"\bfor\s*\(\s*(?:let|var)\s+(?:attempt|attempts)\s*=",
            m_lp.group(0),
            re.I,
        ):
            continue
        b_start = m_lp.end() - 1
        depth = 0
        b_end = b_start
        while b_end < len(cleaned):
            ch = cleaned[b_end]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            b_end += 1
        loop_body = cleaned[b_start : b_end + 1]
        m_io = js_io_re.search(loop_body)
        is_seed = bool(re.search(r"(?:^|/)(?:setup|seed|migrate|migrations?)\.", rel_str, re.I))
        if m_io and not (is_seed and any(k in m_io.group(0) for k in ("db.", "prisma.", "pool."))):
            line_no = cleaned[: b_start + m_io.start()].count("\n") + 1
            findings.append(
                Finding(
                    "BE_N_PLUS_ONE_LOOP_IO",
                    "error",
                    rel_str,
                    line_no,
                    messages.get("BE_N_PLUS_ONE_LOOP_IO", "N+1 async I/O call inside loop"),
                    "sequential await I/O inside JS/TS loop",
                )
            )
        elif repo_io_helpers:
            for cm in re.finditer(r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)\s*\(", loop_body):
                cname = cm.group(1)
                head = cname.split(".")[0]
                cands: set[str] = {cname}
                if head in js_imports:
                    cands.add(js_imports[head] + cname[len(head) :])
                if cur_module and "." not in cname:
                    cands.add(f"{cur_module}.{cname}")
                if cands & repo_io_helpers:
                    line_no = cleaned[: b_start + cm.start()].count("\n") + 1
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            line_no,
                            messages.get("BE_N_PLUS_ONE_LOOP_IO", "N+1 I/O helper inside loop"),
                            f"cross-file N+1 call to '{cname}' inside JS/TS loop",
                        )
                    )
                    break
    for m_sh in re.finditer(
        r"(?:\bexecSync|\b(?:child_process|cp)\.exec)\s*\(|\bspawn(?:Sync)?\s*\([^{;]*shell\s*:\s*true",
        cleaned,
    ):
        findings.append(
            Finding(
                "BE_SUBPROCESS_SHELL_TRUE",
                "error",
                rel_str,
                cleaned[: m_sh.start()].count("\n") + 1,
                messages["BE_SUBPROCESS_SHELL_TRUE"],
                "JS child_process shell execution",
            )
        )
    for m_sec in re.finditer(
        r"process\.env\.([A-Za-z0-9_]+)\s*(?:\|\||\?\?)\s*[\x27\x22]([^\x27\x22]+)[\x27\x22]", raw
    ):
        if SECRET_KEY_RE.search(m_sec.group(1)):
            findings.append(
                Finding(
                    "BE_HARDCODED_SECRET_FALLBACK",
                    "error",
                    rel_str,
                    raw[: m_sec.start()].count("\n") + 1,
                    messages["BE_HARDCODED_SECRET_FALLBACK"],
                    f"process.env.{m_sec.group(1)} fallback",
                )
            )
    for m_tm in re.finditer(r"process\.env\.NODE_ENV\s*===?\s*[\x27\x22]test[\x27\x22]", raw):
        findings.append(
            Finding(
                "BE_PROD_TEST_MODE_BRANCH",
                "error",
                rel_str,
                raw[: m_tm.start()].count("\n") + 1,
                messages["BE_PROD_TEST_MODE_BRANCH"],
                "NODE_ENV === test branch",
            )
        )
    for m_imp in re.finditer(
        r"^\s*import\s+[^\n;]*\bfrom\s+[\x27\x22]([^\x27\x22]+)[\x27\x22]", raw, re.M
    ):
        mod = m_imp.group(1).lower()
        if re.search(r"(?:^|/)(?:mocks|__mocks__|fixtures|seeds)(?:/|$)|@faker-js/faker", mod):
            findings.append(
                Finding(
                    "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
                    "error",
                    rel_str,
                    raw[: m_imp.start()].count("\n") + 1,
                    messages["BE_PROD_MOCK_OR_FIXTURE_IMPORT"],
                    m_imp.group(1),
                )
            )
    for m_lh in re.finditer(
        r"(?:process\.env\.[A-Z0-9_]+\s*(?:\|\||\?\?)|redirect_uri\s*:)\s*"
        r"[\x27\x22](https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)[^\x27\x22]*)[\x27\x22]",
        raw,
    ):
        findings.append(
            Finding(
                "BE_PROD_LOCALHOST_OR_LOOPBACK",
                "error",
                rel_str,
                raw[: m_lh.start()].count("\n") + 1,
                messages["BE_PROD_LOCALHOST_OR_LOOPBACK"],
                m_lh.group(1)[:60],
            )
        )
    for m_tls in re.finditer(r"NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*[\x27\x22]?0\b", raw):
        findings.append(
            Finding(
                "BE_AUTH_DEV_BYPASS",
                "error",
                rel_str,
                raw[: m_tls.start()].count("\n") + 1,
                messages["BE_AUTH_DEV_BYPASS"],
                "NODE_TLS_REJECT_UNAUTHORIZED=0",
            )
        )
    for m_jb in re.finditer(
        r"JSON\.stringify\s*\([^)]+\)\s*(?:===|!==|==|!=)\s*JSON\.stringify\s*\([^)]+\)", cleaned
    ):
        findings.append(
            Finding(
                "BE_JSONB_STRINGIFY_EQUALITY",
                "error",
                rel_str,
                cleaned[: m_jb.start()].count("\n") + 1,
                messages["BE_JSONB_STRINGIFY_EQUALITY"],
                "JSON.stringify equality comparison",
            )
        )
    for m_sp in re.finditer(r"\b(?:execFile|execFileSync|spawnSync)\s*\(", cleaned):
        st = m_sp.end() - 1
        dp = 0
        en = st
        while en < len(cleaned):
            if cleaned[en] == "(":
                dp += 1
            elif cleaned[en] == ")":
                dp -= 1
                if dp == 0:
                    break
            en += 1
        if not re.search(r"\btimeout\s*:", cleaned[st : en + 1]):
            findings.append(
                Finding(
                    "BE_SUBPROCESS_NO_TIMEOUT",
                    "error",
                    rel_str,
                    cleaned[: m_sp.start()].count("\n") + 1,
                    messages["BE_SUBPROCESS_NO_TIMEOUT"],
                    "child_process call missing timeout option",
                )
            )
    for m_bf in re.finditer(
        r"(?:async\s+function|function)\s+(?:advance|poll|worker|processBatch|runBatch|sweep|drain|tick)\w*\s*\(",
        cleaned,
        re.I,
    ):
        win = cleaned[m_bf.end() : m_bf.end() + 1800]
        m_lp = re.search(r"\bfor\s*(?:await\s*)?\([^)]+\)\s*\{", win)
        if m_lp:
            lp_body = win[m_lp.end() : m_lp.end() + 900]
            if re.search(r"\bawait\s+", lp_body) and not re.search(r"\btry\s*\{", lp_body):
                findings.append(
                    Finding(
                        "BE_BATCH_UNISOLATED_LOOP",
                        "error",
                        rel_str,
                        cleaned[: m_bf.start() + m_lp.start()].count("\n") + 1,
                        messages["BE_BATCH_UNISOLATED_LOOP"],
                        "worker/batch loop without per-item try/catch",
                    )
                )
    for m_rl in re.finditer(
        r"(?:res\.(?:status\(\d+\)\.)?(?:json|send)|NextResponse\.json|Response\.json)\s*\([^;\n]{0,200}(?:err\.message|error\.message|err\.stack|error\.stack|String\(err\)|String\(error\))",
        cleaned,
    ):
        pre_rl = cleaned[max(0, m_rl.start() - 260) : m_rl.start()]
        if not re.search(r"NODE_ENV", pre_rl):
            findings.append(
                Finding(
                    "BE_RAW_ERROR_LEAK",
                    "error",
                    rel_str,
                    cleaned[: m_rl.start()].count("\n") + 1,
                    messages["BE_RAW_ERROR_LEAK"],
                    "raw internal error exposed in HTTP response",
                )
            )
    for m_qc in re.finditer(r"(?:quota|balance|insufficient)[A-Za-z0-9_]*", raw, re.I):
        seg = raw[m_qc.start() : min(len(raw), m_qc.start() + 320)]
        if (
            re.search(
                r"(?:includes|test|match)\s*\(",
                raw[max(0, m_qc.start() - 80) : m_qc.start() + 60],
            )
            and re.search(
                "(?:\u4f59\u989d\u4e0d\u8db3|insufficient_balance|USER_QUOTA|user_balance)", seg
            )
            and not re.search(r"\b(?:upstream|channel|provider|sub_?key)\b", seg, re.I)
        ):
            findings.append(
                Finding(
                    "BE_QUOTA_ERROR_CONFLATION",
                    "error",
                    rel_str,
                    raw[: m_qc.start()].count("\n") + 1,
                    messages["BE_QUOTA_ERROR_CONFLATION"],
                    "upstream quota/balance error mapped directly to user balance",
                )
            )
    return findings, []


def _is_go_test_file(rel_path: Path, root_is_test_dir: bool = False) -> bool:
    if root_is_test_dir:
        return True
    parts = {part.lower() for part in rel_path.parts[:-1]}
    if parts & {"tests", "test", "__tests__"}:
        return True
    return rel_path.name.lower().endswith("_test.go")


def _is_rust_test_file(rel_path: Path, root_is_test_dir: bool = False) -> bool:
    if root_is_test_dir:
        return True
    parts = {part.lower() for part in rel_path.parts[:-1]}
    if parts & {"tests", "test", "benches", "examples", "__tests__"}:
        return True
    name = rel_path.name.lower()
    return name.endswith("_test.rs") or name in {"tests.rs", "build.rs"}


def _is_rust_cfg_test_expr(expr: str) -> bool:
    stripped = re.sub(r"\bnot\s*\([^()]*\)", " ", expr)
    return re.search(r"\btest\b", stripped) is not None


def _mask_rust_cfg_test(cleaned: str) -> str:
    chars = list(cleaned)
    n = len(chars)
    for m in re.finditer(r"#\s*\[\s*cfg\s*\(", cleaned):
        p_idx = m.end() - 1
        p_depth = 0
        cfg_end = -1
        while p_idx < n:
            ch = chars[p_idx]
            if ch == "(":
                p_depth += 1
            elif ch == ")":
                p_depth -= 1
                if p_depth == 0:
                    cfg_end = p_idx
                    break
            p_idx += 1
        if cfg_end < 0:
            continue
        cfg_expr = cleaned[m.end() : cfg_end]
        if not _is_rust_cfg_test_expr(cfg_expr):
            continue
        i = cfg_end + 1
        while i < n and chars[i] != "{":
            if chars[i] == ";":
                break
            i += 1
        if i >= n or chars[i] != "{":
            continue
        depth = 0
        while i < n:
            ch = chars[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                chars[i] = " "
                if depth == 0:
                    break
            if chars[i] != "\n":
                chars[i] = " "
            i += 1
    return "".join(chars)


def _max_brace_nesting(cleaned: str) -> int:
    depth = 0
    peak = 0
    quote: str | None = None
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if quote is not None:
            if ch == "\\" and quote != "`":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
            if depth > peak:
                peak = depth
        elif ch == "}":
            depth = max(0, depth - 1)
        i += 1
    return peak


_GO_BUILTINS = frozenset(
    {
        "delete",
        "append",
        "copy",
        "len",
        "cap",
        "make",
        "new",
        "close",
        "panic",
        "recover",
        "print",
        "println",
        "clear",
        "min",
        "max",
    }
)
_STDLIB_NON_IO_PKGS = frozenset(
    {
        "url",
        "fmt",
        "strings",
        "strconv",
        "bytes",
        "errors",
        "math",
        "sort",
        "slices",
        "maps",
        "time",
        "reflect",
        "sync",
        "atomic",
        "context",
        "unicode",
        "utf8",
        "path",
        "filepath",
        "regexp",
        "json",
        "template",
        "html",
    }
)
_GENERIC_SHORT_METHODS = frozenset(
    {
        "delete",
        "clean",
        "parse",
        "open",
        "close",
        "get",
        "set",
        "add",
        "put",
        "static",
        "init",
        "reset",
        "clear",
        "stop",
        "start",
        "run",
        "wait",
        "check",
        "valid",
        "validate",
        "format",
        "render",
        "build",
        "create",
        "update",
        "remove",
        "find",
        "list",
        "load",
        "save",
        "read",
        "write",
        "send",
        "post",
        "fetch",
    }
)


def _match_repo_io_helper(
    cname: str,
    cur_module: str,
    repo_io_helpers: set[str] | frozenset[str],
    builtins: frozenset[str] = frozenset(),
) -> bool:
    if "." not in cname:
        if cname in builtins:
            return False
        cands = {cname}
        if cur_module:
            cands.add(f"{cur_module}.{cname}")
        return bool(cands & repo_io_helpers)
    recv, short = cname.split(".", 1)
    if recv in _STDLIB_NON_IO_PKGS:
        return False
    if cname in repo_io_helpers:
        return True
    if cur_module and (
        f"{cur_module}.{cname}" in repo_io_helpers or f"{cur_module}.{short}" in repo_io_helpers
    ):
        return True
    if short.lower() in _GENERIC_SHORT_METHODS:
        return False
    return short in repo_io_helpers


def _is_zero_go_timeout(tval: str, zero_consts: set[str]) -> bool:
    s = tval.strip()
    return bool(
        re.fullmatch(r"(?:0+(?:\.0+)?|time\.Duration\s*\(\s*0+\s*\))", s)
        or re.match(r"^-\s*\d", s)
        or re.match(r"^0+(?:\.0+)?\s*\*", s)
        or re.search(r"\*\s*0+(?:\.0+)?\b", s)
        or s in zero_consts
        or any(re.search(rf"(?:^|\*)\s*{re.escape(zc)}\s*(?:\*|$)", s) for zc in zero_consts)
    )


def _collect_go_zero_consts(cleaned: str) -> set[str]:
    const_defs: list[tuple[str, str]] = []
    for cm in re.finditer(
        r"\bconst\s+([A-Za-z_]\w*)(?:\s+[A-Za-z_][\w.]*)?\s*=\s*([^\n;]+)", cleaned
    ):
        const_defs.append((cm.group(1), cm.group(2)))
    for gm in re.finditer(r"\bconst\s*\(([^)]*)\)", cleaned, re.S):
        for ln in gm.group(1).splitlines():
            lm = re.match(r"^\s*([A-Za-z_]\w*)(?:\s+[A-Za-z_][\w.]*)?\s*=\s*([^\n;]+)", ln)
            if lm:
                const_defs.append((lm.group(1), lm.group(2)))
    zero_consts: set[str] = set()
    for _ in range(3):
        changed = False
        for cname, crhs in const_defs:
            if cname not in zero_consts and _is_zero_go_timeout(crhs, zero_consts):
                zero_consts.add(cname)
                changed = True
        if not changed:
            break
    return zero_consts


def _scan_go_file(
    go_path: Path,
    rel_path: Path,
    messages: dict[str, str],
    root_is_test_dir: bool = False,
    repo_io_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    rel_str = rel_path.as_posix()
    raw, read_unk = _read_be_source(go_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    if _is_go_test_file(rel_path, root_is_test_dir):
        return [], []
    cleaned = _strip_js_comments_keep_lines(raw)
    findings: list[Finding] = []
    msg = messages.get(
        "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
        "Avoid default http.Get/Post/Head without timeout or unbounded go func() in loops",
    )
    for m in re.finditer(r"\bhttp\.(?:Get|Post|PostForm|Head)\s*\(", cleaned):
        findings.append(
            Finding(
                "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
                "error",
                rel_str,
                cleaned[: m.start()].count("\n") + 1,
                msg,
                f"{m.group(0).strip()} uses http.DefaultClient with no timeout",
            )
        )
    zero_consts = _collect_go_zero_consts(cleaned)
    for m_hc in re.finditer(r"\bhttp\.Client\s*\{", cleaned):
        line_start = cleaned.rfind("\n", 0, m_hc.start()) + 1
        line_prefix = cleaned[line_start : m_hc.start()]
        if re.search(r"\bfunc\b[^\n]*\)\s*\*?$", line_prefix.strip()):
            continue
        client_lit, _ = _extract_brace_block(cleaned, m_hc.end() - 1)
        tm = re.search(r"\bTimeout\s*:\s*([^,\n}]+)", client_lit)
        has_pos_timeout = False
        if tm is not None:
            has_pos_timeout = not _is_zero_go_timeout(tm.group(1), zero_consts)
        if not has_pos_timeout:
            assign_m = re.search(r"\b([A-Za-z_]\w*)\s*:?=\s*&?$", line_prefix.strip())
            if assign_m:
                cvar = assign_m.group(1)
                fn_hdr_pos = cleaned.rfind("\nfunc ", 0, m_hc.start())
                if fn_hdr_pos == -1 and cleaned.startswith("func "):
                    fn_hdr_pos = 0
                fn_open = cleaned.find("{", max(0, fn_hdr_pos))
                if fn_hdr_pos != -1 and fn_open != -1 and fn_open < m_hc.start():
                    fn_scope, _ = _extract_brace_block(cleaned, fn_open)
                    m_to = re.search(rf"\b{re.escape(cvar)}\.Timeout\s*=\s*([^;\n]+)", fn_scope)
                    if m_to and not _is_zero_go_timeout(m_to.group(1), zero_consts):
                        has_pos_timeout = True
        if not has_pos_timeout:
            findings.append(
                Finding(
                    "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
                    "error",
                    rel_str,
                    cleaned[: m_hc.start()].count("\n") + 1,
                    msg,
                    "http.Client{} initialized without positive Timeout",
                )
            )
    go_http_call_pat = (
        r"\b([A-Za-z_]\w*)\s*,\s*(?:err|_)\s*:?=\s*(?:"
        r"http\.(?:Get|Post|PostForm|Head)"
        r"|(?:[A-Za-z_]\w*(?:Client|client|Http|http)|client|cli|hc)\.(?:Do|Get|Post|PostForm|Head)"
        + (r"|[A-Za-z_]\w*\.Do" if '"net/http"' in raw else "")
        + r")\s*\("
    )
    for m_do in re.finditer(go_http_call_pat, cleaned):
        resp_var = m_do.group(1)
        fn_hdr_pos = cleaned.rfind("\nfunc ", 0, m_do.start())
        if fn_hdr_pos == -1 and cleaned.startswith("func "):
            fn_hdr_pos = 0
        fn_open = cleaned.find("{", max(0, fn_hdr_pos))
        if fn_hdr_pos != -1 and fn_open != -1 and fn_open < m_do.start():
            fn_sig = cleaned[fn_hdr_pos:fn_open]
            if "*http.Response" in fn_sig:
                continue
            scope, _ = _extract_brace_block(cleaned, fn_open)
        else:
            scope = cleaned[m_do.end() :]
        aliases = {resp_var}
        for am in re.finditer(rf"\b([A-Za-z_]\w*)\s*:?=\s*{re.escape(resp_var)}\b", scope):
            aliases.add(am.group(1))
        alias_pat = "|".join(re.escape(a) for a in aliases)
        if not re.search(rf"\b(?:{alias_pat})\.Body\.Close\s*\(", scope):
            findings.append(
                Finding(
                    "BE_UNCLOSED_RESOURCE_OR_LEAK",
                    "error",
                    rel_str,
                    cleaned[: m_do.start()].count("\n") + 1,
                    messages.get(
                        "BE_UNCLOSED_RESOURCE_OR_LEAK",
                        "Close HTTP response body with defer resp.Body.Close()",
                    ),
                    f"{resp_var}.Body.Close() missing after HTTP call",
                )
            )
    for m_h in re.finditer(
        r"\bfunc\b[^{;\n]*\([^)]*(?:http\.ResponseWriter|"
        r"\*gin\.Context|\*echo\.Context|fiber\.Ctx)[^)]*\)\s*\{",
        cleaned,
    ):
        body, _ = _extract_brace_block(cleaned, m_h.end() - 1)
        m_ctx = re.search(
            r"\b(?:QueryContext|ExecContext|NewRequestWithContext)"
            r"\s*\([^)]*\bcontext\.(?:Background|TODO)\s*\(",
            body,
        )
        if m_ctx:
            findings.append(
                Finding(
                    "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
                    "error",
                    rel_str,
                    cleaned[: m_h.end() - 1 + m_ctx.start()].count("\n") + 1,
                    msg,
                    "context.Background()/TODO() used in HTTP handler instead of request context",
                )
            )
    for m_lp in re.finditer(r"\bfor\b[^{;\n]*(?:\{|[^{]*\{)", cleaned):
        b_start = m_lp.end() - 1
        depth = 0
        b_end = b_start
        while b_end < len(cleaned):
            ch = cleaned[b_end]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            b_end += 1
        body = cleaned[b_start : b_end + 1]
        for m_go in re.finditer(r"\bgo\s+func\s*\(", body):
            findings.append(
                Finding(
                    "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
                    "error",
                    rel_str,
                    cleaned[: b_start + m_go.start()].count("\n") + 1,
                    msg,
                    "unbounded go func() spawned inside loop",
                )
            )
        if repo_io_helpers:
            for cm in re.finditer(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(", body):
                cname = cm.group(1)
                if _match_repo_io_helper(cname, cur_module, repo_io_helpers, _GO_BUILTINS):
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            cleaned[: b_start + cm.start()].count("\n") + 1,
                            messages.get(
                                "BE_N_PLUS_ONE_LOOP_IO",
                                "Avoid I/O or DB queries inside loops (N+1)",
                            ),
                            f"loop calls I/O helper {cname}()",
                        )
                    )
                    break
    go_peak = _max_brace_nesting(cleaned)
    if go_peak > 6:
        findings.append(
            Finding(
                "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                "warning",
                rel_str,
                1,
                messages.get(
                    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                    "High nesting depth in Go module; simplify control flow",
                ),
                f"max brace nesting {go_peak} > 6",
            )
        )
    return findings, []


def _strip_rust_comments_keep_lines(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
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
        if ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                sc = text[i]
                if sc == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                if sc == '"':
                    out.append(sc)
                    i += 1
                    break
                out.append("\n" if sc == "\n" else " ")
                i += 1
            continue
        if ch == "'" and i + 2 < n:
            if text[i + 1] == "\\" and i + 3 < n and text[i + 3] == "'":
                out.append("'  '")
                i += 4
                continue
            if text[i + 1] != "'" and text[i + 2] == "'":
                out.append("' '")
                i += 3
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_brace_block(text: str, open_idx: int) -> tuple[str, int]:
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx : i + 1], i
        i += 1
    return text[open_idx:], n - 1


def _extract_paren_span(text: str, open_idx: int) -> tuple[int, int]:
    depth = 0
    i = open_idx
    n = len(text)
    quote: str | None = None
    while i < n:
        ch = text[i]
        if quote is not None:
            if ch == "\\" and quote != "`":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'", "`"):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return open_idx, i
        i += 1
    return open_idx, n - 1


def _scan_rust_file(
    rs_path: Path,
    rel_path: Path,
    messages: dict[str, str],
    root_is_test_dir: bool = False,
    repo_io_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    rel_str = rel_path.as_posix()
    raw, read_unk = _read_be_source(rs_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    if _is_rust_test_file(rel_path, root_is_test_dir):
        return [], []
    cleaned = _mask_rust_cfg_test(_strip_rust_comments_keep_lines(raw))
    findings: list[Finding] = []
    msg = messages.get(
        "BE_RUST_UNWRAP_IN_PROD",
        "Avoid .unwrap()/.expect() in production Rust code; propagate errors with ? or match",
    )
    for m in re.finditer(r"\.(unwrap|expect)\s*\(", cleaned):
        findings.append(
            Finding(
                "BE_RUST_UNWRAP_IN_PROD",
                "error",
                rel_str,
                cleaned[: m.start()].count("\n") + 1,
                msg,
                f".{m.group(1)}() in non-test Rust code can panic in production",
            )
        )
    if repo_io_helpers:
        for m_lp in re.finditer(r"\b(?:for|while)\b[^{;\n]*\{", cleaned):
            hdr = m_lp.group(0)
            if hdr.startswith("for"):
                line_start = cleaned.rfind("\n", 0, m_lp.start()) + 1
                line_prefix = cleaned[line_start : m_lp.start()]
                if re.search(r"\bimpl\b", line_prefix) or not re.search(r"\bin\b", hdr):
                    continue
            if re.search(
                r"\bwhile\s+let\b.*\.\s*(?:try_recv|recv|recv_timeout|recv_async|next_event|poll)\s*\(",
                hdr,
            ):
                continue
            b_start = m_lp.end() - 1
            depth = 0
            b_end = b_start
            while b_end < len(cleaned):
                ch = cleaned[b_end]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
                b_end += 1
            body = cleaned[b_start : b_end + 1]
            for cm in re.finditer(r"\b([A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)?)\s*\(", body):
                if re.search(r"\bfn\s+$", body[max(0, cm.start() - 16) : cm.start()]):
                    continue
                cname = cm.group(1).replace("::", ".")
                if _match_repo_io_helper(cname, cur_module, repo_io_helpers):
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            cleaned[: b_start + cm.start()].count("\n") + 1,
                            messages.get(
                                "BE_N_PLUS_ONE_LOOP_IO",
                                "Avoid I/O or DB queries inside loops (N+1)",
                            ),
                            f"loop calls I/O helper {cname}()",
                        )
                    )
                    break
    for m_afn in re.finditer(r"\basync\s+fn\b[^{;]*\{", cleaned):
        b_start = m_afn.end() - 1
        body, _ = _extract_brace_block(cleaned, b_start)
        sb_spans: list[tuple[int, int]] = []
        for m_sb in re.finditer(r"\bspawn_blocking\s*\(", body):
            sb_spans.append(_extract_paren_span(body, m_sb.end() - 1))
        for bm in re.finditer(
            r"\b(?:std::thread::sleep|"
            r"std::fs::(?:read|read_to_string|write|open|create|metadata|copy|remove_file)|"
            r"reqwest::blocking::\w+)\s*\(",
            body,
        ):
            if any(s <= bm.start() <= e for s, e in sb_spans):
                continue
            findings.append(
                Finding(
                    "BE_UNCLOSED_RESOURCE_OR_LEAK",
                    "error",
                    rel_str,
                    cleaned[: b_start + bm.start()].count("\n") + 1,
                    messages.get(
                        "BE_UNCLOSED_RESOURCE_OR_LEAK",
                        "Avoid blocking calls inside async Rust functions",
                    ),
                    f"blocking call in async fn: {bm.group(0).rstrip('(').strip()}",
                )
            )
        for lm in re.finditer(
            r"\blet\s+(?:mut\s+)?([A-Za-z_]\w*)\s*=\s*([^;\n]+)\.(?:lock|try_lock)\s*\(",
            body,
        ):
            recv_expr = lm.group(2)
            tail = body[lm.end() :]
            paren_end = tail.find(")")
            after_call = tail[paren_end + 1 :] if paren_end != -1 else tail
            if "tokio::sync" in recv_expr or re.match(r"\s*(?:\?\s*)?\.await\b", after_call):
                continue
            guard = lm.group(1)
            async_blk_spans: list[tuple[int, int]] = []
            for m_ab in re.finditer(r"\basync(?:\s+move)?\s*\{", tail):
                _, ab_end = _extract_brace_block(tail, m_ab.end() - 1)
                async_blk_spans.append((m_ab.end() - 1, ab_end))
            dropped_in_scope = False
            for await_m in re.finditer(r"\.await\b", tail):
                before_await = tail[: await_m.start()]
                if before_await.count("{") < before_await.count("}"):
                    break
                for dm in re.finditer(rf"\bdrop\s*\(\s*{re.escape(guard)}\s*\)", before_await):
                    pre_drop = before_await[: dm.start()]
                    if pre_drop.count("{") != pre_drop.count("}"):
                        continue
                    stmt_start = max(pre_drop.rfind(";"), pre_drop.rfind("{"), pre_drop.rfind("="))
                    stmt_pre = pre_drop[stmt_start + 1 :]
                    if re.search(r"\|[^|\n]*\|\s*$", stmt_pre):
                        continue
                    dropped_in_scope = True
                    break
                if dropped_in_scope:
                    break
                if any(s < await_m.start() < e for s, e in async_blk_spans):
                    continue
                findings.append(
                    Finding(
                        "BE_UNCLOSED_RESOURCE_OR_LEAK",
                        "error",
                        rel_str,
                        cleaned[: b_start + lm.start()].count("\n") + 1,
                        messages.get(
                            "BE_UNCLOSED_RESOURCE_OR_LEAK",
                            "Sync lock guard held across .await can deadlock executor",
                        ),
                        f"sync lock guard '{guard}' held across .await",
                    )
                )
                break
    rs_peak = _max_brace_nesting(cleaned)
    if rs_peak > 6:
        findings.append(
            Finding(
                "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                "warning",
                rel_str,
                1,
                messages.get(
                    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                    "High nesting depth in Rust module; simplify control flow",
                ),
                f"max brace nesting {rs_peak} > 6",
            )
        )
    return findings, []


def _find_enclosing_java_method_open(cleaned: str, pos: int) -> int:
    ctrl_kw = {"if", "for", "while", "switch", "catch", "synchronized"}
    cands = [m.end() - 1 for m in re.finditer(r"\)\s*(?:throws\s+[\w.,\s]+)?\{", cleaned[:pos])]
    for open_idx in reversed(cands):
        close_p = cleaned.rfind(")", 0, open_idx)
        if close_p == -1:
            continue
        depth = 0
        p_start = -1
        for i in range(close_p, -1, -1):
            if cleaned[i] == ")":
                depth += 1
            elif cleaned[i] == "(":
                depth -= 1
                if depth == 0:
                    p_start = i
                    break
        if p_start == -1:
            continue
        pre = cleaned[:p_start].rstrip()
        kw_m = re.search(r"([A-Za-z_]\w*)$", pre)
        if kw_m and kw_m.group(1) in ctrl_kw:
            continue
        _, block_end = _extract_brace_block(cleaned, open_idx)
        if block_end >= pos:
            return open_idx
    return -1


def _scan_java_file(
    java_path: Path,
    rel_path: Path,
    messages: dict[str, str],
    root_is_test_dir: bool = False,
    repo_io_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    rel_str = rel_path.as_posix()
    norm = rel_str.lower()
    if root_is_test_dir or "/src/test/" in norm or norm.endswith("test.java"):
        return [], []
    raw, read_unk = _read_be_source(java_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    cleaned = _strip_js_comments_keep_lines(raw)
    findings: list[Finding] = []
    for m in re.finditer(r"\bcatch\s*\([^)]+\)\s*\{\s*\}", cleaned):
        findings.append(
            Finding(
                "BE_BARE_OR_SILENT_EXCEPT",
                "error",
                rel_str,
                cleaned[: m.start()].count("\n") + 1,
                messages.get(
                    "BE_BARE_OR_SILENT_EXCEPT",
                    "Avoid empty catch blocks swallowing exceptions silently",
                ),
                "empty Java catch block",
            )
        )
    if repo_io_helpers:
        for m_lp in re.finditer(r"\b(?:for|while)\s*\([^)]*\)\s*\{", cleaned):
            b_start = m_lp.end() - 1
            depth = 0
            b_end = b_start
            while b_end < len(cleaned):
                ch = cleaned[b_end]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
                b_end += 1
            body = cleaned[b_start : b_end + 1]
            for cm in re.finditer(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(", body):
                cname = cm.group(1)
                if _match_repo_io_helper(cname, cur_module, repo_io_helpers):
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            cleaned[: b_start + cm.start()].count("\n") + 1,
                            messages.get(
                                "BE_N_PLUS_ONE_LOOP_IO",
                                "Avoid I/O or DB queries inside loops (N+1)",
                            ),
                            f"loop calls I/O helper {cname}()",
                        )
                    )
                    break
    try_hdr_spans = [
        _extract_paren_span(cleaned, mt.end() - 1) for mt in re.finditer(r"\btry\s*\(", cleaned)
    ]
    class_spans: list[tuple[int, int, bool]] = []
    for mc in re.finditer(r"\bclass\s+[A-Za-z_]\w*[^{]*\{", cleaned):
        c_open = mc.end() - 1
        c_body, c_end = _extract_brace_block(cleaned, c_open)
        c_ac = bool(re.search(r"\bimplements\b[^{]*\b(?:AutoCloseable|Closeable)\b", mc.group(0)))
        class_spans.append((c_open, c_end, c_ac))
    for m_res in re.finditer(
        r"\bnew\s+(?:FileInputStream|FileOutputStream|BufferedReader|BufferedWriter|"
        r"InputStreamReader|OutputStreamWriter|Socket|ServerSocket)\s*\("
        r"|\bDriverManager\.getConnection\s*\(",
        cleaned,
    ):
        if any(s <= m_res.start() <= e for s, e in try_hdr_spans):
            continue
        stmt_cut = max(
            cleaned.rfind(";", 0, m_res.start()),
            cleaned.rfind("{", 0, m_res.start()),
            cleaned.rfind("}", 0, m_res.start()),
        )
        stmt_hdr = cleaned[stmt_cut + 1 : m_res.start()]
        assign_m = re.search(r"\b([A-Za-z_]\w*)\s*=\s*$", stmt_hdr)
        var_name = assign_m.group(1) if assign_m else ""
        method_open = _find_enclosing_java_method_open(cleaned, m_res.start())
        if method_open == -1:
            method_open = cleaned.rfind("{", 0, m_res.start())
        if method_open != -1:
            scope_tail, _ = _extract_brace_block(cleaned, method_open)
        else:
            scope_tail = cleaned[m_res.end() :]
        close_pat = (
            rf"\b(?:this\.)?{re.escape(var_name)}\.close\s*\("
            rf"|\bcloseQuietly\s*\(\s*(?:this\.)?{re.escape(var_name)}\b"
            rf"|\b{re.escape(var_name)}\s*::\s*close\b"
            rf"|\btry\s*\([^)]*\b{re.escape(var_name)}\b"
        )
        if var_name and re.search(close_pat, scope_tail):
            continue
        enc_class = [c for c in class_spans if c[0] <= m_res.start() <= c[1]]
        if enc_class and var_name:
            c_open, c_end, c_ac = enc_class[-1]
            c_body = cleaned[c_open : c_end + 1]
            top_chars: list[str] = []
            c_depth = 0
            for ch in c_body:
                if ch == "{":
                    c_depth += 1
                    if c_depth == 1:
                        top_chars.append(ch)
                elif ch == "}":
                    if c_depth == 1:
                        top_chars.append(ch)
                    c_depth = max(0, c_depth - 1)
                elif c_depth == 1:
                    top_chars.append(ch)
            class_top = "".join(top_chars)
            is_field = bool(
                re.search(
                    rf"\b[A-Za-z_][\w<>\[\],.?]*\s+{re.escape(var_name)}\s*(?:=|;)",
                    class_top,
                )
            )
            if (c_ac or is_field) and re.search(close_pat, c_body):
                continue
        findings.append(
            Finding(
                "BE_UNCLOSED_RESOURCE_OR_LEAK",
                "error",
                rel_str,
                cleaned[: m_res.start()].count("\n") + 1,
                messages.get(
                    "BE_UNCLOSED_RESOURCE_OR_LEAK",
                    "Use try-with-resources or close() for Java I/O/DB resources",
                ),
                "Java resource without try-with-resources or close()",
            )
        )
    java_peak = _max_brace_nesting(cleaned)
    if java_peak > 6:
        findings.append(
            Finding(
                "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                "warning",
                rel_str,
                1,
                messages.get(
                    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                    "High nesting depth in Java module; simplify control flow",
                ),
                f"max brace nesting {java_peak} > 6",
            )
        )
    return findings, []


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
    mp_min = 1200 if os.name == "nt" else 200
    use_mp = (
        not target.is_file()
        and len(py_files) >= mp_min
        and os.environ.get("DEV_SKILLS_NO_MP") != "1"
    )
    mp_done = False
    if use_mp:
        try:
            max_workers = min(8, max(2, os.cpu_count() or 2))
            tasks = [
                (
                    str(py_path),
                    rel_path,
                    messages,
                    root_is_test_dir,
                    gate_common.is_generated_file(py_path),
                    io_by_lang.get(repo_index.lang_for_path(py_path), frozenset()),
                    repo_index.rel_to_module(
                        py_path.relative_to(idx_root).as_posix()
                        if py_path.is_relative_to(idx_root)
                        else str(rel_path)
                    ),
                )
                for py_path, rel_path in py_files
            ]
            with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as pool:
                for f_list, u_list in pool.map(_scan_backend_worker, tasks, chunksize=32):
                    all_findings.extend(f_list)
                    all_unknowns.extend(u_list)
            mp_done = True
        except (OSError, RuntimeError):
            all_findings.clear()
            all_unknowns.clear()
    if not mp_done:
        is_dir_target = not target.is_file()
        for py_path, rel_path in py_files:
            f_list, u_list = _scan_backend_worker(
                (
                    str(py_path),
                    rel_path,
                    messages,
                    root_is_test_dir,
                    is_dir_target and gate_common.is_generated_file(py_path),
                    io_by_lang.get(repo_index.lang_for_path(py_path), frozenset()),
                    repo_index.rel_to_module(
                        py_path.relative_to(idx_root).as_posix()
                        if py_path.is_relative_to(idx_root)
                        else str(rel_path)
                    ),
                )
            )
            all_findings.extend(f_list)
            all_unknowns.extend(u_list)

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
