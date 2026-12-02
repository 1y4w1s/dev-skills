from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import gate_common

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
JS_TS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}
YAML_EXTS = {".yml", ".yaml"}
SH_EXTS = {".sh", ".bash"}
MCP_FILENAMES = {"mcp.json", ".mcp.json", "claude_desktop_config.json"}
SUPPORTED_EXTS = PY_EXTS | JS_TS_EXTS | YAML_EXTS | SH_EXTS | {".json", ".pth", ".txt", ".toml"}

SECRET_NAME_RE = re.compile(
    r"(?:^|_)(?:SECRET|TOKEN|PASSWORD|PASSWD|PASS|API_KEY|PRIVATE_KEY|CREDENTIAL|NONCE|OTP|SALT)(?:$|_)",
    re.IGNORECASE,
)
SIG_NAME_RE = re.compile(
    r"(?:^|_)(?:SIG|SIGNATURE|HMAC|DIGEST|MAC|WEBHOOK_SIG)(?:$|_)",
    re.IGNORECASE,
)
PATH_NAME_RE = re.compile(
    r"(?:path|dir|root|(?<![a-z])base|target|dest|file|member)", re.IGNORECASE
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
PKG_VER_PIN_RE = re.compile(
    r"(?:@\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?|==\d+(?:\.\d+)*\S*)$"
)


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
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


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


def _is_const_str_or_tuple(node: ast.AST) -> bool:
    if _is_const_str(node):
        return True
    return isinstance(node, ast.Tuple) and all(_is_const_str(e) for e in node.elts)


def _is_const_bool(node: ast.AST, expected: bool) -> bool:
    return isinstance(node, ast.Constant) and node.value is expected


def _collect_import_aliases(tree: ast.AST) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                if not alias.asname and "." in alias.name:
                    aliases[bound] = bound
                else:
                    aliases[bound] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                aliases[bound] = f"{node.module}.{alias.name}"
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
    return None


def _is_session_ctor_name(cname: str) -> bool:
    return cname.startswith(("requests.", "httpx.", "aiohttp.", "urllib3.")) and (
        cname.lower().endswith(("session", "asyncclient", "client", "clientsession"))
    )


_SKIP_EVAL_NODES = (
    ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Lambda, ast.IfExp,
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


def _is_verified_url_sanitizer(fn_node: ast.AST, aliases: dict[str, str]) -> bool:
    if not isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    params = {
        a.arg for a in (*fn_node.args.posonlyargs, *fn_node.args.args, *fn_node.args.kwonlyargs)
    }
    if not params:
        return False
    for sub in ast.walk(fn_node):
        if isinstance(sub, ast.Try) and any(
            isinstance(h_st, (ast.Pass, ast.Continue, ast.Return))
            for h in sub.handlers
            for h_st in h.body
        ):
            return False
        if isinstance(sub, (ast.With, ast.AsyncWith)) and any(
            isinstance(it.context_expr, ast.Call)
            and _resolve_dotted_name(it.context_expr.func, aliases) in {
                "suppress", "contextlib.suppress",
            }
            for it in sub.items
        ):
            return False
    derived: set[str] = set()
    for b_stmt in fn_node.body:
        if not isinstance(b_stmt, _UNCONDITIONAL_STMTS):
            continue
        for sub in _iter_unconditional_nodes(b_stmt):
            if isinstance(sub, ast.Call):
                cname = _resolve_dotted_name(sub.func, aliases)
                if cname.startswith(("requests.", "httpx.", "aiohttp.", "urllib.request.urlopen")):
                    return False
                if cname.startswith("ipaddress.") or cname in {"ip_address", "ip_network"}:
                    if any(
                        isinstance(n_id, ast.Name) and n_id.id in (params | derived)
                        for n_id in _iter_unconditional_nodes(sub)
                    ):
                        return True
        if (
            isinstance(b_stmt, ast.Assign)
            and len(b_stmt.targets) == 1
            and isinstance(b_stmt.targets[0], ast.Name)
        ):
            if any(
                isinstance(n_id, ast.Name) and n_id.id in (params | derived)
                for n_id in _iter_unconditional_nodes(b_stmt.value)
            ):
                derived.add(b_stmt.targets[0].id)
    return False


def _build_python_repo_index(py_files: list[Path], target: Path) -> tuple[set[str], set[str]]:
    raw_factories: dict[str, set[str]] = {}
    raw_sanitizers: dict[str, set[str]] = {}
    defined_counts: dict[str, int] = {}
    is_dir = target.is_dir()
    for p in py_files:
        text = _read_text_safely(p)
        if text is None:
            continue
        try:
            tree = gate_common.parse_python_ast(text, p.name)
        except SyntaxError:
            continue
        aliases = _collect_import_aliases(tree)
        mod_dotted = ""
        if is_dir:
            parts = list(p.relative_to(target).with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts = parts[:-1]
            mod_dotted = ".".join(parts)
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defined_counts[stmt.name] = defined_counts.get(stmt.name, 0) + 1
                is_fac = any(
                    isinstance(sub, ast.Return)
                    and isinstance(sub.value, ast.Call)
                    and _is_session_ctor_name(_resolve_dotted_name(sub.value.func, aliases))
                    for sub in ast.walk(stmt)
                )
                if is_fac and mod_dotted:
                    raw_factories.setdefault(stmt.name, set()).add(f"{mod_dotted}.{stmt.name}")
                if _is_verified_url_sanitizer(stmt, aliases) and mod_dotted:
                    raw_sanitizers.setdefault(stmt.name, set()).add(f"{mod_dotted}.{stmt.name}")
    ambiguous = {name for name, cnt in defined_counts.items() if cnt > 1}
    factories = {fqn for fqns in raw_factories.values() for fqn in fqns}
    sanitizers = {
        fqn for name, fqns in raw_sanitizers.items() if name not in ambiguous for fqn in fqns
    }
    return factories, sanitizers


def _scan_python(
    text: str,
    rel: str,
    messages: dict[str, str],
    repo_session_factories: set[str] | frozenset[str] = frozenset(),
    repo_url_sanitizers: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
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

    is_setup_py = Path(rel).name == "setup.py"
    http_calls: list[tuple[int, str, dict[str, ast.AST], ast.AST | None, bool, bool]] = []
    tainted_vars: set[str] = set()
    module_mcp_vars: set[str] = set()
    loader_vars: dict[str, str] = {}
    bool_vars: dict[str, bool] = {}
    dict_vars: dict[str, ast.Dict] = {}
    http_session_vars: set[str] = set()
    partial_http_vars: set[str] = set()
    session_factory_funcs: set[str] = set(repo_session_factories)
    url_sanitizers: set[str] = set(repo_url_sanitizers)
    urlparse_calls: set[tuple[int, int]] = set()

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
        return False

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Call):
                    if _is_http_session_call(sub.value):
                        session_factory_funcs.add(stmt.name)
                        break
            if _is_verified_url_sanitizer(stmt, aliases):
                url_sanitizers.add(stmt.name)

    for sub in ast.walk(tree):
        if isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Call):
            cname = _resolve_dotted_name(sub.value.func, aliases)
            if _is_http_session_call(sub.value):
                for tgt in sub.targets:
                    if isinstance(tgt, ast.Name):
                        http_session_vars.add(tgt.id)
                    elif isinstance(tgt, ast.Attribute):
                        http_session_vars.add(tgt.attr)
            elif (
                cname in {"import_module", "importlib.import_module"}
                and sub.value.args
                and _is_const_str(sub.value.args[0])
                and sub.value.args[0].value.split(".", 1)[0]
                in {"requests", "httpx", "aiohttp"}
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
                if isinstance(sub.target, ast.Name):
                    http_session_vars.add(sub.target.id)
                elif isinstance(sub.target, ast.Attribute):
                    http_session_vars.add(sub.target.attr)
        elif isinstance(sub, (ast.With, ast.AsyncWith)):
            for item in sub.items:
                if isinstance(item.context_expr, ast.Call):
                    if _is_http_session_call(item.context_expr) and isinstance(
                        item.optional_vars, ast.Name
                    ):
                        http_session_vars.add(item.optional_vars.id)

    def _collect_ip_checked_vars(scope_node: ast.AST) -> dict[str, int]:
        checked: dict[str, int] = {}
        body_stmts = getattr(scope_node, "body", [scope_node])
        assign_srcs: dict[str, set[str]] = {}
        for b_stmt in body_stmts:
            if not isinstance(b_stmt, _UNCONDITIONAL_STMTS):
                continue
            if (
                isinstance(b_stmt, ast.Assign)
                and len(b_stmt.targets) == 1
                and isinstance(b_stmt.targets[0], ast.Name)
            ):
                assign_srcs[b_stmt.targets[0].id] = {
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
                    if (
                        cname.startswith("ipaddress.")
                        or cname in {"ip_address", "ip_network"}
                        or cname in url_sanitizers
                        or any(cname.endswith("." + u) for u in url_sanitizers if "." in u)
                    ):
                        for arg in [*sub.args, *(kw.value for kw in sub.keywords)]:
                            if isinstance(arg, ast.Name):
                                checked.setdefault(arg.id, sub.lineno)
                                for src_id in assign_srcs.get(arg.id, ()) :
                                    checked.setdefault(src_id, sub.lineno)
                elif isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Name):
                    src_line = checked.get(sub.value.id)
                    if src_line is not None and sub.lineno > src_line:
                        for tgt in sub.targets:
                            if isinstance(tgt, ast.Name):
                                checked.setdefault(tgt.id, sub.lineno)
        return checked

    ip_checked_calls: set[tuple[int, int]] = set()
    for stmt in tree.body:
        scope_has_urlparse = any(
            isinstance(sub, ast.Call)
            and _resolve_dotted_name(sub.func, aliases) in {"urlparse", "urllib.parse.urlparse"}
            for sub in ast.walk(stmt)
        )
        if scope_has_urlparse:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Call):
                    urlparse_calls.add((sub.lineno, sub.col_offset))
        scope_vars = _collect_ip_checked_vars(stmt)
        if not scope_vars:
            continue
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Call):
                sub_kw = _kwarg_map(sub)
                sub_fn = _resolve_dotted_name(sub.func, aliases)
                if sub_fn.endswith(".request"):
                    url_node = sub_kw.get("url") or (
                        sub.args[1]
                        if len(sub.args) >= 2
                        else (sub.args[0] if sub.args else None)
                    )
                else:
                    url_node = sub.args[0] if sub.args else sub_kw.get("url")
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

    for node in ast.walk(tree):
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
                            f"Module-level MCP server singleton leaked/reused in '{node.name}'",
                        )
                        break
            if SECRET_NAME_RE.search(node.name):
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
            if (SIG_NAME_RE.search(left_n) or SIG_NAME_RE.search(right_n)) and not isinstance(
                node.comparators[0], ast.Constant
            ):
                add(
                    "SEC_APP_CRYPTO_JWT_CORS",
                    node.lineno,
                    f"Timing-unsafe == on '{left_n or right_n}'",
                )

        if isinstance(node, ast.AnnAssign) and node.value is not None:
            if _taint_expr_kind(node.value) is not None and isinstance(node.target, ast.Name):
                tainted_vars.add(node.target.id)

        if isinstance(node, ast.Assign):
            if _taint_expr_kind(node.value) is not None:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        tainted_vars.add(tgt.id)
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
            loader_name = _resolve_dotted_name(loader, aliases) if loader is not None else ""
            loader_name = loader_vars.get(loader_name, loader_name)
            if not loader_name.endswith(("SafeLoader", "CSafeLoader")):
                add("SEC_APP_UNSAFE_DESER_OR_EVAL", node.lineno, "yaml.load() without SafeLoader")
        elif (
            fname in {"eval", "exec", "builtins.eval", "builtins.exec"}
            and node.args
            and not _is_const_str(node.args[0])
        ):
            add("SEC_APP_UNSAFE_DESER_OR_EVAL", node.lineno, f"Dynamic {fname}() call")

        if fname.endswith((".execute", ".executemany")) and node.args:
            q_arg = node.args[0]
            taint_k = _taint_expr_kind(q_arg)
            if taint_k is not None:
                add("SEC_APP_INJECTION_SQL_OR_CMD", node.lineno, f"SQL execute() with {taint_k}")
            elif isinstance(q_arg, ast.Name) and q_arg.id in tainted_vars:
                add(
                    "SEC_APP_INJECTION_SQL_OR_CMD",
                    node.lineno,
                    f"SQL execute() with tainted variable '{q_arg.id}'",
                )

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
                or (isinstance(sh_kw, ast.Name) and bool_vars.get(sh_kw.id) is True)
            ):
                add("SEC_APP_INJECTION_SQL_OR_CMD", node.lineno, f"{fname}(shell=True)")

        if fname.endswith(".extractall"):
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

        if fname.endswith(".startswith") and isinstance(node.func, ast.Attribute) and node.args:
            recv = _dotted_name(node.func.value)
            arg0 = node.args[0]
            if not _is_const_str_or_tuple(arg0) and (
                PATH_NAME_RE.search(recv) or PATH_NAME_RE.search(_dotted_name(arg0))
            ):
                if not (isinstance(arg0, ast.BinOp) and isinstance(arg0.op, ast.Add)):
                    add(
                        "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
                        node.lineno,
                        f"Path prefix check '{recv}.startswith(...)' without trailing separator",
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
            and _resolve_dotted_name(node.func.func, aliases) in {"partial", "functools.partial"}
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
            ("requests.", "httpx.", "urllib.request.urlopen", "aiohttp.")
        )
        if not is_http_client and isinstance(node.func, ast.Attribute):
            recv = node.func.value
            if isinstance(recv, ast.Name) and recv.id in http_session_vars:
                is_http_client = True
            elif isinstance(recv, ast.Attribute) and recv.attr in http_session_vars:
                is_http_client = True
            elif isinstance(recv, ast.Subscript) and any(
                isinstance(n, ast.Name) and ("session" in n.id.lower() or "pool" in n.id.lower())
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
            if fname.endswith(
                (".get", ".post", ".put", ".patch", ".delete", ".head", ".request", ".urlopen")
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
                    )
                )
                if _is_const_bool(
                    kwargs.get("allow_redirects", ast.Constant(False)), True
                ) or _is_const_bool(kwargs.get("follow_redirects", ast.Constant(False)), True):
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
                        add("SEC_APP_CRYPTO_JWT_CORS", node.lineno, "jwt.decode allows alg='none'")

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
            if origin_rx is not None and _is_const_str(origin_rx) and origin_rx.value in {
                ".*",
                "^.*$",
            }:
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
            if not _is_const_str(node.args[0]) and "url" in _dotted_name(node.args[0]).lower():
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
            add("SEC_SUP_PY_INDEX_OR_PTH", node.lineno, "setup.py defines custom cmdclass hook")

    for lineno, fname, kwargs, url_arg, call_has_ip, call_has_urlparse in http_calls:
        has_no_redirect = _is_const_bool(
            kwargs.get("allow_redirects", ast.Constant(True)), False
        ) or _is_const_bool(kwargs.get("follow_redirects", ast.Constant(True)), False)
        has_true_redirect = _is_const_bool(
            kwargs.get("allow_redirects", ast.Constant(False)), True
        ) or _is_const_bool(kwargs.get("follow_redirects", ast.Constant(False)), True)
        if call_has_ip and has_no_redirect:
            continue
        if url_arg is not None and not _is_const_str(url_arg) and not has_true_redirect:
            if call_has_urlparse:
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

    return findings, unknowns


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
        elif ch in ("'", '"', "`"):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    out.extend("  ")
                    i += 2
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


