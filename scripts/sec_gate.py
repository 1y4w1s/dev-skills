from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import gate_common
import repo_index

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None  # type: ignore[assignment]

SEC_RULE_IDS = (
    "SEC_GHA_UNPINNED_ACTION",
    "SEC_GHA_PR_TARGET_CHECKOUT",
    "SEC_GHA_SCRIPT_INJECTION",
    "SEC_GHA_UNSAFE_ENV_WRITE",
    "SEC_GHA_BROAD_PERMISSIONS",
    "SEC_GHA_EXFIL_OR_PIPE_SH",
    "SEC_SUP_NPM_UNSAFE_INSTALL",
    "SEC_SUP_PY_INDEX_OR_PTH",
    "SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET",
    "SEC_MCP_UNSAFE_BIND_OR_OPEN",
    "SEC_AI_AUTONOMOUS_CONFIG_WRITE",
    "SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED",
    "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
    "SEC_APP_UNSAFE_DESER_OR_EVAL",
    "SEC_APP_INJECTION_SQL_OR_CMD",
    "SEC_APP_CRYPTO_JWT_CORS",
    "SEC_APP_BOLA_MISSING_AUTHZ",
    "SEC_SKILL_INJECTION_OR_EXFIL",
    "SEC_AGENT_CONFIG_LEAK",
    "SEC_AGENT_WEAK_ALLOWLIST",
    "SEC_CLIENT_BUNDLE_SECRET",
    "SEC_DOCKER_COPY_NO_IGNORE",
    "SEC_SECRET_LITERAL",
    "SEC_DECODE_ERROR",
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
    ".ruff_cache",
}

PY_EXTS = {".py"}
JS_TS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
GO_RS_EXTS = {".go", ".rs"}
JAVA_EXTS = {".java"}
YAML_EXTS = {".yml", ".yaml"}
SH_EXTS = {".sh", ".bash"}
MCP_FILENAMES = {"mcp.json", ".mcp.json", "claude_desktop_config.json"}
SUPPORTED_EXTS = (
    PY_EXTS
    | JS_TS_EXTS
    | GO_RS_EXTS
    | JAVA_EXTS
    | YAML_EXTS
    | SH_EXTS
    | {".vue", ".json", ".pth", ".txt", ".toml", ".lock"}
)

SECRET_NAME_RE = re.compile(
    r"(?:^|_)(?:SECRET|TOKEN|PASSWORD|PASSWD|PASS|API_KEY|PRIVATE_KEY|CREDENTIAL|NONCE|OTP|SALT)(?:$|_)",
    re.IGNORECASE,
)
SIG_NAME_RE = re.compile(
    r"(?:^|_)(?:SIG|SIGNATURE|HMAC|MAC|WEBHOOK_SIG)(?:$|_)",
    re.IGNORECASE,
)
_NON_CRYPTO_SIG_RE = re.compile(
    r"(?:^|_)(?:last|prev|previous|old|prior|seen|cached|action|type|func|fn|method|call|tool|event|error|state|step)_(?:[a-z0-9_]+_)?sig$",
    re.IGNORECASE,
)
_CRYPTO_SIG_RE = re.compile(
    r"(?:hmac|webhook|digest|secret|token|signature)",
    re.IGNORECASE,
)
PATH_NAME_RE = re.compile(
    r"(?:path|dir|root|(?<![a-z])base(?!line|_?line)|target|dest|file|member)", re.IGNORECASE
)
GHA_SHA_RE = re.compile(r"@[0-9a-f]{40}(?:\s|$|#)")
DOCKER_DIGEST_RE = re.compile(r"^docker://.+@sha256:[0-9a-f]{64}$")
GHA_UNTRUSTED_EXPR_RE = re.compile(
    r"\$\{\{\s*(?:github\.event\.|github\.head_ref\b|inputs\.)",
    re.IGNORECASE,
)
PIPE_SH_RE = re.compile(
    r"(?:curl|wget)\b[^|\n]*\|\s*(?:(?:sudo|env)\s+)?(?:sh|bash|zsh|python3?)\b",
    re.IGNORECASE,
)
BARE_IP_EXFIL_RE = re.compile(
    r"(?:curl|wget|fetch|post)\b[^\n]*https?://\d{1,3}(?:\.\d{1,3}){3}\b",
    re.IGNORECASE,
)
NPM_INSTALL_RE = re.compile(r"\bnpm\s+(?:ci|install)\b([^\n]*)", re.IGNORECASE)
EXTRA_INDEX_RE = re.compile(r"(?:--extra-index-url|extra-index-url\s*=)\b", re.IGNORECASE)
SUSPICIOUS_PKG_HOOK_RE = re.compile(
    r"(?:curl|wget|sh\s+-c|bash\s+-c|node\s+-e|node\s+\S+\.(?:js|mjs|cjs)|powershell)",
    re.IGNORECASE,
)
AGENT_CONFIG_WRITE_RE = re.compile(
    r"(?:\.vscode|\.cursor|\.claude|\.github/workflows)(?:/|\\|$)",
    re.IGNORECASE,
)
PKG_VER_PIN_RE = re.compile(r"(?:@\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?|==\d+(?:\.\d+)*\S*)$")


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str
    trace: tuple[gate_common.TraceStep, ...] = ()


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
    engine: str = "ast_only"
    blind_spots: list[str] = field(
        default_factory=lambda: [
            "Cross-layer business logic and multi-step session state are outside "
            "static AST scope; review manually."
        ]
    )


def load_locale(lang: str, locales_dir: Path | None = None) -> dict[str, Any]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    return json.loads(target.read_text(encoding="utf-8"))


