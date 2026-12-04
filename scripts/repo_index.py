from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gate_common

CACHE_SCHEMA = 2
SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules",
    ".pytest_cache", "dist", "build", ".mypy_cache", ".ruff_cache",
}
PY_EXTS = {".py"}
JS_TS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}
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


def _extract_imports(tree: ast.AST) -> dict[str, str]:
    imp: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for al in node.names:
                imp[al.asname or al.name.split(".")[0]] = al.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for al in node.names:
                if al.name != "*":
                    imp[al.asname or al.name] = f"{node.module}.{al.name}"
    return imp


def _index_python(text: str) -> dict[str, Any]:
    try:
        tree = gate_common.parse_python_ast(text)
    except SyntaxError:
        return {"symbols": [], "calls": {}, "authz": [], "io": [], "imports": {}}
    imports = _extract_imports(tree)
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
                        if short == "abort" or "HTTPException" in cn:
                            has_auth_reject = True
                        if short in _DB_IO_ATTRS or (
                            short in {"get", "post", "put", "delete", "patch", "request"}
                            and _HTTP_CLIENT_RE.search(cn)
                        ):
                            has_io = True
                elif isinstance(sub, ast.Raise) and sub.exc is not None:
                    exc_node = sub.exc.func if isinstance(sub.exc, ast.Call) else sub.exc
                    exc_name = _dotted(exc_node)
                    if any(
                        k in exc_name
                        for k in ("Permission", "HTTPException", "Forbidden", "Auth")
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


def _index_js_ts(text: str) -> dict[str, Any]:
    syms = {g for m in _JS_DEF_RE.finditer(text) for g in m.groups() if g}
    return {"symbols": sorted(syms), "calls": {}, "authz": [], "io": [], "imports": {}}


def _cache_file_for(root: Path) -> Path:
    key = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"dev_skills_idx_{key}.json"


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
) -> RepoIndex:
    root = target.resolve()
    cache_fp = _cache_file_for(root)
    cache_data: dict[str, dict[str, Any]] = {}
    if use_cache and cache_fp.is_file():
        try:
            loaded = json.loads(cache_fp.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cache_data = loaded
        except (OSError, json.JSONDecodeError):
            cache_data = {}
    files = only_files if only_files is not None else (
        [root] if root.is_file() else gate_common.walk_files_pruned(root, SKIP_DIRS)
    )
    defined_symbols: dict[str, list[str]] = {}
    all_symbols: set[str] = set()
    call_edges: dict[str, list[str]] = {}
    authz_fqn: set[str] = set()
    io_fqn: set[str] = set()
    module_symbols: dict[str, set[str]] = {}
    imports_by_mod: dict[str, dict[str, str]] = {}
    calls_by_fqn: dict[str, list[str]] = {}
    new_cache: dict[str, dict[str, Any]] = {}
    hits = 0
    indexed = 0
    for fp in files:
        if not fp.is_file():
            continue
        ext = fp.suffix.lower()
        if ext not in PY_EXTS and ext not in JS_TS_EXTS:
            continue
        try:
            st = fp.stat()
            raw = fp.read_bytes()
        except OSError:
            continue
        rel = fp.name if root.is_file() else fp.relative_to(root).as_posix()
        indexed += 1
        digest = hashlib.sha256(raw).hexdigest()
        cached = cache_data.get(rel)
        if (
            use_cache
            and isinstance(cached, dict)
            and cached.get("schema") == CACHE_SCHEMA
            and cached.get("sha256") == digest
        ):
            entry = cached
            hits += 1
        else:
            text = raw.decode("utf-8", errors="replace")
            parsed = _index_python(text) if ext in PY_EXTS else _index_js_ts(text)
            entry = {
                "schema": CACHE_SCHEMA, "sha256": digest,
                "mtime_ns": st.st_mtime_ns, "size": st.st_size, **parsed,
            }
        new_cache[rel] = entry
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
    if use_cache:
        try:
            to_write = {**cache_data, **new_cache} if only_files is not None else new_cache
            cache_fp.write_text(json.dumps(to_write), encoding="utf-8")
        except OSError:
            pass
    return RepoIndex(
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
    )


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