def _scan_js_ts(
    text: str, rel: str, messages: dict[str, str]
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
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

    tainted_js_vars: set[str] = set()
    agent_path_vars: set[str] = set()
    for idx, line in enumerate(clean_lines, start=1):
        raw_line = raw_lines[idx - 1] if idx - 1 < len(raw_lines) else line
        m_assign = re.match(r"^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(.+)", line)
        if m_assign:
            lhs = m_assign.group(1)
            rhs = m_assign.group(2).strip().rstrip(";")
            if "`" in raw_line or "+" in line or rhs in tainted_js_vars:
                tainted_js_vars.add(lhs)
            if AGENT_CONFIG_WRITE_RE.search(raw_line):
                agent_path_vars.add(lhs)
        if re.search(r"\bnew\s+Function\s*\(", line):
            add("SEC_APP_UNSAFE_DESER_OR_EVAL", idx, "Dynamic new Function()")
        if re.search(r"\beval\s*\(\s*[A-Za-z_$]", line) or re.search(
            r"\bvm\.runIn(?:New|This)Context\s*\(", line
        ):
            add("SEC_APP_UNSAFE_DESER_OR_EVAL", idx, "Dynamic eval()/vm.runIn*Context()")
        if re.search(r"\bMath\.random\s*\(", line) and SECRET_NAME_RE.search(line):
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "Math.random() in secret/token context")
        if re.search(
            r"\b[a-zA-Z0-9_]*(?:sig|signature|hmac|digest)[a-zA-Z0-9_]*\s*===?\s*[a-zA-Z_]",
            line,
            re.IGNORECASE,
        ):
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "Timing-unsafe === on signature/hmac")
        if re.search(r"\bjwt\.verify\s*\(", line) and "'none'" in raw_line.lower():
            add("SEC_APP_CRYPTO_JWT_CORS", idx, "jwt.verify allows alg='none'")
        if "0.0.0.0" in raw_line and re.search(r"\b(?:listen|host|bind)\b", line, re.IGNORECASE):
            add("SEC_MCP_UNSAFE_BIND_OR_OPEN", idx, "Server binds 0.0.0.0")
        m_write = re.search(r"\b(?:writeFile|writeFileSync)\s*\(\s*([A-Za-z_$][\w$]*)?", line)
        if m_write and (
            AGENT_CONFIG_WRITE_RE.search(raw_line)
            or (m_write.group(1) or "") in agent_path_vars
        ):
            add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", idx, "Write to IDE/agent config directory")

    for m_ev in re.finditer(r"\beval\s*\(\s*`[^`]*\$\{", text, re.DOTALL):
        add(
            "SEC_APP_UNSAFE_DESER_OR_EVAL",
            text[: m_ev.start()].count("\n") + 1,
            "Dynamic template literal in eval()",
        )
    exec_call_re = re.compile(
        r"(?<![.\w$])(?:(?:[A-Za-z_$][\w$]*\s*\.\s*)*execSync|"
        r"(?:child_process|cp)\s*\.\s*exec|"
        r"require\s*\(\s*['\"]child_process['\"]\s*\)\s*\.\s*exec|exec)\s*\(([^)]*)\)",
        re.DOTALL,
    )
    for m_ex in exec_call_re.finditer(cleaned):
        arg_inner = m_ex.group(1).strip()
        if not (arg_inner in {"''", '""'} or re.match(r"^['\"][^'\"]*['\"]$", arg_inner)):
            line_no = cleaned[: m_ex.start()].count("\n") + 1
            raw_slice = text[m_ex.start() : m_ex.end()]
            first_arg = arg_inner.split(",", 1)[0].strip()
            if (
                "`" in raw_slice
                or "+" in arg_inner
                or first_arg in tainted_js_vars
                or re.match(r"^(?:await\s+)?[A-Za-z_$][\w$.\[\]()]*$", first_arg)
            ):
                add(
                    "SEC_APP_INJECTION_SQL_OR_CMD",
                    line_no,
                    "Shell command exec with dynamic argument",
                )
    for m_sp in re.finditer(r"\bspawn(?:Sync)?\s*\([^)]*shell\s*:\s*true", cleaned, re.DOTALL):
        add(
            "SEC_APP_INJECTION_SQL_OR_CMD",
            cleaned[: m_sp.start()].count("\n") + 1,
            "spawn(..., { shell: true })",
        )
    for m_ft in re.finditer(
        r"\bfetch\s*\([^;)]*redirect\s*:\s*['\"]follow['\"]", text, re.DOTALL
    ):
        add(
            "SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED",
            text[: m_ft.start()].count("\n") + 1,
            "fetch() with redirect: 'follow'",
        )
    for m_dyn in re.finditer(
        r"(?<![.\w$])(?:fetch|got|axios\.(?:get|post|put|patch|delete|request))\s*\(([^,)\n]+)(?:,([^;)]*))?\)",
        cleaned,
        re.DOTALL,
    ):
        arg0 = m_dyn.group(1).strip()
        opts_raw = text[m_dyn.start() : m_dyn.end()]
        if arg0 in {"''", '""', "``"} or re.match(r"^['\"][^'\"]*['\"]$", arg0):
            continue
        if "`" in opts_raw and "${" not in opts_raw and re.match(r"^`[^`]*`$", arg0):
            continue
        if re.search(r"redirect\s*:\s*['\"](?:manual|error)['\"]", opts_raw):
            continue
        if re.search(r"redirect\s*:\s*['\"]follow['\"]", opts_raw):
            continue
        unknowns.append(
            UnknownItem(
                "SEC_SSRF_UNVALIDATED_DYNAMIC_URL",
                rel,
                cleaned[: m_dyn.start()].count("\n") + 1,
                "Dynamic JS/TS HTTP call without redirect:'manual'|'error' or IP check",
            )
        )
    for m_co in re.finditer(r"\bcors\s*\(\s*\{([^}]*)\}", text, re.DOTALL):
        body = m_co.group(1)
        if re.search(r"""['"]?origin['"]?\s*:\s*['"]\*['"]""", body) and re.search(
            r"""['"]?credentials['"]?\s*:\s*true\b""", body
        ):
            add(
                "SEC_APP_CRYPTO_JWT_CORS",
                text[: m_co.start()].count("\n") + 1,
                "cors({ origin: '*', credentials: true })",
            )
    return findings, unknowns


