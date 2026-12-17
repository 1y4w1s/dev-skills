from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import gate_common

CONTRACT_RULE_IDS = (
    "CONTRACT_ENV_UNDECLARED",
    "CONTRACT_API_PATH_MISMATCH",
    "CONTRACT_SCHEMA_FIELD_DRIFT",
    "CONTRACT_DECODE_ERROR",
    "CONTRACT_ARCH_BOUNDARY_VIOLATION",
)

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
    ".turbo",
    "coverage",
    "target",
    "dist",
    "build",
    "tests",
    "test",
    "__tests__",
    "examples",
}

CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
STD_ENV_IGNORE = {
    "PATH",
    "HOME",
    "USERPROFILE",
    "TEMP",
    "TMP",
    "TMPDIR",
    "CI",
    "NODE_ENV",
    "PWD",
    "SHELL",
    "TERM",
    "LANG",
    "LC_ALL",
    "PYTHONPATH",
    "VIRTUAL_ENV",
}
STD_ENV_PREFIXES = ("GITHUB_", "DEV_SKILLS_", "PYTEST_", "NPM_", "CARGO_", "GO")

PY_ENV_RE = re.compile(
    r"""\b(?:os\.getenv|os\.environ\.get)\s*\(\s*['"]([A-Z][A-Z0-9_]{1,})['"]"""
    r"""|\bos\.environ\s*\[\s*['"]([A-Z][A-Z0-9_]{1,})['"]\s*\]"""
)
JS_ENV_RE = re.compile(r"\b(?:process\.env|import\.meta\.env)\.([A-Z][A-Z0-9_]{1,})\b")

