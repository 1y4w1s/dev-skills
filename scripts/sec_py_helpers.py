from __future__ import annotations

import ast
import re
from pathlib import Path

import gate_common
from sec_constants import (
    BOLA_AUTHZ_RE,
)


def _read_text_safely(path: Path) -> str | None:
    text, _ = gate_common.read_source_safely(path)
    return text


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else f".{node.attr}"
    return ""


def _kwarg_map(call: ast.Call) -> dict[str, ast.AST]:
    return {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}


def _is_const_str(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _has_path_sep_suffix(arg: ast.AST) -> bool:
    if isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Add):
        return True
    if isinstance(arg, ast.JoinedStr) and len(arg.values) >= 2:
        last = arg.values[-1]
        if isinstance(last, ast.Constant) and isinstance(last.value, str):
            return last.value.startswith(("/", "\\"))
    return False


def _is_const_str_or_tuple(node: ast.AST) -> bool:
    if _is_const_str(node):
        return True
    return isinstance(node, ast.Tuple) and all(_is_const_str(e) for e in node.elts)


def _is_const_bool(node: ast.AST, expected: bool) -> bool:
    return isinstance(node, ast.Constant) and node.value is expected


def _collect_import_aliases(tree: ast.AST, cur_module: str = "") -> dict[str, str]:
    aliases: dict[str, str] = {}
    mod_parts = cur_module.split(".") if cur_module else []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                if not alias.asname and "." in alias.name:
                    aliases[bound] = bound
                else:
                    aliases[bound] = alias.name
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
                bound = alias.asname or alias.name
                aliases[bound] = f"{base_mod}.{alias.name}"
    return aliases


def _resolve_dotted_name(node: ast.AST, aliases: dict[str, str]) -> str:
    raw = _dotted_name(node)
    if not raw:
        return ""
    parts = raw.split(".")
    head = aliases.get(parts[0])
    if not head:
        return raw
    return ".".join([head, *parts[1:]])


def _taint_expr_kind(node: ast.AST) -> str | None:
    if isinstance(node, ast.JoinedStr):
        return "f-string"
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)):
        if not (_is_const_str(node.left) and _is_const_str(node.right)):
            return "interpolation/concat"
    if isinstance(node, ast.Call) and _dotted_name(node.func).endswith(".format"):
        return ".format()"
    if isinstance(node, (ast.Subscript, ast.Attribute, ast.Call)):
        try:
            src = ast.unparse(node)
        except Exception:
            src = ""
        if any(
            tok in src
            for tok in (
                "request.args",
                "request.form",
                "request.json",
                "request.values",
                "request.query_params",
                "request.cookies",
                "request.headers",
            )
        ):
            return "request_input"
    return None


_REQ_SOURCE_ATTRS = ("request.", "req.args", "req.form", "req.json", "req.query", "req.params")


def _collect_taint_summaries(tree: ast.Module) -> dict[str, tuple[str, set[int]]]:
    summaries: dict[str, tuple[str, set[int]]] = {}
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = [a.arg for a in fn.args.args]
        local_src: set[str] = set()
        for st in fn.body:
            if isinstance(st, ast.Assign) and st.value is not None:
                try:
                    src_txt = ast.unparse(st.value)
                except Exception:
                    src_txt = ""
                if any(tok in src_txt for tok in _REQ_SOURCE_ATTRS):
                    for tgt in st.targets:
                        if isinstance(tgt, ast.Name):
                            local_src.add(tgt.id)
            if isinstance(st, ast.Return) and st.value is not None:
                try:
                    ret_txt = ast.unparse(st.value)
                except Exception:
                    ret_txt = ""
                if any(tok in ret_txt for tok in _REQ_SOURCE_ATTRS) or (
                    isinstance(st.value, ast.Name) and st.value.id in local_src
                ):
                    summaries[fn.name] = ("source", set())
                    break
                if _taint_expr_kind(st.value) is not None:
                    used = {n.id for n in ast.walk(st.value) if isinstance(n, ast.Name)}
                    idxs = {i for i, p in enumerate(params) if p in used}
                    if idxs:
                        summaries[fn.name] = ("param", idxs)
                        break
    return summaries


def _call_taint_kind(
    val: ast.AST,
    taint_summaries: dict[str, tuple[str, set[int]]],
    sc_taint: set[str],
) -> str | None:
    if not (isinstance(val, ast.Call) and isinstance(val.func, ast.Name)):
        return None
    sm = taint_summaries.get(val.func.id)
    if sm is None:
        return None
    mode, idxs = sm
    if mode == "source" or any(
        i < len(val.args)
        and (
            (isinstance(val.args[i], ast.Name) and val.args[i].id in sc_taint)
            or _taint_expr_kind(val.args[i]) is not None
            or "request." in ast.unparse(val.args[i])
        )
        for i in idxs
    ):
        return f"call:{val.func.id}"
    return None