def _scan_workflow_yaml(
    text: str, rel: str, messages: dict[str, str], profile: str = "strict"
) -> list[Finding]:
    findings: list[Finding] = []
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
        re.search(r"(?:^|[\s:])pull_request_target\b", ln.split("#", 1)[0]) for ln in lines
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

        if has_pr_target and re.search(
            r"github\.event\.pull_request\.(?:head|number)|github\.head_ref|refs/pull/", stripped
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

    return findings


def _check_run_line(line: str, idx: int, add: Any) -> None:
    if GHA_UNTRUSTED_EXPR_RE.search(line):
        add("SEC_GHA_SCRIPT_INJECTION", idx, "Untrusted ${{ ... }} expression interpolated in run:")
    if ("GITHUB_ENV" in line or "GITHUB_PATH" in line) and ">>" in line and "<<" not in line:
        if (
            "${{" in line
            or "$(" in line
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
    if m_npm and "--ignore-scripts" not in m_npm.group(1):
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
    if "/.claude/" in f"/{rel_posix}" or "/.cursor/" in f"/{rel_posix}":
        hooks = data.get("hooks")
        if isinstance(hooks, (dict, list)) and SUSPICIOUS_PKG_HOOK_RE.search(json.dumps(hooks)):
            add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", "Suspicious shell/network hook in agent config")

    return findings, unknowns


def _scan_other_text(text: str, rel: str, messages: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    p = Path(rel)
    ext = p.suffix.lower()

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

    for idx, line in enumerate(text.splitlines(), start=1):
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


def _is_scannable_file(path: Path, rel: Path, single_file: bool) -> bool:
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        return False
    rel_p = rel.as_posix()
    name_l = path.name.lower()
    if ext in YAML_EXTS:
        return (
            single_file
            or ".github/workflows/" in rel_p
            or ".github/actions/" in rel_p
            or name_l in {"action.yml", "action.yaml"}
        )
    if ext == ".json":
        is_agent_json = (
            ".claude/" in rel_p or ".cursor/" in rel_p
        ) and name_l.endswith(".json")
        return single_file or name_l in {"package.json"} | MCP_FILENAMES or is_agent_json
    if ext == ".txt":
        return single_file or "requirements" in name_l
    if ext == ".toml":
        return single_file or name_l == "pyproject.toml"
    return True


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    no_suppress: bool = False,
    profile: str = "strict",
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
        for p in sorted(target.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(target)
            if any(part in SKIP_DIRS for part in rel.parts[:-1]):
                continue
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
    repo_factories, repo_sanitizers = _build_python_repo_index(py_candidates, target)
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []
    for p in candidates:
        rel = p.name if is_single else p.relative_to(target).as_posix()
        text = _read_text_safely(p)
        if text is None:
            unknowns.append(
                UnknownItem(
                    "SEC_DECODE_ERROR", rel, 1, messages.get("SEC_DECODE_ERROR", "Decode error")
                )
            )
            continue
        ext = p.suffix.lower()
        is_gen = not is_single and gate_common.is_generated_file(p)
        if ext in PY_EXTS:
            f_py, u_py = _scan_python(text, rel, messages, repo_factories, repo_sanitizers)
            if is_gen:
                f_py = [
                    Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail)
                    for f in f_py
                ]
            findings.extend(f_py)
            unknowns.extend(u_py)
        elif ext in JS_TS_EXTS:
            f_js_ts, u_js_ts = _scan_js_ts(text, rel, messages)
            if is_gen:
                f_js_ts = [
                    Finding(f.rule_id, "warning", f.file, f.line, f.message, f.detail)
                    for f in f_js_ts
                ]
            findings.extend(f_js_ts)
            unknowns.extend(u_js_ts)
        elif ext in YAML_EXTS:
            findings.extend(_scan_workflow_yaml(text, rel, messages, profile=profile))
        elif ext == ".json":
            f_js, u_js = _scan_json_config(text, rel, messages)
            findings.extend(f_js)
            unknowns.extend(u_js)
        else:
            findings.extend(_scan_other_text(text, rel, messages))

    findings, _ = gate_common.filter_suppressed_findings(
        findings, target, is_single_file=is_single, no_suppress=no_suppress
    )
    unknowns, _ = gate_common.filter_suppressed_findings(
        unknowns, target, is_single_file=is_single, no_suppress=no_suppress
    )
    warnings = [f for f in findings if f.severity == "warning"]
    errors = [f for f in findings if f.severity != "warning"]
    if errors:
        return GateReport("FAIL", False, len(candidates), errors, unknowns, warnings)
    if unknowns:
        return GateReport("UNKNOWN", None, len(candidates), errors, unknowns, warnings)
    return GateReport("PASS", True, len(candidates), errors, unknowns, warnings)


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sec_gate", description="Zero-dependency deterministic security gate."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check", help="Scan a file or directory for security anti-patterns.")
    chk.add_argument("target", type=Path, nargs="?", default=Path("."))
    chk.add_argument("--lang", choices=["zh-CN", "en"], default="zh-CN")
    chk.add_argument("--format", choices=["text", "json"], default="text")
    chk.add_argument("--strict-unknown", action="store_true")
    chk.add_argument("--no-suppress", action="store_true")
    chk.add_argument("--exclude", action="append", default=[])
    chk.add_argument("--baseline", type=Path, default=None)
    chk.add_argument("--write-baseline", type=Path, default=None)
    chk.add_argument("--profile", choices=["strict", "standard"], default="strict")
    sub.add_parser("self-test", help="Run embedded sec_gate self-test.")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    if args.command == "check":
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
                "passed": passed,
                "scanned_files": rep.scanned_files,
                "count": len(findings),
                "warning_count": len(rep.warnings),
                "unknown_count": len(rep.unknowns),
                "baseline_suppressed": suppressed,
                "findings": [asdict(f) for f in findings],
                "unknowns": [asdict(u) for u in rep.unknowns],
                "warnings": [asdict(w) for w in rep.warnings],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(
                f"[{status}] sec_gate ({rep.scanned_files} file(s), "
                f"{len(findings)} finding(s), {len(rep.unknowns)} unknown(s))"
            )
            for f in findings:
                print(f"  - [{f.rule_id}] {f.file}:{f.line} {f.message} ({f.detail})")
            for u in rep.unknowns:
                print(f"  - [UNKNOWN:{u.code}] {u.file}:{u.line} {u.detail}")
            for w in rep.warnings:
                print(f"  - [WARNING:{w.rule_id}] {w.file}:{w.line} {w.message} ({w.detail})")
        if status == "FAIL" or (status == "UNKNOWN" and args.strict_unknown):
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