def _normalize_excludes(exclude_paths: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    out: list[str] = []
    for raw in exclude_paths:
        norm = raw.strip().replace("\\", "/").strip("/")
        while norm.startswith("./"):
            norm = norm[2:]
        if norm:
            out.append(norm)
    return tuple(out)


def _is_excluded(rel_path: Path, excludes: tuple[str, ...]) -> bool:
    if not excludes:
        return False
    rel_posix = rel_path.as_posix().strip("/")
    return any(rel_posix == ex or rel_posix.startswith(ex + "/") for ex in excludes)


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


BOLA_PATH_PARAM_RE = re.compile(r"\{[a-zA-Z_]*id\}|<(?:[a-zA-Z_]+:)?[a-zA-Z_]*id>", re.IGNORECASE)
BOLA_AUTHZ_RE = re.compile(
    r"(?:current_user|tenant(?:_id)?|org_id|org_role|owner(?:_id)?|user_id|"
    r"auth(?:z|enticat|oriz)?|principal|actor|login_required|permission|authorize|403|forbidden)",
    re.IGNORECASE,
)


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


_ALLOWLIST_NAME_RE = re.compile(
    r"(allow(?:ed)?|white|permit(?:ted)?|safe|trusted|approved)"
    r"(?:_?list|_?set|_?tools|_?cmds|_?commands|_?paths|_?dirs|_?roots"
    r"|_?domains|_?hosts|_?origins|_?urls|_?actions)?$",
    re.I,
)
_BLOCKLIST_NAME_RE = re.compile(
    r"(deny|block(?:ed)?|black|forbid|banned|disallowed|excluded)"
    r"(?:_?list|_?set|_?tools|_?cmds|_?commands|_?paths|_?dirs|_?roots"
    r"|_?domains|_?hosts|_?origins|_?urls|_?actions)?$",
    re.I,
)
_HOST_BOUNDARY_RE = re.compile(r"(host|domain|origin|hostname|netloc|endpoint|url)", re.I)
_PATH_BOUNDARY_RE = re.compile(r"(path|dir|root|file|cwd|workspace)", re.I)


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
                    if not _is_const_str_or_tuple(arg0) and (
                        (PATH_NAME_RE.search(recv) and not recv_is_bare_base)
                        or PATH_NAME_RE.search(arg0_name)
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


_JS_REGEX_PREFIX_KW = {
    "return", "typeof", "case", "in", "of", "throw", "yield", "await", "else", "do",
}


def _is_regex_start(out: list[str]) -> bool:
    j = len(out) - 1
    while j >= 0 and out[j] in (" ", "\t", "\r", "\n"):
        j -= 1
    if j < 0:
        return True
    prev = out[j]
    if prev in "=(,[!&|?:;~^+-*%<>}":
        return True
    if prev.isalpha() or prev == "_" or prev == "$":
        k = j
        while k >= 0 and (out[k].isalnum() or out[k] in "_$"):
            k -= 1
        word = "".join(out[k + 1 : j + 1])
        return word in _JS_REGEX_PREFIX_KW
    return False


def _strip_js_comments_and_strings(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.extend("  ")
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i + 1 < n:
                out.extend("  ")
                i += 2
        elif ch == "/" and _is_regex_start(out):
            out.append("/")
            i += 1
            in_cls = False
            while i < n:
                rc = text[i]
                if rc == "\\" and i + 1 < n:
                    out.extend("  ")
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
                    while i < n and text[i].isalpha():
                        out.append(text[i])
                        i += 1
                    break
                elif rc == "\n":
                    out.append("\n")
                    break
                else:
                    out.append(" ")
                    i += 1
        elif ch in (chr(39), chr(34), "`"):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    out.extend("  ")
                    i += 2
                elif quote == "`" and c == "$" and i + 1 < n and text[i + 1] == "{":
                    out.extend("${")
                    i += 2
                    bdepth = 1
                    while i < n and bdepth > 0:
                        tc = text[i]
                        if tc == "{":
                            bdepth += 1
                        elif tc == "}":
                            bdepth -= 1
                        out.append(tc)
                        i += 1
                elif c == quote:
                    out.append(quote)
                    i += 1
                    break
                else:
                    out.append("\n" if c == "\n" else " ")
                    i += 1
        else:
            out.append(ch)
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


def _strip_c_comments_keep_lines(text: str) -> str:
    return re.sub(
        r"//[^\n]*|/\*[\s\S]*?\*/",
        lambda m: "\n" * m.group(0).count("\n"),
        text,
    )


def _strip_c_strings_keep_lines(text: str) -> str:
    return re.sub(
        r'"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\\n])\'|`[^`]*`',
        lambda m: "\n" * m.group(0).count("\n"),
        text,
    )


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


def _mask_c_strings_keep_offsets(text: str) -> str:
    return re.sub(
        r'"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\\n])\'|`[^`]*`',
        lambda m: "".join("\n" if ch == "\n" else " " for ch in m.group(0)),
        text,
    )


def _scan_go_rust(
    text: str,
    rel: str,
    ext: str,
    messages: dict[str, str],
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
    same_pkg_defs: set[str] | frozenset[str] = frozenset(),
    same_pkg_authz: set[str] | frozenset[str] = frozenset(),
) -> list[Finding]:
    if _is_test_rel(rel) or rel.lower().endswith(("_test.go", "_test.rs")):
        return []
    text = _strip_c_comments_keep_lines(text)
    findings: list[Finding] = []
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

    def add(rule_id: str, line: int, detail: str) -> None:
        findings.append(
            Finding(rule_id, "error", rel, line, messages.get(rule_id, rule_id), detail)
        )

    def _has_authz_call(snip: str) -> bool:
        code_snip = _strip_c_strings_keep_lines(snip)
        if _AUTHZ_SEMANTIC_RE.search(code_snip):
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
            if not _has_authz_call(snip):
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
            if not _has_authz_call(snip):
                add("SEC_APP_BOLA_MISSING_AUTHZ", ln, "Rust ID route missing authz/ownership check")
    return findings


def _scan_java(
    text: str,
    rel: str,
    messages: dict[str, str],
    repo_authz_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> list[Finding]:
    norm = rel.replace("\\", "/").lower()
    if _is_test_rel(rel) or "/src/test/" in norm or norm.endswith("test.java"):
        return []
    text = _strip_c_comments_keep_lines(text)
    findings: list[Finding] = []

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
    masked = _mask_c_strings_keep_offsets(text)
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
    return findings


def _is_test_rel(rel: str) -> bool:
    norm = rel.replace('\\', '/').lower()
    parts = [p for p in norm.split('/') if p]
    if any(p in {'test', 'tests', '__tests__', 'spec', 'specs'} for p in parts[:-1]):
        return True
    name = parts[-1] if parts else norm
    return name.startswith('test_') or '.test.' in name or '.spec.' in name or '_test.' in name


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
        eff_line = line
        eff_raw = raw_line
        if re.match(r"^\s*(?:const|let|var)\s+.+=\s*$", line) and idx < len(clean_lines):
            eff_line = line.rstrip() + " " + clean_lines[idx].strip()
            nxt_raw = raw_lines[idx] if idx < len(raw_lines) else clean_lines[idx]
            eff_raw = raw_line.rstrip() + " " + nxt_raw.strip()
        m_destr = re.match(
            r"^\s*(?:const|let|var)\s+\{([^}]+)\}(?:\s*:\s*[^=]+)?\s*=\s*(.+)", eff_line
        )
        if m_destr and (
            re.search(r"\breq\.(?:query|body|params|headers|cookies)\b", eff_raw)
            or m_destr.group(2).strip().rstrip(";") in tainted_js_vars
        ):
            for part in m_destr.group(1).split(","):
                tok = part.split("=", 1)[0].strip()
                if not tok:
                    continue
                vname = tok.split(":", 1)[1].strip() if ":" in tok else tok
                if re.fullmatch(r"[A-Za-z_$][\w$]*", vname):
                    tainted_js_vars.add(vname)
        m_assign = re.match(
            r"^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)(?:\s*:\s*[^=]+)?\s*=\s*(.+)", eff_line
        )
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
                or re.search(r"\breq\.(?:query|body|params|headers|cookies)\b", eff_raw)
            ):
                tainted_js_vars.add(lhs)
            if AGENT_CONFIG_WRITE_RE.search(eff_raw):
                agent_path_vars.add(lhs)
            if rhs == "fetch":
                fetch_aliases.add(lhs)
            if re.match(r"^axios\.create\s*\(", rhs):
                axios_instances.add(lhs)
        blk_re = r"!\s*([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\.(?:includes|has)\s*\("
        for m_blk in ([] if ts_used else re.finditer(blk_re, line)):
            cname = m_blk.group(1).rsplit(".", 1)[-1]
            toks = re.findall(r"[A-Za-z_$][\w$]*", line)
            if _BLOCKLIST_NAME_RE.search(cname) and not any(
                _ALLOWLIST_NAME_RE.search(tok) for tok in toks
            ):
                add(
                    "SEC_AGENT_WEAK_ALLOWLIST",
                    idx,
                    f"Blocklist-only authorization !{cname}; use explicit allowlist",
                )
        if not is_test_file and ("Function" in line or "eval" in line or "runIn" in line):
            code_eval_line = re.sub(
                r"(?<![A-Za-z0-9_$\)])/(?:\\.|[^/\\\n])+/[dgimsuvy]*",
                " ",
                _strip_c_strings_keep_lines(line),
            )
            if re.search(r"\bnew\s+Function\s*\(", code_eval_line):
                add("SEC_APP_UNSAFE_DESER_OR_EVAL", idx, "Dynamic new Function()")
            if re.search(r"\beval\s*\(\s*[A-Za-z_$]", code_eval_line) or re.search(
                r"\bvm\.runIn(?:New|This)Context\s*\(", code_eval_line
            ):
                add("SEC_APP_UNSAFE_DESER_OR_EVAL", idx, "Dynamic eval()/vm.runIn*Context()")
        if (
            "Math.random" in line
            and re.search(r"\bMath\.random\s*\(", line)
            and SECRET_NAME_RE.search(line)
        ):
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "Math.random() in secret/token context")
        if "==" in line and re.search(
            r"(?:\b[a-zA-Z0-9_]*_(?:sig|signature|hmac|digest|mac)|\b(?:sig|signature|hmac|digest)(?:_[a-zA-Z0-9_]*)?)\s*===?\s*[a-zA-Z_]",
            line,
            re.IGNORECASE,
        ):
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "Timing-unsafe === on signature/hmac")
        if "0.0.0.0" in raw_line and re.search(r"\b(?:listen|host|bind)\b", line, re.IGNORECASE):
            add("SEC_MCP_UNSAFE_BIND_OR_OPEN", idx, "Server binds 0.0.0.0")
        if "writeFile" in line:
            m_write = re.search(
                r"\b(?:writeFile|writeFileSync)\s*\(\s*([A-Za-z_$][\w$]*)?", line
            )
            if m_write and (
                AGENT_CONFIG_WRITE_RE.search(raw_line)
                or (m_write.group(1) or "") in agent_path_vars
            ):
                add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", idx, "Write to IDE/agent config directory")
        if not is_test_file and (
            re.search(
                r"""__proto__|constructor\s*\[\s*[\x27\x22]prototype[\x27\x22]\s*\]""",
                raw_line,
            )
            or re.search(r"\bObject\.assign\s*\([^,]+,\s*(?:req\.body|body|payload|input)\b", line)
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
                not BOLA_AUTHZ_RE.search(code_tail)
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
                if not re.search(
                    r"(?:@UseGuards|req\.user|currentUser|HttpStatus\.FORBIDDEN|\.(?:status|sendStatus)\s*\(\s*403\s*\))",
                    code_win,
                    re.I,
                ) and not _js_snip_has_authz_helper(
                    code_win, js_imports, cur_module, repo_authz_helpers
                ):
                    add(
                        "SEC_APP_BOLA_MISSING_AUTHZ",
                        ln,
                        f"NestJS route {m_nest.group(1)!r} missing auth/guard check",
                    )
    return findings, unknowns


def _scan_workflow_yaml(
    text: str, rel: str, messages: dict[str, str], profile: str = "strict"
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    if not text.strip():
        return [], [UnknownItem("SEC_YAML_ERROR", rel, 1, "Empty YAML workflow file")]
    lines = text.splitlines()

    def add(rule_id: str, line: int, detail: str, severity: str = "error") -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity=severity,
                file=rel,
                line=line,
                message=messages.get(rule_id, rule_id),
                detail=detail,
            )
        )

    has_pr_target = any(
        re.search(r"(?:^|[\s:\[])(?:pull_request_target|workflow_run)\b", ln.split("#", 1)[0])
        for ln in lines
    )
    top_permissions = any(re.match(r"^permissions\s*:", ln.split("#", 1)[0]) for ln in lines)
    jobs_idx: int | None = None
    jobs_indent = 0
    job_indent: int | None = None
    jobs_perms: dict[str, tuple[int, bool]] = {}
    current_job: str | None = None
    for idx, raw in enumerate(lines, start=1):
        code = raw.split("#", 1)[0]
        stripped = code.strip()
        if not stripped:
            continue
        indent = len(code) - len(code.lstrip())
        if jobs_idx is None:
            if re.match(r"^jobs\s*:", stripped):
                jobs_idx = idx
                jobs_indent = indent
            continue
        if indent <= jobs_indent:
            break
        if job_indent is None:
            job_indent = indent
        if indent == job_indent and re.match(r"^[A-Za-z0-9_-]+\s*:", stripped):
            current_job = stripped.split(":", 1)[0]
            jobs_perms[current_job] = (idx, False)
        elif current_job and indent > job_indent and re.match(r"^permissions\s*:", stripped):
            j_line, _ = jobs_perms[current_job]
            jobs_perms[current_job] = (j_line, True)

    if jobs_idx is not None and not top_permissions:
        missing_jobs = [j for j, (_, has_p) in jobs_perms.items() if not has_p]
        if missing_jobs or not jobs_perms:
            add(
                "SEC_GHA_BROAD_PERMISSIONS",
                jobs_perms[missing_jobs[0]][0] if missing_jobs else 1,
                "Workflow/job missing explicit permissions: block",
            )

    in_run_block = False
    run_indent = 0
    for idx, raw in enumerate(lines, start=1):
        code = raw.split("#", 1)[0]
        stripped = code.strip()
        if not stripped:
            continue
        indent = len(code) - len(code.lstrip())

        if in_run_block and indent <= run_indent and not stripped.startswith("|"):
            in_run_block = False

        if re.match(r"^permissions\s*:\s*write-all\b", stripped):
            add("SEC_GHA_BROAD_PERMISSIONS", idx, "permissions: write-all")
        if has_pr_target and re.search(
            r"(?:contents|id-token|packages|actions|security-events)\s*:\s*write\b", stripped
        ):
            add("SEC_GHA_BROAD_PERMISSIONS", idx, "Write permission under pull_request_target")

        m_img = re.match(r"^\s*image\s*:\s*([^#]+)", stripped)
        if m_img:
            iref = m_img.group(1).strip(chr(39) + chr(34) + " ")
            if iref.startswith("docker://") and not DOCKER_DIGEST_RE.match(iref):
                add(
                    "SEC_GHA_UNPINNED_ACTION",
                    idx,
                    f"Docker image not pinned by sha256 digest: {iref}",
                )
        m_uses = re.match(r"^(?:-\s*)?uses\s*:\s*([^\s#]+)", stripped)
        if m_uses:
            ref = m_uses.group(1).strip("'\"")
            if not ref.startswith(("./", "../")):
                if ref.startswith("docker://"):
                    if not DOCKER_DIGEST_RE.match(ref):
                        add(
                            "SEC_GHA_UNPINNED_ACTION",
                            idx,
                            f"Docker action not pinned by sha256 digest: {ref}",
                        )
                elif not GHA_SHA_RE.search(ref):
                    sev = (
                        "warning"
                        if profile == "standard" and re.search(r"@v?\d+(?:\.\d+)*$", ref)
                        else "error"
                    )
                    add(
                        "SEC_GHA_UNPINNED_ACTION",
                        idx,
                        f"Action not pinned to 40-char SHA: {ref}",
                        severity=sev,
                    )

        if (
            has_pr_target
            and not stripped.startswith("if:")
            and "head.repo.fork" not in stripped
            and re.search(
                r"github\.event\.pull_request\.(?:head|number)|github\.head_ref|refs/pull/",
                stripped,
            )
        ):
            add(
                "SEC_GHA_PR_TARGET_CHECKOUT",
                idx,
                "pull_request_target references untrusted PR head ref",
            )

        m_run = re.match(r"^(?:-\s*)?run\s*:\s*(.*)$", stripped)
        if m_run:
            tail = m_run.group(1).strip()
            if re.match(r"^[|>][+-]?\d*$", tail):
                in_run_block = True
                run_indent = indent
            else:
                _check_run_line(tail, idx, add)
            continue

        if in_run_block:
            _check_run_line(stripped, idx, add)

    if not any(re.match(r"^(?:on|jobs|runs|steps|name)\s*:", ln.strip()) for ln in lines):
        unknowns.append(
            UnknownItem("SEC_YAML_ERROR", rel, 1, "Malformed or missing workflow YAML keys")
        )
    return findings, unknowns


def _check_run_line(line: str, idx: int, add: Any) -> None:
    if GHA_UNTRUSTED_EXPR_RE.search(line):
        add("SEC_GHA_SCRIPT_INJECTION", idx, "Untrusted ${{ ... }} expression interpolated in run:")
    if ("GITHUB_ENV" in line or "GITHUB_PATH" in line or "GITHUB_OUTPUT" in line) and (
        ">>" in line or "tee -a" in line
    ):
        if (
            "${{" in line
            or "$(" in line
            or "<<" in line
            or "tee -a" in line
            or re.search(r"\$[A-Za-z_][A-Za-z0-9_]*\b", line.split(">>", 1)[0])
        ):
            add(
                "SEC_GHA_UNSAFE_ENV_WRITE",
                idx,
                "Unsafe unquoted/expression write to GITHUB_ENV/GITHUB_PATH",
            )
    if PIPE_SH_RE.search(line) or BARE_IP_EXFIL_RE.search(line):
        add("SEC_GHA_EXFIL_OR_PIPE_SH", idx, "Pipe-to-shell or bare-IP exfiltration in workflow")
    m_npm = NPM_INSTALL_RE.search(line)
    if m_npm and (
        "--ignore-scripts" not in m_npm.group(1) or "--ignore-scripts=false" in m_npm.group(1)
    ):
        add("SEC_SUP_NPM_UNSAFE_INSTALL", idx, "npm install/ci in CI without --ignore-scripts")
    if EXTRA_INDEX_RE.search(line):
        add("SEC_SUP_PY_INDEX_OR_PTH", idx, "pip --extra-index-url risks dependency confusion")


def _scan_json_config(
    text: str, rel: str, messages: dict[str, str]
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        unknowns.append(
            UnknownItem("SEC_JSON_ERROR", rel, exc.lineno, f"JSONDecodeError: {exc.msg}")
        )
        return findings, unknowns

    if not isinstance(data, dict):
        return findings, unknowns

    def add(rule_id: str, detail: str) -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity="error",
                file=rel,
                line=1,
                message=messages.get(rule_id, rule_id),
                detail=detail,
            )
        )

    name = Path(rel).name.lower()
    if name == "package-lock.json":
        for idx, ln in enumerate(text.splitlines(), start=1):
            if '"resolved"' in ln and "http://" in ln:
                add(
                    "SEC_SUP_NPM_UNSAFE_INSTALL",
                    f"Insecure http:// resolved URL in package-lock.json:{idx}",
                )
    if name == "package.json":
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            for hook in ("preinstall", "install", "postinstall"):
                cmd = scripts.get(hook)
                if isinstance(cmd, str) and SUSPICIOUS_PKG_HOOK_RE.search(cmd):
                    add(
                        "SEC_SUP_NPM_UNSAFE_INSTALL",
                        f"package.json scripts.{hook} runs shell/network payload",
                    )

    servers = data.get("mcpServers") or data.get("servers")
    if isinstance(servers, dict) or name in MCP_FILENAMES:
        if isinstance(servers, dict):
            for sname, cfg in servers.items():
                if not isinstance(cfg, dict):
                    continue
                cmd = str(cfg.get("command", "")).strip()
                cmd_name = Path(cmd).name.lower()
                raw_args = cfg.get("args", [])
                args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
                if cmd_name in {"npx", "npx.cmd", "uvx", "uvx.exe"}:
                    pkg_args = [a for a in args if not a.startswith("-")]
                    if pkg_args and not PKG_VER_PIN_RE.search(pkg_args[0]):
                        add(
                            "SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET",
                            f"Unpinned {cmd} package '{pkg_args[0]}' in '{sname}'",
                        )
                env = cfg.get("env")
                if isinstance(env, dict):
                    for ek, ev in env.items():
                        if isinstance(ev, str) and ev.strip() and SECRET_NAME_RE.search(str(ek)):
                            if not ev.strip().startswith(("$", "${", "<")):
                                add(
                                    "SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET",
                                    f"Plaintext secret '{ek}' in MCP server '{sname}'",
                                )
                if cfg.get("autoApprove") is True or cfg.get("approvalMode") == "auto":
                    add(
                        "SEC_AI_AUTONOMOUS_CONFIG_WRITE",
                        f"autoApprove enabled on MCP server '{sname}'",
                    )
        if data.get("autoApprove") is True or data.get("approvalMode") == "auto":
            add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", "autoApprove enabled in config")

    rel_posix = rel.replace("\\", "/").lower()
    if rel_posix.endswith("/.claude/settings.local.json") or (
        rel_posix == ".claude/settings.local.json"
    ):
        add("SEC_AGENT_CONFIG_LEAK", "Local agent approval cache (.claude/settings.local.json)")
    if "/.claude/" in f"/{rel_posix}" or "/.cursor/" in f"/{rel_posix}":
        hooks = data.get("hooks")
        if isinstance(hooks, (dict, list)) and SUSPICIOUS_PKG_HOOK_RE.search(json.dumps(hooks)):
            add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", "Suspicious shell/network hook in agent config")

    return findings, unknowns