def _is_session_ctor_name(cname: str) -> bool:
    return cname.startswith(("requests.", "httpx.", "aiohttp.", "urllib3.", "http.client.")) and (
        cname.lower().endswith(
            (
                "session",
                "asyncclient",
                "client",
                "clientsession",
                "poolmanager",
                "httpconnection",
                "httpsconnection",
            )
        )
    )


_SKIP_EVAL_NODES = (
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.Lambda,
    ast.IfExp,
)
_UNCONDITIONAL_STMTS = (ast.Expr, ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return)


def _iter_unconditional_nodes(node: ast.AST):
    stack = [node]
    while stack:
        cur = stack.pop()
        yield cur
        for child in reversed(list(ast.iter_child_nodes(cur))):
            if not isinstance(child, _SKIP_EVAL_NODES):
                stack.append(child)


_IP_PROP_TOKENS = (
    "is_private",
    "is_loopback",
    "is_link_local",
    "is_global",
    "is_reserved",
    "is_multicast",
)


def _has_any_ip_prop_token(text: str) -> bool:
    return any(tok in text for tok in _IP_PROP_TOKENS)


def _collect_ip_helpers(
    module_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] | None,
    aliases: dict[str, str],
) -> dict[str, bool]:
    ip_helpers: dict[str, bool] = {}
    if not module_funcs:
        return ip_helpers
    for h_name, h_node in module_funcs.items():
        h_unsafe = False
        h_has_prop = False
        h_has_ip_call = False
        for h_sub in ast.walk(h_node):
            if isinstance(h_sub, ast.Try) and any(
                isinstance(h_st, (ast.Pass, ast.Continue, ast.Return))
                for h in h_sub.handlers
                for h_st in h.body
            ):
                h_unsafe = True
                break
            if isinstance(h_sub, ast.Attribute) and h_sub.attr in _IP_PROP_TOKENS:
                h_has_prop = True
            if isinstance(h_sub, ast.Call):
                hc = _resolve_dotted_name(h_sub.func, aliases)
                if hc.startswith(("requests.", "httpx.", "aiohttp.", "urllib.request.urlopen")):
                    h_unsafe = True
                    break
                if hc.startswith("ipaddress.") or hc in {"ip_address", "ip_network"}:
                    h_has_ip_call = True
        if not h_unsafe and (h_has_prop or h_has_ip_call):
            ip_helpers[h_name] = h_has_ip_call
    return ip_helpers


