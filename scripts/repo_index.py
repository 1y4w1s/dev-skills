from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import posixpath
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import code_ir
import gate_common

CACHE_SCHEMA = 12
CACHE_TTL_SECONDS = 7 * 24 * 3600
_MAX_INDEX_BYTES = 256_000
_TEST_DIR_PARTS = frozenset({"test", "tests", "__tests__", "fixtures", "testdata", "mocks"})


def _is_test_source_path(rel: str) -> bool:
    parts = rel.replace("\\", "/").split("/")
    if any(p.lower() in _TEST_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    low = name.lower()
    if low.endswith(("_test.go", "_test.rs", "_test.py")) or low.startswith("test_"):
        return True
    if ".test." in low or ".spec." in low:
        return True
    if name.endswith("Test.java") or name.endswith("Tests.java"):
        return True
    return False


def _is_generated_source(text: str) -> bool:
    return gate_common.is_generated_source_text(text)
SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules",
    ".pytest_cache", "dist", "build", ".mypy_cache", ".ruff_cache",
    "target", "tmp",
}
PY_EXTS = {".py"}
JS_TS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
GO_EXTS = {".go"}
RS_EXTS = {".rs"}
JAVA_EXTS = {".java"}
_AUTHZ_RE = re.compile(
    r"(?:current_user|actor_id|tenant_id|org_id|owner_id|authz|permission|authorize|principal|session_user)",
    re.I,
)
_AUTHZ_FN_RE = re.compile(
    r"(?:auth|perm|owner|tenant|role|access|guard|verify_|check_|ensure_)", re.I
)
_AUTHZ_SOFT_RE = re.compile(r"(?:user|owner|tenant|org|role|perm|auth|session|actor)", re.I)
_DB_IO_ATTRS = {"execute", "executemany", "query", "commit", "urlopen", "fetchall", "fetchone"}
_HTTP_CLIENT_RE = re.compile(r"(?:requests|httpx|aiohttp|client|session|http|api|urllib)\.", re.I)
_JS_DEF_RE = re.compile(
    r"(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|"
    r"(?:export\s+)?class\s+([A-Za-z_$][\w$]*)|"
    r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
)
_JS_FN_HEAD_RE = re.compile(
    r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)[^{;\n]*\{"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\(([^)]*)\)(?:\s*:\s*[^=\n]+)?\s*=>\s*\{"
)
_JS_CALL_RE = re.compile(r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)?)\s*\(")
_JS_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "return", "await", "typeof", "new", "function",
}
_JS_AUTHZ_REJECT_RE = re.compile(
    r"(?:throw\s+new\s+\w*(?:Forbidden|Unauthorized|Permission|Auth|HttpException)"
    r"|res\.status\s*\(\s*40[13]\s*\)"
    r"|throw\s+[^;\n]*(?:403|Forbidden|Unauthorized))",
    re.I,
)
_JS_IO_CALL_RE = re.compile(
    r"\b(?:fetch|axios\.\w+|got|undici\.request|(?:db|prisma|pool|knex|sequelize)\.\w+"
    r"|fs\.(?:readFileSync|writeFileSync|promises\.\w+))\s*\(|\.(?:query|execute)\s*\("
)


def resolve_js_imports(text: str, rel: str) -> dict[str, str]:
    imp: dict[str, str] = {}
    base_dir = Path(rel).parent.as_posix()

    def _norm_spec(spec: str) -> str:
        if not spec.startswith("."):
            return spec.replace("/", ".")
        joined = posixpath.normpath(f"{base_dir}/{spec}" if base_dir not in ("", ".") else spec)
        for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
            if joined.endswith(ext):
                joined = joined[: -len(ext)]
                break
        if joined.endswith("/index"):
            joined = joined[:-6]
        return joined.replace("/", ".").strip(".")

    for m in re.finditer(
        r"import\s+\{([^}]+)\}\s+from\s+[\x27\x22]([^\x27\x22]+)[\x27\x22]", text
    ):
        mod = _norm_spec(m.group(2))
        for part in m.group(1).split(","):
            tok = part.strip()
            if not tok:
                continue
            if " as " in tok:
                orig, alias = [x.strip() for x in tok.split(" as ", 1)]
                imp[alias] = f"{mod}.{orig}" if mod else orig
            else:
                imp[tok] = f"{mod}.{tok}" if mod else tok
    for m in re.finditer(
        r"import\s+\*\s+as\s+([A-Za-z_$][\w$]*)\s+from\s+[\x27\x22]([^\x27\x22]+)[\x27\x22]",
        text,
    ):
        imp[m.group(1)] = _norm_spec(m.group(2))
    for m in re.finditer(
        r"import\s+([A-Za-z_$][\w$]*)\s+from\s+[\x27\x22]([^\x27\x22]+)[\x27\x22]", text
    ):
        imp[m.group(1)] = _norm_spec(m.group(2))
    for m in re.finditer(
        r"(?:const|let|var)\s+\{([^}]+)\}\s*=\s*require\s*\(\s*[\x27\x22]([^\x27\x22]+)[\x27\x22]\s*\)",
        text,
    ):
        mod = _norm_spec(m.group(2))
        for part in m.group(1).split(","):
            tok = part.strip()
            if not tok:
                continue
            if ":" in tok:
                orig, alias = [x.strip() for x in tok.split(":", 1)]
                imp[alias] = f"{mod}.{orig}" if mod else orig
            else:
                imp[tok] = f"{mod}.{tok}" if mod else tok
    for m in re.finditer(
        r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*require\s*\(\s*[\x27\x22]([^\x27\x22]+)[\x27\x22]\s*\)",
        text,
    ):
        imp[m.group(1)] = _norm_spec(m.group(2))
    return imp