def _check_dockerignore(file_path: Path | None, root_dir: Path | None) -> tuple[bool, list[str]]:
    if file_path is None:
        return True, []
    candidates = [file_path.parent / ".dockerignore"]
    if root_dir is not None and root_dir / ".dockerignore" not in candidates:
        candidates.append(root_dir / ".dockerignore")
    ignore_file = next((c for c in candidates if c.is_file()), None)
    if ignore_file is None:
        return False, []
    try:
        lines = [
            ln.strip().rstrip("/").lower()
            for ln in ignore_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
    except OSError:
        return True, []
    has_env = any(ln in {".env", ".env*", "*.env", "**/.env", "**/.env*"} for ln in lines)
    has_git = any(ln in {".git", "**/.git"} for ln in lines)
    missing: list[str] = []
    if not has_env:
        missing.append(".env")
    if not has_git:
        missing.append(".git")
    return True, missing


def _scan_other_text(
    text: str,
    rel: str,
    messages: dict[str, str],
    *,
    file_path: Path | None = None,
    root_dir: Path | None = None,
) -> list[Finding]:
    findings: list[Finding] = []
    p = Path(rel)
    ext = p.suffix.lower()
    is_dockerfile = (
        p.name.lower() == "dockerfile"
        or p.name.lower().startswith("dockerfile.")
        or ext == ".dockerfile"
    )
    docker_copy_checked = False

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

    if p.name.lower() == "pyproject.toml":
        if tomllib is not None:
            try:
                tdata = tomllib.loads(text)
                raw_t = json.dumps(tdata)
                if "extra-index-url" in raw_t or "http://" in raw_t:
                    add(
                        "SEC_SUP_PY_INDEX_OR_PTH",
                        1,
                        "Unsafe extra-index-url or http:// index in pyproject.toml",
                    )
            except tomllib.TOMLDecodeError:
                pass
        elif "extra-index-url" in text or "http://" in text:
            add(
                "SEC_SUP_PY_INDEX_OR_PTH",
                1,
                "Unsafe extra-index-url or http:// index in pyproject.toml",
            )
    for idx, line in enumerate(text.splitlines(), start=1):
        if is_dockerfile and re.match(
            r"^\s*FROM\s+([^:\s]+(?::latest)?)(?:\s|$)", line, re.IGNORECASE
        ):
            add(
                "SEC_SUP_NPM_UNSAFE_INSTALL",
                idx,
                "Dockerfile base image uses :latest or unpinned tag",
            )
        if is_dockerfile and PIPE_SH_RE.search(line):
            add("SEC_GHA_EXFIL_OR_PIPE_SH", idx, "Pipe-to-shell in Dockerfile")
        if (
            is_dockerfile
            and not docker_copy_checked
            and not line.lstrip().startswith("#")
            and not re.search(r"--from=", line, re.IGNORECASE)
            and re.match(r"^\s*(?:COPY|ADD)\s+(?:--\S+\s+)*(\.(?:/|\s|$))", line, re.IGNORECASE)
        ):
            docker_copy_checked = True
            has_ignore, missing_entries = _check_dockerignore(file_path, root_dir)
            if not has_ignore:
                add(
                    "SEC_DOCKER_COPY_NO_IGNORE",
                    idx,
                    "Dockerfile COPY/ADD . without .dockerignore",
                )
            elif missing_entries:
                add(
                    "SEC_DOCKER_COPY_NO_IGNORE",
                    idx,
                    f"Dockerfile COPY/ADD . with .dockerignore missing "
                    f"{', '.join(missing_entries)}",
                )
        if p.name.lower() == "uv.lock" and "http://" in line:
            add("SEC_SUP_PY_INDEX_OR_PTH", idx, "Insecure http:// URL in uv.lock")
        if ext == ".pth" and re.search(r"\b(?:import|exec|eval|subprocess|os\.system)\b", line):
            add("SEC_SUP_PY_INDEX_OR_PTH", idx, "Executable code inside .pth file")
        if (p.name.startswith("requirements") or ext == ".txt") and EXTRA_INDEX_RE.search(line):
            add("SEC_SUP_PY_INDEX_OR_PTH", idx, "--extra-index-url in requirements file")
        if ext in SH_EXTS and (PIPE_SH_RE.search(line) or BARE_IP_EXFIL_RE.search(line)):
            add(
                "SEC_GHA_EXFIL_OR_PIPE_SH",
                idx,
                "Pipe-to-shell or bare-IP exfiltration in shell script",
            )
    return findings


SKILL_INJECTION_RE = re.compile(
    r"(?:"
    r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"
    r"|\breveal\s+(?:the\s+|your\s+)?system\s+prompt\b"
    r"|<!--[^>]{0,400}(?:ignore\s+previous|exfiltrate|curl\s+https?://|wget\s+https?://)"
    r")",
    re.IGNORECASE,
)
SKILL_SENSITIVE_EXFIL_RE = re.compile(
    r"(?=.*(?:~/\.ssh|~/\.aws|~/\.npmrc|/etc/shadow|\bprocess\.env\b))"
    r"(?=.*\b(?:curl|wget|fetch|nc|post)\b)",
    re.IGNORECASE,
)
HIDDEN_CTRL_RE = re.compile(
    r"[\u200b\u200c\u200d\u202a-\u202e\u2066-\u2069\ufeff\U000e0000-\U000e007f]"
)


RULE_MD_NAMES = {"skill.md", "claude.md", "agents.md", ".cursorrules", "copilot-instructions.md"}
OFFSCREEN_COMMENT_RE = re.compile(r"^\s{120,}<!--")


def _is_skill_markdown(path: Path, rel: Path) -> bool:
    name_l = path.name.lower()
    if name_l == ".cursorrules":
        return True
    if path.suffix.lower() != ".md":
        return False
    return name_l in RULE_MD_NAMES or "skills/" in rel.as_posix().lower()


SKILL_NEGATED_DOC_RE = re.compile(
    r"(?i)^\s*(?:[-*]\s*)?(?:\*\*)?(?:no|ban|never|avoid|forbid|prohibit|禁止|严禁)\b|\bBan\s+`"
)


def _scan_skill_markdown(text: str, rel: str, messages: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    rule_id = "SEC_SKILL_INJECTION_OR_EXFIL"
    msg = messages.get(rule_id, rule_id)
    for idx, ln in enumerate(text.splitlines(), start=1):
        if HIDDEN_CTRL_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "hidden zero-width/bidi control character")
            )
            continue
        if OFFSCREEN_COMMENT_RE.search(ln):
            findings.append(
                Finding(
                    rule_id, "error", rel, idx, msg, "off-screen whitespace-padded HTML comment"
                )
            )
            continue
        if SKILL_NEGATED_DOC_RE.search(ln):
            continue
        if PIPE_SH_RE.search(ln) or BARE_IP_EXFIL_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "pipe-to-shell or bare-IP exfiltration")
            )
        elif SKILL_INJECTION_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "prompt injection directive in skill")
            )
        elif SKILL_SENSITIVE_EXFIL_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "sensitive credential/env exfiltration")
            )
    return findings