def _is_verified_url_sanitizer(
    fn_node: ast.AST,
    aliases: dict[str, str],
    module_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] | None = None,
    *,
    ip_helpers: dict[str, bool] | None = None,
) -> bool:
    if not isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    params = {
        a.arg for a in (*fn_node.args.posonlyargs, *fn_node.args.args, *fn_node.args.kwonlyargs)
    }
    if not params:
        return False
    base_helpers = (
        ip_helpers
        if ip_helpers is not None
        else _collect_ip_helpers(module_funcs, aliases)
    )
    scoped_helpers = (
        {k: v for k, v in base_helpers.items() if k != fn_node.name}
        if fn_node.name in base_helpers
        else base_helpers
    )
    has_ip_prop = False
    has_reject = False
    for sub in ast.walk(fn_node):
        if isinstance(sub, ast.Try) and any(
            isinstance(h_st, (ast.Pass, ast.Continue, ast.Return))
            for h in sub.handlers
            for h_st in h.body
        ):
            return False
        if isinstance(sub, (ast.With, ast.AsyncWith)) and any(
            isinstance(it.context_expr, ast.Call)
            and _resolve_dotted_name(it.context_expr.func, aliases)
            in {
                "suppress",
                "contextlib.suppress",
            }
            for it in sub.items
        ):
            return False
        if not has_ip_prop and (
            (isinstance(sub, ast.Attribute) and sub.attr in _IP_PROP_TOKENS)
            or (
                isinstance(sub, ast.Call)
                and _resolve_dotted_name(sub.func, aliases).rsplit(".", 1)[-1] in scoped_helpers
            )
        ):
            has_ip_prop = True
        if not has_reject and (
            isinstance(sub, ast.Raise)
            or (
                isinstance(sub, ast.Return)
                and isinstance(sub.value, ast.Constant)
                and sub.value.value in (False, None)
            )
        ):
            has_reject = True
    if not (has_ip_prop and has_reject):
        return False
    derived: set[str] = set()
    for b_stmt in fn_node.body:
        if isinstance(b_stmt, ast.If):
            eval_roots: list[ast.AST] = [b_stmt.test]
        elif isinstance(b_stmt, ast.For) and any(
            isinstance(sub, (ast.Raise, ast.Return)) for sub in ast.walk(b_stmt)
        ):
            if isinstance(b_stmt.target, ast.Name) and any(
                isinstance(n_id, ast.Name) and n_id.id in (params | derived)
                for n_id in _iter_unconditional_nodes(b_stmt.iter)
            ):
                derived.add(b_stmt.target.id)
            eval_roots = [b_stmt.iter, *b_stmt.body]
        elif isinstance(b_stmt, _UNCONDITIONAL_STMTS):
            eval_roots = [b_stmt]
        else:
            continue
        for root_nd in eval_roots:
            for sub in _iter_unconditional_nodes(root_nd):
                if isinstance(sub, ast.Call):
                    cname = _resolve_dotted_name(sub.func, aliases)
                    if cname.startswith(
                        ("requests.", "httpx.", "aiohttp.", "urllib.request.urlopen")
                    ):
                        return False
                    short_c = cname.rsplit(".", 1)[-1]
                    is_ip_call = (
                        cname.startswith("ipaddress.")
                        or cname in {"ip_address", "ip_network"}
                        or ip_helpers.get(short_c, False)
                    )
                    if is_ip_call:
                        if any(
                            isinstance(n_id, ast.Name) and n_id.id in (params | derived)
                            for n_id in _iter_unconditional_nodes(sub)
                        ):
                            return True
            if (
                isinstance(root_nd, ast.Assign)
                and len(root_nd.targets) == 1
                and isinstance(root_nd.targets[0], ast.Name)
            ):
                if any(
                    isinstance(n_id, ast.Name) and n_id.id in (params | derived)
                    for n_id in _iter_unconditional_nodes(root_nd.value)
                ):
                    derived.add(root_nd.targets[0].id)
    return False


def _build_python_repo_index(
    py_files: list[Path],
    target: Path,
    parsed_cache: dict[Path, tuple[str, ast.Module, dict[str, str]]] | None = None,
) -> tuple[set[str], set[str]]:
    raw_factories: dict[str, set[str]] = {}
    raw_sanitizers: dict[str, set[str]] = {}
    defined_counts: dict[str, int] = {}
    is_dir = target.is_dir()
    for p in py_files:
        text = _read_text_safely(p)
        if text is None:
            continue
        try:
            tree = gate_common.parse_python_ast_cached(p, text)
        except SyntaxError:
            continue
        mod_dotted = ""
        if is_dir:
            parts = list(p.relative_to(target).with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts = parts[:-1]
            mod_dotted = ".".join(parts)
        aliases = _collect_import_aliases(tree, mod_dotted)
        if parsed_cache is not None:
            parsed_cache[p] = (text, tree, aliases)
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
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defined_counts[stmt.name] = defined_counts.get(stmt.name, 0) + 1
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
    ambiguous = {name for name, cnt in defined_counts.items() if cnt > 1}
    factories = {fqn for fqns in raw_factories.values() for fqn in fqns}
    sanitizers = {
        fqn for name, fqns in raw_sanitizers.items() if name not in ambiguous for fqn in fqns
    }
    return factories, sanitizers



BOLA_PATH_PARAM_RE = re.compile(r"\{[a-zA-Z_]*id\}|<(?:[a-zA-Z_]+:)?[a-zA-Z_]*id>", re.IGNORECASE)

def _collect_middleware_auth_prefixes(tree: ast.AST, aliases: dict[str, str]) -> set[str]:
    prefixes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_mw = any(
            isinstance(d, ast.Call)
            and _resolve_dotted_name(d.func, aliases).endswith((".middleware", ".before_request"))
            for d in node.decorator_list
        )
        if not is_mw or not BOLA_AUTHZ_RE.search(ast.dump(node)):
            continue
        for sub in ast.walk(node):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and sub.func.attr == "startswith"
                and sub.args
                and _is_const_str(sub.args[0])
                and sub.args[0].value.startswith("/")
            ):
                pfx = sub.args[0].value.rstrip("/")
                if pfx and pfx != "/api":
                    prefixes.add(pfx)
    return prefixes