def _extract_brace_body(text: str, open_idx: int) -> str:
    depth = 0
    quote: str | None = None
    i = open_idx
    n = len(text)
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
        if ch in ("'", '"', "`"):
            quote = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx : i + 1]
        i += 1
    return text[open_idx : min(n, open_idx + 1200)]


def lang_for_path(path_or_rel: str | Path) -> str:
    ext = Path(path_or_rel).suffix.lower()
    if ext in PY_EXTS:
        return "python"
    if ext in JS_TS_EXTS:
        return "js_ts"
    if ext in GO_EXTS:
        return "go"
    if ext in RS_EXTS:
        return "rust"
    if ext in JAVA_EXTS:
        return "java"
    return ""


@dataclass
class RepoIndex:
    root: str
    files_indexed: int
    cache_hits: int
    defined_symbols: dict[str, list[str]]
    all_symbols: set[str]
    call_edges: dict[str, list[str]]
    authz_helpers: set[str]
    io_helpers: set[str]
    authz_helpers_fqn: set[str] = field(default_factory=set)
    io_helpers_fqn: set[str] = field(default_factory=set)
    module_symbols: dict[str, set[str]] = field(default_factory=dict)
    authz_helpers_by_lang: dict[str, set[str]] = field(default_factory=dict)
    io_helpers_by_lang: dict[str, set[str]] = field(default_factory=dict)
    module_langs: dict[str, set[str]] = field(default_factory=dict)
    sink_helpers_by_lang: dict[str, dict[str, tuple[int, str, str]]] = field(default_factory=dict)
    sanitizer_helpers_by_lang: dict[str, set[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.module_langs and self.defined_symbols:
            for rel in self.defined_symbols:
                lg = lang_for_path(rel)
                if lg:
                    self.module_langs.setdefault(rel_to_module(rel), set()).add(lg)
        if not self.authz_helpers_by_lang and self.authz_helpers_fqn:
            for fqn in self.authz_helpers_fqn:
                mod = fqn.rsplit(".", 1)[0]
                langs = self.module_langs.get(mod, set())
                if len(langs) == 1:
                    self.authz_helpers_by_lang.setdefault(next(iter(langs)), set()).add(fqn)
        if not self.io_helpers_by_lang and self.io_helpers_fqn:
            for fqn in self.io_helpers_fqn:
                mod = fqn.rsplit(".", 1)[0]
                langs = self.module_langs.get(mod, set())
                if len(langs) == 1:
                    self.io_helpers_by_lang.setdefault(next(iter(langs)), set()).add(fqn)

    def io_helpers_for_lang(self, lang: str) -> frozenset[str]:
        fqns = self.io_helpers_by_lang.get(lang, set())
        if not fqns:
            return frozenset()
        lang_mods = {
            m: syms
            for m, syms in self.module_symbols.items()
            if lang in self.module_langs.get(m, set())
        }
        shorts = {x.rsplit(".", 1)[-1] for x in fqns}
        unambiguous = {
            s
            for s in shorts
            if all(f"{m}.{s}" in fqns for m, syms in lang_mods.items() if s in syms)
        }
        return frozenset(fqns) | unambiguous

    def authz_helpers_for_lang(self, lang: str) -> frozenset[str]:
        return frozenset(self.authz_helpers_by_lang.get(lang, set()))

    def sink_helpers_for_lang(self, lang: str) -> dict[str, tuple[int, str, str]]:
        return dict(self.sink_helpers_by_lang.get(lang, {}))

    def sanitizer_helpers_for_lang(self, lang: str) -> frozenset[str]:
        return frozenset(self.sanitizer_helpers_by_lang.get(lang, set()))


def rel_to_module(rel: str) -> str:
    parts = list(Path(rel).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else "__main__"


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _extract_imports(tree: ast.AST, cur_module: str = "") -> dict[str, str]:
    imp: dict[str, str] = {}
    mod_parts = cur_module.split(".") if cur_module else []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for al in node.names:
                imp[al.asname or al.name.split(".")[0]] = al.name
        elif isinstance(node, ast.ImportFrom):
            base_mod = node.module or ""
            if node.level > 0 and mod_parts:
                up = mod_parts[: -node.level] if node.level <= len(mod_parts) else []
                base_mod = ".".join([*up, base_mod]) if base_mod else ".".join(up)
            if not base_mod:
                continue
            for al in node.names:
                if al.name != "*":
                    imp[al.asname or al.name] = f"{base_mod}.{al.name}"
    return imp


def _is_authz_http_reject(call: ast.Call) -> bool:
    code_val: int | None = None
    if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, int):
        code_val = call.args[0].value
    for kw in call.keywords:
        if kw.arg in {"status_code", "code"}:
            if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, int):
                code_val = kw.value.value
            elif isinstance(kw.value, ast.Attribute):
                aname = kw.value.attr
                if "401" in aname or "403" in aname:
                    return True
                if any(c in aname for c in ("400", "404", "409", "422", "500")):
                    return False
    if code_val is not None:
        return code_val in {401, 403}
    dump = ast.dump(call)
    return bool(re.search(r"(?:401|403|forbidden|unauthorized|permission|auth|denied)", dump, re.I))


def _index_python(text: str, cur_module: str = "") -> dict[str, Any]:
    try:
        tree = gate_common.parse_python_ast(text)
    except SyntaxError:
        return {"symbols": [], "calls": {}, "authz": [], "io": [], "imports": {}}
    imports = _extract_imports(tree, cur_module)
    symbols: list[str] = []
    calls: dict[str, list[str]] = {}
    authz: list[str] = []
    io_fns: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            symbols.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(node.name)
            callees: set[str] = set()
            has_strict_auth = any(_AUTHZ_RE.search(a.arg) for a in node.args.args)
            has_soft_auth = any(_AUTHZ_SOFT_RE.search(a.arg) for a in node.args.args)
            has_auth_reject = False
            has_io = False
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    cn = _dotted(sub.func)
                    if cn:
                        callees.add(cn)
                        short = cn.rsplit(".", 1)[-1]
                        if (short == "abort" or "HTTPException" in cn) and _is_authz_http_reject(
                            sub
                        ):
                            has_auth_reject = True
                        if short in _DB_IO_ATTRS or (
                            short in {"get", "post", "put", "delete", "patch", "request"}
                            and _HTTP_CLIENT_RE.search(cn)
                        ):
                            has_io = True
                elif isinstance(sub, ast.Raise) and sub.exc is not None:
                    exc_node = sub.exc.func if isinstance(sub.exc, ast.Call) else sub.exc
                    exc_name = _dotted(exc_node)
                    if "HTTPException" in exc_name and isinstance(sub.exc, ast.Call):
                        if _is_authz_http_reject(sub.exc):
                            has_auth_reject = True
                    elif any(
                        k in exc_name
                        for k in ("Permission", "Forbidden", "Auth")
                    ):
                        has_auth_reject = True
                elif isinstance(sub, ast.Name):
                    if _AUTHZ_RE.search(sub.id):
                        has_strict_auth = True
                    if _AUTHZ_SOFT_RE.search(sub.id):
                        has_soft_auth = True
            if callees:
                calls[node.name] = sorted(callees)
            if has_auth_reject and (
                has_strict_auth or (has_soft_auth and _AUTHZ_FN_RE.search(node.name))
            ):
                authz.append(node.name)
            if has_io:
                io_fns.append(node.name)
    return {
        "symbols": sorted(set(symbols)),
        "calls": calls,
        "authz": sorted(set(authz)),
        "io": sorted(set(io_fns)),
        "imports": imports,
    }


def _index_js_ts(text: str, rel: str = "") -> dict[str, Any]:
    syms = {g for m in _JS_DEF_RE.finditer(text) for g in m.groups() if g}
    imports = resolve_js_imports(text, rel)
    calls: dict[str, list[str]] = {}
    authz: list[str] = []
    io_fns: list[str] = []
    for m in _JS_FN_HEAD_RE.finditer(text):
        fname = m.group(1) or m.group(3)
        params = m.group(2) if m.group(1) else (m.group(4) or "")
        if not fname:
            continue
        syms.add(fname)
        body = _extract_brace_body(text, m.end() - 1)
        callees = sorted(
            {
                cm.group(1)
                for cm in _JS_CALL_RE.finditer(body)
                if cm.group(1).split(".")[0] not in _JS_KEYWORDS and cm.group(1) != fname
            }
        )
        if callees:
            calls[fname] = callees
        blob = params + "\n" + body
        has_strict_auth = bool(
            _AUTHZ_RE.search(blob)
            or re.search(r"\b(?:req\.user|currentUser|userId|ownerId|tenantId)\b", blob)
        )
        has_soft_auth = bool(_AUTHZ_SOFT_RE.search(blob))
        if _JS_AUTHZ_REJECT_RE.search(body) and (
            has_strict_auth or (has_soft_auth and _AUTHZ_FN_RE.search(fname))
        ):
            authz.append(fname)
        if _JS_IO_CALL_RE.search(body):
            io_fns.append(fname)
    return {
        "symbols": sorted(syms),
        "calls": calls,
        "authz": sorted(set(authz)),
        "io": sorted(set(io_fns)),
        "imports": imports,
    }


_GO_TYPE_RE = re.compile(r"\btype\s+([A-Za-z_]\w*)\s+(?:struct|interface)\b")
_GO_FN_RE = re.compile(
    r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(([^)]*)\)[^{;\n]*\{"
)
_GO_CALL_RE = re.compile(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(")
_GO_AUTHZ_REJECT_RE = re.compile(
    r"(?:StatusForbidden|StatusUnauthorized|ErrUnauthorized|ErrForbidden|\b40[13]\b)",
    re.I,
)
_GO_IO_CALL_RE = re.compile(
    r"\b(?:db|sql|tx|stmt|conn|pool|http|client|httpClient|os)\.\w+\s*\("
    r"|\.(?:Query|QueryRow|QueryContext|QueryRowContext|Exec|ExecContext|PrepareContext)\s*\("
)
_RS_TYPE_RE = re.compile(r"\b(?:struct|enum|trait)\s+([A-Za-z_]\w*)\b")
_RS_FN_RE = re.compile(
    r"(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)\s*(?:<[^>]*>)?\s*\(([^)]*)\)[^{;]*\{"
)
_RS_CALL_RE = re.compile(r"\b([A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)?)\s*\(")
_RS_AUTHZ_REJECT_RE = re.compile(
    r"(?:StatusCode::FORBIDDEN|StatusCode::UNAUTHORIZED|Forbidden|Unauthorized|\b40[13]\b)",
    re.I,
)
_RS_IO_CALL_RE = re.compile(
    r"\b(?:sqlx::\w+|reqwest::\w+|std::fs::\w+)\s*\(|\.(?:fetch_all|fetch_one|execute|send)\s*\("
)


def resolve_go_imports(text: str) -> dict[str, str]:
    imp: dict[str, str] = {}
    for m in re.finditer(r"^\s*import\s+(?:([A-Za-z_]\w*|\.|_)\s+)?\"([^\"]+)\"", text, re.M):
        alias, path = m.group(1), m.group(2)
        if alias in {".", "_"}:
            continue
        pkg = path.rsplit("/", 1)[-1]
        imp[alias or pkg] = path
    for gm in re.finditer(r"\bimport\s*\(([^)]*)\)", text, re.S):
        for ln in re.split(r"[;\n]", gm.group(1)):
            sm = re.match(r"^\s*(?:([A-Za-z_]\w*|\.|_)\s+)?\"([^\"]+)\"", ln)
            if not sm:
                continue
            alias, path = sm.group(1), sm.group(2)
            if alias in {".", "_"}:
                continue
            pkg = path.rsplit("/", 1)[-1]
            imp[alias or pkg] = path
    return imp


def resolve_rust_imports(text: str) -> dict[str, str]:
    imp: dict[str, str] = {}

    def _norm_prefix(raw_p: str) -> str:
        parts = [p for p in raw_p.strip().split("::") if p and p not in {"crate", "self", "super"}]
        return ".".join(parts)

    for m in re.finditer(r"^\s*(?:pub\s+)?use\s+([^;\n]+);", text, re.M):
        stmt = m.group(1).strip()
        if "{" in stmt and "}" in stmt:
            bm = re.match(r"^(.*?)::\{([^}]+)\}$", stmt)
            if not bm:
                continue
            base = _norm_prefix(bm.group(1))
            for item in bm.group(2).split(","):
                tok = item.strip()
                if not tok or tok == "*":
                    continue
                if " as " in tok:
                    orig, alias = [x.strip() for x in tok.split(" as ", 1)]
                    if orig == "self":
                        if base:
                            imp[alias] = base
                    else:
                        sub = _norm_prefix(orig)
                        imp[alias] = f"{base}.{sub}" if base else sub
                else:
                    if tok == "self":
                        if base:
                            imp[base.rsplit(".", 1)[-1]] = base
                    else:
                        sub = _norm_prefix(tok)
                        imp[tok.rsplit("::", 1)[-1]] = f"{base}.{sub}" if base else sub
        elif " as " in stmt:
            orig, alias = [x.strip() for x in stmt.split(" as ", 1)]
            norm = _norm_prefix(orig)
            if norm:
                imp[alias] = norm
        else:
            norm = _norm_prefix(stmt)
            if norm and not norm.endswith("*"):
                imp[norm.rsplit(".", 1)[-1]] = norm
    return imp


def _ts_text(raw_b: bytes, node: Any) -> str:
    return raw_b[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _index_go(text: str, rel: str = "") -> dict[str, Any]:
    syms: set[str] = {m.group(1) for m in _GO_TYPE_RE.finditer(text)}
    calls: dict[str, list[str]] = {}
    authz: list[str] = []
    io_fns: list[str] = []
    imports: dict[str, str] = {}
    used_ts = False
    try:
        import tree_sitter
        import tree_sitter_go as tsgo

        parser = tree_sitter.Parser(tree_sitter.Language(tsgo.language()))
        raw_b = text.encode("utf-8")
        root_node = parser.parse(raw_b).root_node
        used_ts = True

        def _walk_go(n: Any) -> None:
            if n.type == "type_spec":
                nm = n.child_by_field_name("name")
                if nm:
                    syms.add(_ts_text(raw_b, nm))
            elif n.type == "import_spec":
                path_n = n.child_by_field_name("path")
                alias_n = n.child_by_field_name("name")
                if path_n:
                    pkg = _ts_text(raw_b, path_n).strip('"').rsplit("/", 1)[-1]
                    key = _ts_text(raw_b, alias_n) if alias_n else pkg
                    if key and key not in {".", "_"}:
                        imports[key] = pkg
            elif n.type in {"function_declaration", "method_declaration"}:
                nm = n.child_by_field_name("name")
                body_n = n.child_by_field_name("body")
                params_n = n.child_by_field_name("parameters")
                if nm and body_n:
                    fname = _ts_text(raw_b, nm)
                    syms.add(fname)
                    body = _ts_text(raw_b, body_n)
                    params = _ts_text(raw_b, params_n) if params_n else ""
                    _classify_go_fn(fname, params, body, calls, authz, io_fns)
                    return
            for ch in n.children:
                _walk_go(ch)

        _walk_go(root_node)
    except Exception:
        used_ts = False
    if not used_ts:
        imports.update(resolve_go_imports(text))
        for m in _GO_FN_RE.finditer(text):
            fname, params = m.group(1), m.group(2)
            syms.add(fname)
            body = _extract_brace_body(text, m.end() - 1)
            _classify_go_fn(fname, params, body, calls, authz, io_fns)
    return {
        "symbols": sorted(syms),
        "calls": calls,
        "authz": sorted(set(authz)),
        "io": sorted(set(io_fns)),
        "imports": imports,
    }


def _classify_go_fn(
    fname: str,
    params: str,
    body: str,
    calls: dict[str, list[str]],
    authz: list[str],
    io_fns: list[str],
) -> None:
    callees = sorted(
        {
            cm.group(1)
            for cm in _GO_CALL_RE.finditer(body)
            if cm.group(1).split(".")[0] not in {"if", "for", "switch", "return", "func"}
            and cm.group(1) != fname
        }
    )
    if callees:
        calls[fname] = callees
    blob = params + "\n" + body
    if _GO_AUTHZ_REJECT_RE.search(body) and (
        _AUTHZ_RE.search(blob) or (_AUTHZ_SOFT_RE.search(blob) and _AUTHZ_FN_RE.search(fname))
    ):
        authz.append(fname)
    if _GO_IO_CALL_RE.search(body):
        io_fns.append(fname)


def _index_rust(text: str, rel: str = "") -> dict[str, Any]:
    syms: set[str] = {m.group(1) for m in _RS_TYPE_RE.finditer(text)}
    calls: dict[str, list[str]] = {}
    authz: list[str] = []
    io_fns: list[str] = []
    used_ts = False
    try:
        import tree_sitter
        import tree_sitter_rust as tsrs

        parser = tree_sitter.Parser(tree_sitter.Language(tsrs.language()))
        raw_b = text.encode("utf-8")
        root_node = parser.parse(raw_b).root_node
        used_ts = True

        def _walk_rs(n: Any) -> None:
            if n.type in {"struct_item", "enum_item", "trait_item"}:
                nm = n.child_by_field_name("name")
                if nm:
                    syms.add(_ts_text(raw_b, nm))
            elif n.type == "function_item":
                nm = n.child_by_field_name("name")
                body_n = n.child_by_field_name("body")
                params_n = n.child_by_field_name("parameters")
                if nm and body_n:
                    fname = _ts_text(raw_b, nm)
                    syms.add(fname)
                    body = _ts_text(raw_b, body_n)
                    params = _ts_text(raw_b, params_n) if params_n else ""
                    _classify_rs_fn(fname, params, body, calls, authz, io_fns)
                    return
            for ch in n.children:
                _walk_rs(ch)

        _walk_rs(root_node)
    except Exception:
        used_ts = False
    if not used_ts:
        for m in _RS_FN_RE.finditer(text):
            fname, params = m.group(1), m.group(2)
            syms.add(fname)
            body = _extract_brace_body(text, m.end() - 1)
            _classify_rs_fn(fname, params, body, calls, authz, io_fns)
    return {
        "symbols": sorted(syms),
        "calls": calls,
        "authz": sorted(set(authz)),
        "io": sorted(set(io_fns)),
        "imports": resolve_rust_imports(text),
    }


def _classify_rs_fn(
    fname: str,
    params: str,
    body: str,
    calls: dict[str, list[str]],
    authz: list[str],
    io_fns: list[str],
) -> None:
    callees = sorted(
        {
            cm.group(1).replace("::", ".")
            for cm in _RS_CALL_RE.finditer(body)
            if cm.group(1).split(".")[0] not in {"if", "for", "while", "match", "return", "fn"}
            and cm.group(1) != fname
        }
    )
    if callees:
        calls[fname] = callees
    blob = params + "\n" + body
    if _RS_AUTHZ_REJECT_RE.search(body) and (
        _AUTHZ_RE.search(blob) or (_AUTHZ_SOFT_RE.search(blob) and _AUTHZ_FN_RE.search(fname))
    ):
        authz.append(fname)
    if _RS_IO_CALL_RE.search(body):
        io_fns.append(fname)


_JAVA_TYPE_RE = re.compile(r"\b(?:class|interface|record|enum)\s+([A-Za-z_]\w*)\b")
_JAVA_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", re.M)
_JAVA_FN_RE = re.compile(
    r"(?:public|private|protected)\s+(?:static\s+)?(?:synchronized\s+)?"
    r"[\w<>\[\], ?]+\s+([A-Za-z_]\w*)\s*\(([^)]*)\)[^{;]*\{"
)
_JAVA_CALL_RE = re.compile(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(")
_JAVA_AUTHZ_REJECT_RE = re.compile(
    r"(?:AccessDeniedException|HttpStatus\.(?:FORBIDDEN|UNAUTHORIZED)"
    r"|SecurityContextHolder|@PreAuthorize|@Secured|@RolesAllowed|\b40[13]\b)",
    re.I,
)
_JAVA_IO_CALL_RE = re.compile(
    r"\b(?:jdbcTemplate|entityManager|restTemplate|webClient|\w+Repository|\w+Repo)\.\w+\s*\("
    r"|\.(?:executeQuery|executeUpdate|save|findBy\w+|deleteBy\w+)\s*\("
)


def _index_java(text: str, rel: str = "") -> dict[str, Any]:
    syms: set[str] = {m.group(1) for m in _JAVA_TYPE_RE.finditer(text)}
    imports: dict[str, str] = {}
    for im in _JAVA_IMPORT_RE.finditer(text):
        fq = im.group(1)
        imports[fq.rsplit(".", 1)[-1]] = fq
    calls: dict[str, list[str]] = {}
    authz: list[str] = []
    io_fns: list[str] = []
    used_ts = False
    try:
        import tree_sitter
        import tree_sitter_java as tsjava

        parser = tree_sitter.Parser(tree_sitter.Language(tsjava.language()))
        raw_b = text.encode("utf-8")
        root_node = parser.parse(raw_b).root_node
        used_ts = True

        def _walk_java(n: Any) -> None:
            if n.type in {
                "class_declaration", "interface_declaration",
                "record_declaration", "enum_declaration",
            }:
                nm = n.child_by_field_name("name")
                if nm:
                    syms.add(_ts_text(raw_b, nm))
            elif n.type == "method_declaration":
                nm = n.child_by_field_name("name")
                body_n = n.child_by_field_name("body")
                params_n = n.child_by_field_name("parameters")
                if nm and body_n:
                    fname = _ts_text(raw_b, nm)
                    syms.add(fname)
                    body = _ts_text(raw_b, body_n)
                    params = _ts_text(raw_b, params_n) if params_n else ""
                    _classify_java_fn(fname, params, body, calls, authz, io_fns)
                    return
            for ch in n.children:
                _walk_java(ch)

        _walk_java(root_node)
    except Exception:
        used_ts = False
    if not used_ts:
        for m in _JAVA_FN_RE.finditer(text):
            fname, params = m.group(1), m.group(2)
            syms.add(fname)
            body = _extract_brace_body(text, m.end() - 1)
            _classify_java_fn(fname, params, body, calls, authz, io_fns)
    return {
        "symbols": sorted(syms),
        "calls": calls,
        "authz": sorted(set(authz)),
        "io": sorted(set(io_fns)),
        "imports": imports,
    }


def _classify_java_fn(
    fname: str,
    params: str,
    body: str,
    calls: dict[str, list[str]],
    authz: list[str],
    io_fns: list[str],
) -> None:
    callees = sorted(
        {
            cm.group(1)
            for cm in _JAVA_CALL_RE.finditer(body)
            if cm.group(1).split(".")[0] not in {"if", "for", "while", "switch", "catch", "return"}
            and cm.group(1) != fname
        }
    )
    if callees:
        calls[fname] = callees
    blob = params + "\n" + body
    if _JAVA_AUTHZ_REJECT_RE.search(blob) and (
        _AUTHZ_RE.search(blob) or (_AUTHZ_SOFT_RE.search(blob) and _AUTHZ_FN_RE.search(fname))
    ):
        authz.append(fname)
    if _JAVA_IO_CALL_RE.search(body):
        io_fns.append(fname)


def _cache_file_for(root: Path) -> Path:
    key = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / "dev_skills_cache" / f"dev_skills_idx_{key}.json"


_LAST_PRUNE_MONOTONIC: dict[str, float] = {}


def prune_stale_cache_files(
    cache_dir: Path | None = None,
    *,
    ttl_seconds: float = CACHE_TTL_SECONDS,
    exclude: Path | None = None,
) -> int:
    target_dir = cache_dir or Path(tempfile.gettempdir())
    cutoff = time.time() - ttl_seconds
    exclude_name = exclude.name if exclude is not None else None
    removed = 0
    try:
        with os.scandir(target_dir) as it:
            for entry in it:
                name = entry.name
                if not (name.startswith("dev_skills_idx_") and name.endswith(".json")):
                    continue
                if exclude_name is not None and name == exclude_name:
                    continue
                try:
                    if entry.stat().st_mtime < cutoff:
                        Path(entry.path).unlink(missing_ok=True)
                        removed += 1
                except OSError:
                    continue
    except OSError:
        return removed
    return removed


def _resolve_callee(
    callee: str, mod: str, imports: dict[str, str], mod_syms: dict[str, set[str]]
) -> list[str]:
    head = callee.split(".")[0]
    out: list[str] = []
    if head in imports:
        base_imp = imports[head]
        rest = callee[len(head):]
        out.append(base_imp + rest)
    if callee in mod_syms.get(mod, set()):
        out.append(f"{mod}.{callee}")
    if not out:
        out.append(callee)
    return out


def build_repo_index(
    target: Path,
    *,
    use_cache: bool = True,
    only_files: list[Path] | None = None,
    cache_only: bool = False,
) -> RepoIndex:
    root = target.resolve()
    ctx = gate_common.get_active_scan_context()
    ctx_key = (
        root,
        tuple(sorted(str(p.resolve()) for p in only_files)) if only_files is not None else None,
        bool(cache_only),
    )
    if ctx is not None and ctx_key in ctx.repo_indexes:
        return ctx.repo_indexes[ctx_key]
    cache_fp = _cache_file_for(root)
    cache_data: dict[str, dict[str, Any]] = {}
    if use_cache and cache_fp.is_file():
        try:
            if cache_fp.stat().st_mtime < (time.time() - CACHE_TTL_SECONDS):
                cache_fp.unlink(missing_ok=True)
            else:
                loaded = json.loads(cache_fp.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cache_data = loaded
        except (OSError, json.JSONDecodeError):
            cache_data = {}
    if use_cache and cache_only and cache_fp.is_file() and cache_data:
        valid_entries = {}
        for rel, ent in cache_data.items():
            if not isinstance(ent, dict) or ent.get("schema") != CACHE_SCHEMA:
                continue
            fp_c = root / rel
            try:
                st_c = fp_c.stat()
            except OSError:
                valid_entries = {}
                break
            if st_c.st_mtime_ns != ent.get("mtime_ns") or st_c.st_size != ent.get("size"):
                valid_entries = {}
                break
            valid_entries[rel] = ent
        if valid_entries:
            defined_symbols = {}
            all_symbols = set()
            call_edges = {}
            authz_fqn = set()
            io_fqn = set()
            module_symbols = {}
            imports_by_mod = {}
            calls_by_fqn = {}
            for rel, entry in valid_entries.items():
                syms = list(entry.get("symbols", []))
                defined_symbols[rel] = syms
                all_symbols.update(syms)
                mod = rel_to_module(rel)
                module_symbols.setdefault(mod, set()).update(syms)
                imports_by_mod[mod] = dict(entry.get("imports", {}))
                for caller, callees in dict(entry.get("calls", {})).items():
                    call_edges[f"{rel}:{caller}"] = list(callees)
                    calls_by_fqn[f"{mod}.{caller}"] = list(callees)
                for a_fn in entry.get("authz", []):
                    authz_fqn.add(f"{mod}.{a_fn}")
                for i_fn in entry.get("io", []):
                    io_fqn.add(f"{mod}.{i_fn}")
            for _ in range(3):
                changed = False
                for caller_fqn, callees in calls_by_fqn.items():
                    c_mod = caller_fqn.rsplit(".", 1)[0]
                    imps = imports_by_mod.get(c_mod, {})
                    for cl in callees:
                        for resolved in _resolve_callee(cl, c_mod, imps, module_symbols):
                            if resolved in authz_fqn and caller_fqn not in authz_fqn:
                                authz_fqn.add(caller_fqn)
                                changed = True
                            if resolved in io_fqn and caller_fqn not in io_fqn:
                                io_fqn.add(caller_fqn)
                                changed = True
                if not changed:
                    break
            return RepoIndex(
                root=str(root),
                files_indexed=len(valid_entries),
                cache_hits=len(valid_entries),
                defined_symbols=defined_symbols,
                all_symbols=all_symbols,
                call_edges=call_edges,
                authz_helpers={x.rsplit(".", 1)[-1] for x in authz_fqn},
                io_helpers={x.rsplit(".", 1)[-1] for x in io_fqn},
                authz_helpers_fqn=authz_fqn,
                io_helpers_fqn=io_fqn,
                module_symbols=module_symbols,
            )
    files = only_files if only_files is not None else (
        [root] if root.is_file() else gate_common.walk_files_pruned(root, SKIP_DIRS)
    )
    defined_symbols: dict[str, list[str]] = {}
    all_symbols: set[str] = set()
    call_edges: dict[str, list[str]] = {}
    authz_fqn: set[str] = set()
    io_fqn: set[str] = set()
    authz_by_lang: dict[str, set[str]] = {}
    io_by_lang: dict[str, set[str]] = {}
    sinks_by_lang: dict[str, dict[str, tuple[int, str, str]]] = {}
    sanitizers_by_lang: dict[str, set[str]] = {}
    mod_langs: dict[str, set[str]] = {}
    module_symbols: dict[str, set[str]] = {}
    imports_by_mod: dict[str, dict[str, str]] = {}
    calls_by_fqn: dict[tuple[str, str], list[str]] = {}
    new_cache: dict[str, dict[str, Any]] = {}
    hits = 0
    indexed = 0
    for fp in files:
        if not fp.is_file():
            continue
        ext = fp.suffix.lower()
        if ext not in (PY_EXTS | JS_TS_EXTS | GO_EXTS | RS_EXTS | JAVA_EXTS):
            continue
        try:
            st = fp.stat()
        except OSError:
            continue
        rel = fp.name if root.is_file() else fp.relative_to(root).as_posix()
        indexed += 1
        cached = cache_data.get(rel)
        if (
            use_cache
            and isinstance(cached, dict)
            and cached.get("schema") == CACHE_SCHEMA
            and cached.get("mtime_ns") == st.st_mtime_ns
            and cached.get("size") == st.st_size
        ):
            entry = cached
            hits += 1
        elif st.st_size > _MAX_INDEX_BYTES:
            entry = {
                "schema": CACHE_SCHEMA, "sha256": "",
                "mtime_ns": st.st_mtime_ns, "size": st.st_size,
                "symbols": [], "imports": {}, "calls": {},
                "authz": [], "io": [], "sinks": {}, "sanitizers": [],
            }
        else:
            try:
                raw = fp.read_bytes()
            except OSError:
                continue
            digest = hashlib.sha256(raw).hexdigest()
            if (
                use_cache
                and isinstance(cached, dict)
                and cached.get("schema") == CACHE_SCHEMA
                and cached.get("sha256") == digest
            ):
                entry = {**cached, "mtime_ns": st.st_mtime_ns, "size": st.st_size}
                hits += 1
            else:
                text = raw.decode("utf-8", errors="replace")
                cur_mod = rel_to_module(rel)
                if _is_generated_source(text):
                    parsed = {
                        "symbols": [], "imports": {}, "calls": {},
                        "authz": [], "io": [], "sinks": {}, "sanitizers": [],
                    }
                elif ext in PY_EXTS:
                    parsed = _index_python(text, cur_mod)
                else:
                    is_test = _is_test_source_path(rel)
                    if ext in JS_TS_EXTS:
                        parsed = _index_js_ts(text, rel)
                        ir_lang = "js"
                    elif ext in GO_EXTS:
                        parsed = _index_go(text, rel)
                        ir_lang = "go"
                    elif ext in RS_EXTS:
                        parsed = _index_rust(text, rel)
                        ir_lang = "rust"
                    else:
                        parsed = _index_java(text, rel)
                        ir_lang = "java"
                    if not is_test:
                        ir_s = code_ir.analyze_file_dataflow(text, ir_lang)
                        parsed["sinks"] = {k: list(v) for k, v in ir_s.sink_helpers.items()}
                        parsed["sanitizers"] = sorted(ir_s.sanitizer_helpers)
                        if ir_s.authz_helpers:
                            parsed["authz"] = sorted(
                                set(parsed.get("authz", [])) | set(ir_s.authz_helpers)
                            )
                entry = {
                    "schema": CACHE_SCHEMA, "sha256": digest,
                    "mtime_ns": st.st_mtime_ns, "size": st.st_size, **parsed,
                }
        new_cache[rel] = entry
        syms = list(entry.get("symbols", []))
        defined_symbols[rel] = syms
        all_symbols.update(syms)
        mod = rel_to_module(rel)
        lg = lang_for_path(rel)
        if lg:
            mod_langs.setdefault(mod, set()).add(lg)
        module_symbols.setdefault(mod, set()).update(syms)
        imports_by_mod[mod] = dict(entry.get("imports", {}))
        for caller, callees in dict(entry.get("calls", {})).items():
            call_edges[f"{rel}:{caller}"] = list(callees)
            calls_by_fqn[(lg, f"{mod}.{caller}")] = list(callees)
        for a_fn in entry.get("authz", []):
            fqn = f"{mod}.{a_fn}"
            authz_fqn.add(fqn)
            if lg:
                authz_by_lang.setdefault(lg, set()).add(fqn)
        for i_fn in entry.get("io", []):
            fqn = f"{mod}.{i_fn}"
            io_fqn.add(fqn)
            if lg:
                io_by_lang.setdefault(lg, set()).add(fqn)
        if lg and isinstance(entry.get("sinks"), dict):
            lang_sinks = sinks_by_lang.setdefault(lg, {})
            for s_fn, spec in entry["sinks"].items():
                if isinstance(spec, (list, tuple)) and len(spec) == 3:
                    tup = (int(spec[0]), str(spec[1]), str(spec[2]))
                    lang_sinks.setdefault(s_fn, tup)
                    lang_sinks[f"{mod}.{s_fn}"] = tup
        if lg and isinstance(entry.get("sanitizers"), list):
            lang_sans = sanitizers_by_lang.setdefault(lg, set())
            for san_fn in entry["sanitizers"]:
                lang_sans.add(str(san_fn))
                lang_sans.add(f"{mod}.{san_fn}")
    for _ in range(3):
        changed = False
        for (c_lg, caller_fqn), callees in calls_by_fqn.items():
            c_mod = caller_fqn.rsplit(".", 1)[0]
            imps = imports_by_mod.get(c_mod, {})
            for cl in callees:
                for resolved in _resolve_callee(cl, c_mod, imps, module_symbols):
                    if c_lg:
                        if resolved in authz_by_lang.get(c_lg, set()) and (
                            caller_fqn not in authz_by_lang.get(c_lg, set())
                        ):
                            authz_fqn.add(caller_fqn)
                            authz_by_lang.setdefault(c_lg, set()).add(caller_fqn)
                            changed = True
                        if resolved in io_by_lang.get(c_lg, set()) and (
                            caller_fqn not in io_by_lang.get(c_lg, set())
                        ):
                            io_fqn.add(caller_fqn)
                            io_by_lang.setdefault(c_lg, set()).add(caller_fqn)
                            changed = True
        if not changed:
            break
    if use_cache:
        try:
            to_write = {**cache_data, **new_cache} if only_files is not None else new_cache
            cache_fp.parent.mkdir(parents=True, exist_ok=True)
            cache_fp.write_text(json.dumps(to_write), encoding="utf-8")
            cache_key = str(cache_fp.parent)
            now_m = time.monotonic()
            if now_m - _LAST_PRUNE_MONOTONIC.get(cache_key, -300.0) >= 300.0:
                _LAST_PRUNE_MONOTONIC[cache_key] = now_m
                prune_stale_cache_files(cache_fp.parent, exclude=cache_fp)
        except OSError:
            pass
    idx_out = RepoIndex(
        root=str(root),
        files_indexed=indexed,
        cache_hits=hits,
        defined_symbols=defined_symbols,
        all_symbols=all_symbols,
        call_edges=call_edges,
        authz_helpers={x.rsplit(".", 1)[-1] for x in authz_fqn},
        io_helpers={x.rsplit(".", 1)[-1] for x in io_fqn},
        authz_helpers_fqn=authz_fqn,
        io_helpers_fqn=io_fqn,
        module_symbols=module_symbols,
        authz_helpers_by_lang=authz_by_lang,
        io_helpers_by_lang=io_by_lang,
        module_langs=mod_langs,
        sink_helpers_by_lang=sinks_by_lang,
        sanitizer_helpers_by_lang=sanitizers_by_lang,
    )
    if ctx is not None:
        ctx.repo_indexes[ctx_key] = idx_out
    return idx_out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="repo_index")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("target", type=Path, nargs="?", default=Path("."))
    b.add_argument("--no-cache", action="store_true")
    b.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args(argv)
    idx = build_repo_index(args.target, use_cache=not args.no_cache)
    if args.format == "json":
        print(json.dumps({
            "files_indexed": idx.files_indexed,
            "cache_hits": idx.cache_hits,
            "symbols_count": len(idx.all_symbols),
            "authz_helpers_count": len(idx.authz_helpers_fqn),
            "io_helpers_count": len(idx.io_helpers_fqn),
        }))
    else:
        print(
            f"[PASS] repo_index ({idx.files_indexed} files, {idx.cache_hits} cache_hits, "
            f"{len(idx.all_symbols)} symbols, {len(idx.authz_helpers_fqn)} authz)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