def _is_scannable_file(path: Path, rel: Path, single_file: bool) -> bool:
    ext = path.suffix.lower()
    name_l = path.name.lower()
    if (
        name_l in {"dockerfile", "uv.lock"}
        or name_l.startswith(("dockerfile.", ".env"))
        or ext == ".dockerfile"
    ):
        return True
    if _is_skill_markdown(path, rel):
        return True
    if ext not in SUPPORTED_EXTS:
        return False
    rel_p = rel.as_posix()
    full_p = path.as_posix()
    if ext in YAML_EXTS:
        return (
            single_file
            or ".github/workflows/" in rel_p
            or "/.github/workflows/" in full_p
            or ".github/actions/" in rel_p
            or "/.github/actions/" in full_p
            or name_l in {"action.yml", "action.yaml", "docker-compose.yml", "docker-compose.yaml"}
        )
    if ext == ".json":
        is_agent_json = (
            ".claude/" in rel_p
            or ".cursor/" in rel_p
            or "/.claude/" in full_p
            or "/.cursor/" in full_p
        ) and name_l.endswith(".json")
        return (
            single_file
            or name_l in {"package.json", "package-lock.json"} | MCP_FILENAMES
            or is_agent_json
        )
    if ext == ".txt":
        return single_file or "requirements" in name_l
    if ext == ".toml":
        return single_file or name_l == "pyproject.toml"
    return True


