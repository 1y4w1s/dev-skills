from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import gate_common

SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules",
    ".pytest_cache", "dist", "build", ".mypy_cache", ".ruff_cache",
}
PY_EXTS = {".py"}
JS_TS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"}
_AUTHZ_RE = re.compile(r"(user|owner|tenant|org|role|perm|auth|session|actor)", re.I)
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


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _index_python(text: str) -> dict[str, Any]:
    try:
        tree = gate_common.parse_python_ast(text)
    except SyntaxError:
        return {"symbols": [], "calls": {}, "authz": [], "io": []}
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
            has_auth_tok = any(_AUTHZ_RE.search(a.arg) for a in node.args.args)
            has_reject = False
            has_io = False
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    cn = _dotted(sub.func)
                    if cn:
                        short = cn.rsplit(".", 1)[-1]
                        callees.add(short)
                        if short == "abort" or "HTTPException" in cn:
                            has_reject = True
                        if short in _DB_IO_ATTRS or (
                            short in {"get", "post", "put", "delete", "patch", "request"}
                            and _HTTP_CLIENT_RE.search(cn)
                        ):
                            has_io = True
                elif isinstance(sub, ast.Raise):
                    has_reject = True
                elif isinstance(sub, ast.Name) and _AUTHZ_RE.search(sub.id):
                    has_auth_tok = True
            if callees:
                calls[node.name] = sorted(callees)
            if has_auth_tok and has_reject:
                authz.append(node.name)
            if has_io:
                io_fns.append(node.name)
    return {
        "symbols": sorted(set(symbols)),
        "calls": calls,
        "authz": sorted(set(authz)),
        "io": sorted(set(io_fns)),
    }


def _index_js_ts(text: str) -> dict[str, Any]:
    syms = {g for m in _JS_DEF_RE.finditer(text) for g in m.groups() if g}
    return {"symbols": sorted(syms), "calls": {}, "authz": [], "io": []}


def _cache_file_for(root: Path) -> Path:
    key = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"dev_skills_idx_{key}.json"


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
    authz_helpers: set[str] = set()
    io_helpers: set[str] = set()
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
        except OSError:
            continue
        rel = fp.name if root.is_file() else fp.relative_to(root).as_posix()
        indexed += 1
        cached = cache_data.get(rel)
        if (
            use_cache
            and isinstance(cached, dict)
            and cached.get("mtime_ns") == st.st_mtime_ns
            and cached.get("size") == st.st_size
        ):
            entry = cached
            hits += 1
        else:
            try:
                raw = fp.read_bytes()
            except OSError:
                continue
            digest = hashlib.sha256(raw).hexdigest()
            if use_cache and isinstance(cached, dict) and cached.get("sha256") == digest:
                entry = {**cached, "mtime_ns": st.st_mtime_ns, "size": st.st_size}
                hits += 1
            else:
                text = raw.decode("utf-8", errors="replace")
                parsed = _index_python(text) if ext in PY_EXTS else _index_js_ts(text)
                entry = {"sha256": digest, "mtime_ns": st.st_mtime_ns, "size": st.st_size, **parsed}
        new_cache[rel] = entry
        syms = list(entry.get("symbols", []))
        defined_symbols[rel] = syms
        all_symbols.update(syms)
        for caller, callees in dict(entry.get("calls", {})).items():
            call_edges[f"{rel}:{caller}"] = list(callees)
        authz_helpers.update(entry.get("authz", []))
        io_helpers.update(entry.get("io", []))
    if use_cache:
        try:
            cache_fp.write_text(json.dumps(new_cache), encoding="utf-8")
        except OSError:
            pass
    return RepoIndex(
        root=str(root),
        files_indexed=indexed,
        cache_hits=hits,
        defined_symbols=defined_symbols,
        all_symbols=all_symbols,
        call_edges=call_edges,
        authz_helpers=authz_helpers,
        io_helpers=io_helpers,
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
            "authz_helpers_count": len(idx.authz_helpers),
            "io_helpers_count": len(idx.io_helpers),
        }))
    else:
        print(
            f"[PASS] repo_index ({idx.files_indexed} files, {idx.cache_hits} cache_hits, "
            f"{len(idx.all_symbols)} symbols, {len(idx.authz_helpers)} authz)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