PY_ROUTE_RE = re.compile(
    r"""@(?:app|router)\.(?:get|post|put|patch|delete)\s*\(\s*['"](/api/[^'"]+)['"]"""
)
JS_ROUTE_RE = re.compile(
    r"""\b(?:app|router)\.(?:get|post|put|patch|delete)\s*\(\s*['"](/api/[^'"]+)['"]"""
)
FE_API_RE = re.compile(
    r"""\b(?:fetch|axios\.(?:get|post|put|patch|delete))\s*\(\s*['"`](/api/[^'"`?]+)"""
)
_API_ROUTER_PREFIX_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*APIRouter\s*\([^)]*\bprefix\s*=\s*['\"](/api[^'\"]*)['\"]"
)
_ROUTER_DECORATOR_RE = re.compile(
    r"@([A-Za-z_][A-Za-z0-9_]*)\.(?:get|post|put|patch|delete)\s*\(\s*['\"](/[^'\"]*)['\"]"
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
        avail = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale {lang!r} not found in {base}. Available: {avail}")
    return json.loads(target.read_text(encoding="utf-8"))


def _norm_api_path(path_str: str) -> str:
    clean = path_str.split("?", 1)[0].rstrip("/") or "/"
    clean = re.sub(r"\$\{[^}]+\}", "{p}", clean)
    clean = re.sub(r"\{[^}]+\}", "{p}", clean)
    clean = re.sub(r":[A-Za-z_][A-Za-z0-9_]*", "{p}", clean)
    return clean


def _load_arch_forbid_rules(root: Path) -> list[tuple[str, str]]:
    manifest = root / ".dev-skills-arch.json"
    if not manifest.is_file():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    rules: list[tuple[str, str]] = []
    for item in data.get("forbid_imports", []):
        if not isinstance(item, dict):
            continue
        src = str(item.get("from", "")).strip().replace("\\", "/").lstrip("./")
        dst = str(item.get("to", "")).strip().replace("\\", "/").lstrip("./")
        if src and dst:
            rules.append((src, dst))
    return rules


def _matches_prefix(path_norm: str, prefix: str) -> bool:
    p = prefix.rstrip("/")
    return path_norm == p or path_norm.startswith(p + "/")


def _extract_import_targets(raw: str, ext: str) -> list[tuple[int, str]]:
    targets: list[tuple[int, str]] = []
    if ext == ".py":
        for idx, ln in enumerate(raw.splitlines(), start=1):
            m_from = re.match(r"^\s*from\s+([A-Za-z_][A-Za-z0-9_.]*)\s+import\b", ln)
            if m_from:
                targets.append((idx, m_from.group(1).replace(".", "/")))
                continue
            m_imp = re.match(r"^\s*import\s+([A-Za-z_][A-Za-z0-9_.,\s]*)", ln)
            if m_imp:
                for mod in m_imp.group(1).split(","):
                    mod_name = mod.strip().split()[0] if mod.strip() else ""
                    if mod_name:
                        targets.append((idx, mod_name.replace(".", "/")))
    else:
        pat_js = (
            r"\b(?:import\s+[^;]*?\s+from\s+|import\s+|require\s*\(\s*)"
            r"""['"]([^'"]+)['"]"""
        )
        for idx, ln in enumerate(raw.splitlines(), start=1):
            for m in re.finditer(pat_js, ln):
                targets.append((idx, m.group(1).replace("\\", "/")))
    return targets


def _load_openapi_schemas(root: Path) -> dict[str, dict[str, Any]]:
    for name in ("openapi.json", "docs/openapi.json", "api/openapi.json"):
        fp = root / name
        if not fp.is_file():
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        schemas = (data.get("components") or {}).get("schemas")
        if isinstance(schemas, dict):
            return {str(k): v for k, v in schemas.items() if isinstance(v, dict)}
    return {}


def _extract_ts_interfaces(raw: str) -> dict[str, tuple[int, dict[str, tuple[str, bool]]]]:
    out: dict[str, tuple[int, dict[str, tuple[str, bool]]]] = {}
    pat = re.compile(
        r"\b(?:export\s+)?(?:interface\s+([A-Za-z_][A-Za-z0-9_]*)\s*"
        r"|type\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*)\{([^}]*)\}",
        re.S,
    )
    for m in pat.finditer(raw):
        name = m.group(1) or m.group(2) or ""
        body = m.group(3) or ""
        ln = 1 + raw[: m.start()].count("\n")
        fields: dict[str, tuple[str, bool]] = {}
        for fln in body.splitlines():
            fm = re.match(
                r"^\s*(?:readonly\s+)?([A-Za-z_][A-Za-z0-9_]*)(\?)?\s*:\s*([^;,\n]+)",
                fln.strip(),
            )
            if fm:
                fields[fm.group(1)] = (fm.group(3).strip().lower(), bool(fm.group(2)))
        if name and fields:
            out[name] = (ln, fields)
    return out


_OAPI_TS_TYPE_MAP = {
    "string": {"string"},
    "integer": {"number", "bigint"},
    "number": {"number", "bigint"},
    "boolean": {"boolean"},
    "array": {"array"},
}


def _check_openapi_ts_drift(
    schemas: dict[str, dict[str, Any]],
    ts_interfaces: dict[str, tuple[str, int, dict[str, tuple[str, bool]]]],
    messages: dict[str, str],
) -> list[Finding]:
    out: list[Finding] = []
    for sname, sdef in schemas.items():
        if sname not in ts_interfaces:
            continue
        rel_str, ln, ts_fields = ts_interfaces[sname]
        props = sdef.get("properties")
        if not isinstance(props, dict):
            continue
        required = set(sdef.get("required") or [])
        for pname, pdef in props.items():
            if not isinstance(pdef, dict):
                continue
            if pname not in ts_fields:
                if pname in required:
                    out.append(
                        Finding(
                            "CONTRACT_SCHEMA_FIELD_DRIFT",
                            "error",
                            rel_str,
                            ln,
                            messages.get("CONTRACT_SCHEMA_FIELD_DRIFT", "Schema field drift"),
                            f"{sname}.{pname} required in OpenAPI but missing in TS type",
                        )
                    )
                continue
            ts_type, is_opt = ts_fields[pname]
            if pname in required and is_opt:
                out.append(
                    Finding(
                        "CONTRACT_SCHEMA_FIELD_DRIFT",
                        "error",
                        rel_str,
                        ln,
                        messages.get("CONTRACT_SCHEMA_FIELD_DRIFT", "Schema field drift"),
                        f"{sname}.{pname} required in OpenAPI but optional in TS type",
                    )
                )
            o_type = str(pdef.get("type") or "").lower()
            allowed = _OAPI_TS_TYPE_MAP.get(o_type)
            if allowed and not any(tok in ts_type for tok in allowed):
                if o_type == "array" and "[]" in ts_type:
                    continue
                out.append(
                    Finding(
                        "CONTRACT_SCHEMA_FIELD_DRIFT",
                        "error",
                        rel_str,
                        ln,
                        messages.get("CONTRACT_SCHEMA_FIELD_DRIFT", "Schema field drift"),
                        f"{sname}.{pname} OpenAPI type {o_type!r} mismatches TS {ts_type!r}",
                    )
                )
    return out


def _load_declared_envs(root: Path) -> tuple[bool, set[str]]:
    env_files = [
        p
        for p in (root / ".env.example", root / ".env.template", root / ".env.sample")
        if p.is_file()
    ]
    if not env_files:
        return False, set()
    declared: set[str] = set()
    read_any = False
    for ef in env_files:
        try:
            lines = ef.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            continue
        read_any = True
        for ln in lines:
            s = ln.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            key = s.split("=", 1)[0].strip()
            if key:
                declared.add(key)
    if not read_any:
        return False, set()
    wrangler = root / "wrangler.toml"
    if wrangler.is_file():
        try:
            wtxt = wrangler.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            wtxt = ""
        for m in re.finditer(r"^\s*([A-Z][A-Z0-9_]+)\s*=", wtxt, re.M):
            declared.add(m.group(1))
    return True, declared


def _is_test_or_fixture(rel: Path) -> bool:
    parts_low = {part.lower() for part in rel.parts[:-1]}
    if parts_low & {"__tests__", "fixtures", "__fixtures__"}:
        return True
    name_low = rel.name.lower()
    return ".test." in name_low or ".spec." in name_low


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    baseline_path: Path | None = None,
    no_suppress: bool = False,
    include_tests: bool = False,
) -> GateReport:
    target = target.resolve()
    locale = load_locale(lang, locales_dir=locales_dir)
    messages: dict[str, str] = locale["messages"]
    if not target.exists():
        return GateReport(
            status="UNKNOWN",
            passed=None,
            scanned_files=0,
            findings=[],
            unknowns=[UnknownItem("CONTRACT_TARGET_NOT_FOUND", target.as_posix(), 0, "missing")],
        )

    if target.is_file():
        files = [(target, Path(target.name))]
    else:
        files = []
        for p in gate_common.walk_files_pruned(target, SKIP_DIRS, exclude_paths=exclude_paths):
            if p.suffix.lower() not in CODE_EXTS:
                continue
            rel = p.relative_to(target)
            if not include_tests and _is_test_or_fixture(rel):
                continue
            files.append((p, rel))
    if not files:
        return GateReport(status="PASS", passed=True, scanned_files=0, findings=[], unknowns=[])

    has_env_manifest, declared_envs = (
        _load_declared_envs(target) if target.is_dir() else (False, set())
    )
    openapi_schemas = _load_openapi_schemas(target) if target.is_dir() else {}
    ts_interfaces: dict[str, tuple[str, int, dict[str, tuple[str, bool]]]] = {}
    arch_rules = _load_arch_forbid_rules(target) if target.is_dir() else []
    backend_routes: set[str] = set()
    fe_calls: list[tuple[str, int, str]] = []
    findings: list[Finding] = []
    unknowns: list[UnknownItem] = []

    for fp, rel in files:
        rel_str = rel.as_posix()
        try:
            raw = fp.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            unknowns.append(
                UnknownItem(
                    "CONTRACT_DECODE_ERROR",
                    rel_str,
                    1,
                    messages.get("CONTRACT_DECODE_ERROR", str(exc)[:120]),
                )
            )
            continue

        ext = fp.suffix.lower()
        if has_env_manifest and (
            ("os.getenv" in raw or "os.environ" in raw)
            if ext == ".py"
            else ("process.env" in raw or "import.meta.env" in raw)
        ):
            pat = PY_ENV_RE if ext == ".py" else JS_ENV_RE
            for m in pat.finditer(raw):
                key = next((g for g in m.groups() if g), "")
                if (
                    not key
                    or key in STD_ENV_IGNORE
                    or key.startswith(STD_ENV_PREFIXES)
                    or key in declared_envs
                ):
                    continue
                ln = 1 + raw[: m.start()].count("\n")
                findings.append(
                    Finding(
                        "CONTRACT_ENV_UNDECLARED",
                        "error",
                        rel_str,
                        ln,
                        messages.get("CONTRACT_ENV_UNDECLARED", "Undeclared env var"),
                        f"env var {key!r} not declared in .env.example/.env.template",
                    )
                )

        if ext == ".py":
            router_prefixes: dict[str, str] = {}
            if "APIRouter" in raw:
                for pm in _API_ROUTER_PREFIX_RE.finditer(raw):
                    router_prefixes[pm.group(1)] = pm.group(2).rstrip("/")
            if "/api/" in raw and "@" in raw:
                for m in PY_ROUTE_RE.finditer(raw):
                    backend_routes.add(_norm_api_path(m.group(1)))
            if router_prefixes:
                for rm in _ROUTER_DECORATOR_RE.finditer(raw):
                    pref = router_prefixes.get(rm.group(1))
                    if pref:
                        sub_p = "" if rm.group(2) == "/" else rm.group(2)
                        backend_routes.add(_norm_api_path(pref + sub_p))
        else:
            for m in JS_ROUTE_RE.finditer(raw):
                backend_routes.add(_norm_api_path(m.group(1)))
        if ext != ".py":
            for m in FE_API_RE.finditer(raw):
                ln = 1 + raw[: m.start()].count("\n")
                fe_calls.append((rel_str, ln, m.group(1)))
            if openapi_schemas and ext in {".ts", ".tsx"}:
                for iname, (iln, ifields) in _extract_ts_interfaces(raw).items():
                    ts_interfaces[iname] = (rel_str, iln, ifields)

        if arch_rules:
            matching_dsts = [dst for src, dst in arch_rules if _matches_prefix(rel_str, src)]
            if matching_dsts:
                for imp_ln, imp_target in _extract_import_targets(raw, ext):
                    norm_imp = imp_target.lstrip("./")
                    for dst in matching_dsts:
                        dst_clean = dst.rstrip("/")
                        if (
                            _matches_prefix(norm_imp, dst_clean)
                            or ("/" + dst_clean + "/") in ("/" + norm_imp + "/")
                        ):
                            findings.append(
                                Finding(
                                    "CONTRACT_ARCH_BOUNDARY_VIOLATION",
                                    "error",
                                    rel_str,
                                    imp_ln,
                                    messages.get(
                                        "CONTRACT_ARCH_BOUNDARY_VIOLATION",
                                        "Forbidden cross-layer import",
                                    ),
                                    f"{rel_str} imports forbidden layer {dst!r} via {imp_target!r}",
                                )
                            )
                            break

    if openapi_schemas and ts_interfaces:
        findings.extend(_check_openapi_ts_drift(openapi_schemas, ts_interfaces, messages))

    if backend_routes and fe_calls:
        for rel_str, ln, raw_path in fe_calls:
            norm = _norm_api_path(raw_path)
            if norm not in backend_routes:
                findings.append(
                    Finding(
                        "CONTRACT_API_PATH_MISMATCH",
                        "error",
                        rel_str,
                        ln,
                        messages.get("CONTRACT_API_PATH_MISMATCH", "API path mismatch"),
                        f"frontend calls {raw_path!r} (no matching backend route)",
                    )
                )

    findings, _ = gate_common.filter_suppressed_findings(
        findings, target, is_single_file=target.is_file(), no_suppress=no_suppress
    )
    if baseline_path is not None:
        findings, _ = gate_common.filter_baseline(
            findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    findings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    status = "FAIL" if findings else ("UNKNOWN" if unknowns else "PASS")
    return GateReport(
        status=status,
        passed=(True if status == "PASS" else (None if status == "UNKNOWN" else False)),
        scanned_files=len(files),
        findings=findings,
        unknowns=unknowns,
    )


def run_self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        (base / ".env.example").write_text("PORT=8000\n", encoding="utf-8")
        (base / "server.py").write_text(
            "import os\nKEY = os.getenv('MISSING_SECRET')\n"
            "@app.get('/api/orders/{order_id}')\ndef get_order(order_id: int):\n    return {}\n",
            encoding="utf-8",
        )
        (base / "client.ts").write_text(
            "export const load = () => fetch('/api/invoices/42');\n", encoding="utf-8"
        )
        rep = check_path_report(base, lang="en")
        ids = {f.rule_id for f in rep.findings}
        if ids != {"CONTRACT_ENV_UNDECLARED", "CONTRACT_API_PATH_MISMATCH"}:
            print(f"[FAIL] contract_gate self-test unexpected ids: {ids}")
            return 1
    print("[PASS] contract_gate self-test OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="contract_gate")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("self-test")
    chk = sub.add_parser("check")
    chk.add_argument("target", type=Path)
    chk.add_argument("--lang", default="zh-CN")
    chk.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    chk.add_argument("--no-suppress", action="store_true")
    chk.add_argument(
        "--include-tests",
        action="store_true",
        help="Include *.test.*/__tests__/fixtures files when scanning.",
    )
    args = p.parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    rep = check_path_report(
        args.target,
        lang=args.lang,
        no_suppress=args.no_suppress,
        include_tests=args.include_tests,
    )
    if args.format == "json":
        print(json.dumps(asdict(rep), ensure_ascii=False, indent=2))
    elif args.format == "sarif":
        sarif = gate_common.findings_to_sarif(
            rep.findings, tool_name="dev-skills-contract", status=rep.status
        )
        print(json.dumps(sarif, ensure_ascii=False, indent=2))
    elif rep.status == "PASS":
        print(f"[PASS] contract_gate clean ({rep.scanned_files} file(s))")
    else:
        for f in rep.findings:
            print(f"[FAIL] {f.rule_id} {f.file}:{f.line} - {f.message} ({f.detail})")
    return 0 if rep.passed else 1


if __name__ == "__main__":
    sys.exit(main())