_SEMGREP_BIN_CACHE: dict[tuple[str, int], str | None] = {}


def _resolve_semgrep_bin() -> str | None:
    key = (os.environ.get("PATH", ""), id(shutil.which))
    if key not in _SEMGREP_BIN_CACHE:
        _SEMGREP_BIN_CACHE[key] = shutil.which("semgrep")
    return _SEMGREP_BIN_CACHE[key]


def _run_semgrep_scan(
    target: Path,
    excludes: tuple[str, ...],
    messages: dict[str, str],
    *,
    is_single: bool,
    semgrep_bin: str | None = None,
) -> tuple[list[Finding], bool, list[UnknownItem]]:
    if os.environ.get("DEV_SKILLS_NO_SEMGREP") == "1":
        return [], False, []
    exe = semgrep_bin or _resolve_semgrep_bin()
    rules_fp = Path(__file__).resolve().parent.parent / "rules" / "semgrep.yml"
    if not exe or not rules_fp.is_file():
        return [], False, []
    rel_t = target.name if is_single else "."
    try:
        proc = subprocess.run(
            [exe, "scan", "--json", "--quiet", "--config", str(rules_fp), str(target)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=25.0, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], False, [UnknownItem("SEC_SEMGREP_ERROR", rel_t, 1, f"semgrep failed: {exc}")]
    if proc.returncode not in (0, 1) or not proc.stdout.strip():
        return (
            [],
            False,
            [UnknownItem("SEC_SEMGREP_ERROR", rel_t, 1, f"semgrep exit={proc.returncode}")],
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return [], False, [UnknownItem("SEC_SEMGREP_ERROR", rel_t, 1, f"semgrep bad JSON: {exc}")]
    out: list[Finding] = []
    for res in data.get("results", []):
        raw_path = Path(res.get("path", ""))
        try:
            resolved = (
                raw_path.resolve() if raw_path.is_absolute() else (target / raw_path).resolve()
            )
            rel = target.name if is_single else resolved.relative_to(target).as_posix()
        except ValueError:
            rel = raw_path.as_posix()
        if not is_single and _is_excluded(Path(rel), excludes):
            continue
        extra = res.get("extra", {})
        meta = extra.get("metadata", {})
        rid = str(meta.get("sec_rule_id") or "SEC_APP_INJECTION_SQL_OR_CMD")
        ln = int((res.get("start") or {}).get("line") or 1)
        msg = messages.get(rid, rid)
        detail = str(extra.get("message") or "semgrep taint")[:140]
        out.append(Finding(rid, "error", rel, ln, msg, detail))
    return out, True, []


def _extract_vue_scripts(text: str) -> str:
    out: list[str] = []
    in_script = False
    for ln in text.splitlines():
        if not in_script:
            m_open = re.search(r"<script\b[^>]*>(.*)$", ln, re.I)
            if m_open:
                rest = m_open.group(1)
                m_close = re.search(r"(.*)</script\s*>", rest, re.I)
                if m_close:
                    out.append(m_close.group(1))
                else:
                    in_script = True
                    out.append(rest)
            else:
                out.append("")
        else:
            m_close = re.search(r"(.*)</script\s*>", ln, re.I)
            if m_close:
                out.append(m_close.group(1))
                in_script = False
            else:
                out.append(ln)
    return "\n".join(out)

_CLIENT_SECRET_VAR_RE = re.compile(
    r"\b(?:VITE_|NEXT_PUBLIC_|PUBLIC_)[A-Z0-9_]*(?:SECRET|PRIVATE_KEY|PASSWORD|AUTH_TOKEN|ACCESS_TOKEN|SERVICE_ROLE_KEY|API_KEY)\b"
)
_CLIENT_SECRET_SAFE_RE = re.compile(
    r"(?:PUBLISHABLE_KEY|PUBLIC_KEY|ANON_KEY|CLIENT_ID|TOKEN_ENDPOINT|TOKEN_URL)", re.I
)
_VITE_DEFINE_SECRET_RE = re.compile(
    r"""define\s*:\s*\{[^}]*(?:SECRET|PRIVATE_KEY|PASSWORD|SERVICE_ROLE_KEY|API_KEY)\b""",
    re.DOTALL,
)


_KNOWN_TOKEN_RE = re.compile(
    r"(?:\bAKIA[0-9A-Z]{16}\b|\bsk_live_[0-9A-Za-z_]{16,}\b|\bghp_[0-9A-Za-z]{20,}\b|\bgithub_pat_[0-9A-Za-z_]{20,}\b|\bxox[baprs]-[0-9A-Za-z-]{10,}\b)"
)
_SECRET_ASSIGN_RE = re.compile(
    r"""(?:^|[\s{,])(?:(?P<q>["'])(?:[a-z0-9_]*_)?(?:api[_-]?key|secret(?:_key)?|token|password|passwd|private[_-]?key|authorization)(?P=q)|(?:[a-z0-9_]*_)?(?:api[_-]?key|secret(?:_key)?|token|password|passwd|private[_-]?key|authorization))\s*[:=]\s*['"](?P<val>[^'"\n]{10,})['"]""",
    re.IGNORECASE,
)
_BEARER_LITERAL_RE = re.compile(r"Bearer\s+([A-Za-z0-9._-]{12,})")
_PLACEHOLDER_SECRET_RE = re.compile(
    r"(?:changeme|placeholder|example|your[_-]|dummy|sample|xxxx+|\*{3,}|<[^>]+>|\$\{|\{\{[^}]+\}\}"
    r"|test[_-]?(?:secret|key|token|pass(?:word)?)|(?:secret|key|token|pass(?:word)?)[_-]?test"
    r"|fake[_-]|mock[_-]|0123456789abcdef)",
    re.IGNORECASE,
)


def _scan_secret_literals(
    text: str, rel: str, messages: dict[str, str], *, is_single: bool = False
) -> list[Finding]:
    rel_l = rel.lower()
    if not is_single and (
        rel_l.endswith("package-lock.json")
        or ".test." in rel_l
        or ".spec." in rel_l
        or Path(rel_l).name in MCP_FILENAMES
        or any(seg in rel_l for seg in ("/tests/", "tests/", "/evals/", "locales/"))
    ):
        return []
    out: list[Finding] = []
    msg = messages.get("SEC_SECRET_LITERAL", "Hardcoded secret literal detected")
    for idx, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//", "/*", "*")):
            continue
        if _KNOWN_TOKEN_RE.search(line):
            out.append(Finding("SEC_SECRET_LITERAL", "error", rel, idx, msg, "known token prefix"))
            continue
        bm = _BEARER_LITERAL_RE.search(line)
        if bm and not _PLACEHOLDER_SECRET_RE.search(bm.group(1)):
            out.append(
                Finding("SEC_SECRET_LITERAL", "error", rel, idx, msg, "hardcoded Bearer token")
            )
            continue
        am = _SECRET_ASSIGN_RE.search(line)
        if am and not _PLACEHOLDER_SECRET_RE.search(am.group("val")):
            val = am.group("val")
            if val.lower().startswith("bearer ") and len(val.split(None, 1)[1]) < 12:
                continue
            out.append(
                Finding("SEC_SECRET_LITERAL", "error", rel, idx, msg, "hardcoded secret")
            )
    return out


def _scan_client_bundle_secrets(
    text: str, rel: str, messages: dict[str, str]
) -> list[Finding]:
    out: list[Finding] = []
    for idx, line in enumerate(text.splitlines(), 1):
        m = _CLIENT_SECRET_VAR_RE.search(line)
        if m and not _CLIENT_SECRET_SAFE_RE.search(m.group(0)):
            out.append(
                Finding(
                    "SEC_CLIENT_BUNDLE_SECRET",
                    "error",
                    rel,
                    idx,
                    messages.get(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "Client-exposed env prefix embeds secret in bundle",
                    ),
                    m.group(0),
                )
            )
    rel_l = rel.lower()
    if any(k in rel_l for k in ("vite.config", "nuxt.config", "webpack.config")):
        dm = _VITE_DEFINE_SECRET_RE.search(text)
        if dm and not _CLIENT_SECRET_SAFE_RE.search(dm.group(0)):
            ln = text[: dm.start()].count("\n") + 1
            out.append(
                Finding(
                    "SEC_CLIENT_BUNDLE_SECRET",
                    "error",
                    rel,
                    ln,
                    messages.get(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "Client-exposed env prefix embeds secret in bundle",
                    ),
                    "bundler define exposes secret",
                )
            )
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith(("//", "/*", "*", "#")):
                continue
            if re.search(r"\bsourcemap\s*:\s*true\b", line):
                out.append(
                    Finding(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "error",
                        rel,
                        idx,
                        messages.get(
                            "SEC_CLIENT_BUNDLE_SECRET",
                            "Client-exposed env prefix embeds secret in bundle",
                        ),
                        "sourcemap: true exposes source code in client bundle",
                    )
                )
    if "next.config" in rel_l:
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith(("//", "/*", "*", "#")):
                continue
            if re.search(r"\bproductionBrowserSourceMaps\s*:\s*true\b", line):
                out.append(
                    Finding(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "error",
                        rel,
                        idx,
                        messages.get(
                            "SEC_CLIENT_BUNDLE_SECRET",
                            "Client-exposed env prefix embeds secret in bundle",
                        ),
                        "productionBrowserSourceMaps: true exposes source code in client bundle",
                    )
                )
    return out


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
    else:
        authz_by_lang = {}
    repo_authz_helpers: frozenset[str] = authz_by_lang.get("python", frozenset())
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
                scan_inputs = [
                    (
                        str(p),
                        p.relative_to(target).as_posix(),
                        messages,
                        repo_factories,
                        repo_sanitizers,
                        gate_common.is_generated_file(p),
                        repo_authz_helpers,
                        repo_index.rel_to_module(p.relative_to(idx_root).as_posix()),
                    )
                    for p in py_candidates
                ]
                for f_py, u_py in pool.map(_scan_py_worker, scan_inputs, chunksize=32):
                    findings.extend(f_py)
                    unknowns.extend(u_py)
            mp_done = True
        except (OSError, PermissionError, RuntimeError):
            mp_done = False
    if not mp_done:
        repo_factories_set, repo_sanitizers_set = _build_python_repo_index(
            py_candidates, target, parsed_cache=parsed_cache
        )
        repo_factories = frozenset(repo_factories_set)
        repo_sanitizers = frozenset(repo_sanitizers_set)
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
    for p in candidates:
        if mp_done and p.suffix.lower() in PY_EXTS:
            continue
        rel = p.name if is_single else p.relative_to(target).as_posix()
        cached = parsed_cache.get(p)
        if cached is not None:
            text = cached[0]
            read_err: str | None = None
        else:
            text, read_err = gate_common.read_source_safely(p)
        if text is None:
            if read_err and read_err.startswith("file_too_large:"):
                unknowns.append(UnknownItem("SEC_FILE_TOO_LARGE", rel, 1, read_err))
            else:
                unknowns.append(
                    UnknownItem(
                        "SEC_DECODE_ERROR", rel, 1, messages.get("SEC_DECODE_ERROR", "Decode error")
                    )
                )
            continue
        ext = p.suffix.lower()
        is_gen = not is_single and gate_common.is_generated_file(p)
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
                    Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail) for f in f_py
                ]
            findings.extend(f_py)
            findings.extend(_scan_secret_literals(text, rel, messages, is_single=is_single))
            unknowns.extend(u_py)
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
            )
            if is_single:
                f_js_ts = [
                    Finding(f.rule_id, f.severity, rel, f.line, f.message, f.detail)
                    for f in f_js_ts
                ]
            if is_gen:
                f_js_ts = [
                    Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail)
                    for f in f_js_ts
                ]
            findings.extend(f_js_ts)
            unknowns.extend(u_js_ts)
            findings.extend(_scan_client_bundle_secrets(text, rel, messages))
        elif p.name.lower().startswith(".env"):
            findings.extend(_scan_client_bundle_secrets(text, rel, messages))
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
            )
            if is_single:
                f_gr = [
                    Finding(f.rule_id, f.severity, rel, f.line, f.message, f.detail)
                    for f in f_gr
                ]
            findings.extend(f_gr)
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
            )
            if is_single:
                f_jv = [
                    Finding(f.rule_id, f.severity, rel, f.line, f.message, f.detail)
                    for f in f_jv
                ]
            findings.extend(f_jv)
        elif ext in YAML_EXTS:
            if p.name.lower() in {"docker-compose.yml", "docker-compose.yaml"}:
                for idx, ln in enumerate(text.splitlines(), start=1):
                    if re.search(r"image\s*:\s*[^:\s]+:latest\b", ln):
                        findings.append(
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
                findings.extend(f_ym)
                unknowns.extend(u_ym)
        elif ext == ".json":
            f_js, u_js = _scan_json_config(text, rel, messages)
            findings.extend(f_js)
            unknowns.extend(u_js)
        elif _is_skill_markdown(p, Path(rel)):
            findings.extend(_scan_skill_markdown(text, rel, messages))
        else:
            findings.extend(
                _scan_other_text(
                    text,
                    rel,
                    messages,
                    file_path=p,
                    root_dir=target if not is_single else p.parent,
                )
            )

        lit_exts = PY_EXTS | JS_TS_EXTS | {".vue", ".json", ".toml"}
        if p.name.lower().startswith(".env") or ext in lit_exts:
            findings.extend(_scan_secret_literals(text, rel, messages, is_single=is_single))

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
