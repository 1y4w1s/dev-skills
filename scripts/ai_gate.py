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

NL = chr(10)

AI_RULE_IDS = (
    "AI_CALL_MISSING_TIMEOUT",
    "AI_CALL_MISSING_MAX_TOKENS",
    "AI_UNBOUNDED_AGENT_LOOP",
    "AI_RAW_JSON_LOADS_LLM",
    "AI_PROMPT_FSTRING_INJECTION",
    "AI_VECTOR_MISSING_FILTER",
    "AI_UNPINNED_AI_SDK_DEP",
    "AI_DECODE_ERROR",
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
}

AI_SDK_PKG_RE = re.compile(
    r"^[\s\x22\x27]*(openai|anthropic|langchain|litellm|llama-index|chromadb|qdrant-client)\s*>=\s*[^,<\x22\x27]+[\s\x22\x27,]*$",
    re.I,
)
CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx"}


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


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _is_dynamic_prompt(expr: ast.AST) -> bool:
    if isinstance(expr, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in expr.values)
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.Add, ast.Mod)):
        return not (isinstance(expr.left, ast.Constant) and isinstance(expr.right, ast.Constant))
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr == "format"
    ):
        return True
    return False


LLM_HINT_RE = re.compile(
    r"\b(?:openai|anthropic|langchain|litellm|qdrant_client|chromadb|pinecone)\b", re.I
)
LLM_VAR_RE = re.compile(
    r"(?:choices|message\.content|\.content\[|llm_|completion|model_output|ai_resp)", re.I
)


def _has_kw(call: ast.Call, names: set[str]) -> bool:
    return any(kw.arg in names for kw in call.keywords)


def _kw_val(call: ast.Call, names: set[str]) -> ast.AST | None:
    for kw in call.keywords:
        if kw.arg in names:
            return kw.value
    return None


def _is_empty_filter(val: ast.AST | None) -> bool:
    if val is None:
        return True
    if isinstance(val, ast.Constant) and val.value is None:
        return True
    if isinstance(val, ast.Dict) and not val.keys:
        return True
    return False


def _scan_py(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    raw = path.read_text(encoding="utf-8-sig")
    tree = gate_common.parse_python_ast(raw, filename=rel_str)
    findings: list[Finding] = []
    has_llm_sdk = bool(LLM_HINT_RE.search(raw))
    timeout_clients: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            cname = _call_name(node.value.func).split(".")[-1]
            if cname in {"OpenAI", "AsyncOpenAI", "Anthropic", "AsyncAnthropic"} and _has_kw(
                node.value, {"timeout"}
            ):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        timeout_clients.add(tgt.id)

    def _handles_json_err(h: ast.ExceptHandler) -> bool:
        if h.type is None:
            return True
        txt = ast.unparse(h.type)
        return any(
            k in txt
            for k in ("Exception", "BaseException", "ValueError", "JSONDecodeError", "TypeError")
        )

    try_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and any(_handles_json_err(h) for h in node.handlers):
            for b in node.body:
                for sub in ast.walk(b):
                    if hasattr(sub, "lineno"):
                        try_lines.add(sub.lineno)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.While)
            and isinstance(node.test, ast.Constant)
            and node.test.value is True
        ):
            has_exit = any(isinstance(s, (ast.Break, ast.Return)) for s in ast.walk(node))
            has_llm = any(
                isinstance(s, ast.Call)
                and _call_name(s.func).endswith(
                    ("completions.create", "messages.create", "generate_content", ".invoke")
                )
                for s in ast.walk(node)
            )
            if has_llm and not has_exit:
                findings.append(
                    Finding(
                        "AI_UNBOUNDED_AGENT_LOOP",
                        "error",
                        rel_str,
                        node.lineno,
                        msgs["AI_UNBOUNDED_AGENT_LOOP"],
                        "while True LLM loop without break/return",
                    )
                )
        if isinstance(node, ast.Call):
            cname = _call_name(node.func)
            if cname.endswith(("completions.create", "messages.create")):
                root_var = cname.split(".")[0]
                if not _has_kw(node, {"timeout"}) and root_var not in timeout_clients:
                    findings.append(
                        Finding(
                            "AI_CALL_MISSING_TIMEOUT",
                            "error",
                            rel_str,
                            node.lineno,
                            msgs["AI_CALL_MISSING_TIMEOUT"],
                            cname,
                        )
                    )
                if not _has_kw(node, {"max_tokens", "max_completion_tokens", "max_output_tokens"}):
                    findings.append(
                        Finding(
                            "AI_CALL_MISSING_MAX_TOKENS",
                            "error",
                            rel_str,
                            node.lineno,
                            msgs["AI_CALL_MISSING_MAX_TOKENS"],
                            cname,
                        )
                    )
                sys_val = _kw_val(node, {"system"})
                if sys_val is not None and _is_dynamic_prompt(sys_val):
                    findings.append(
                        Finding(
                            "AI_PROMPT_FSTRING_INJECTION",
                            "error",
                            rel_str,
                            node.lineno,
                            msgs["AI_PROMPT_FSTRING_INJECTION"],
                            "dynamic system= prompt",
                        )
                    )
                msg_val = _kw_val(node, {"messages"})
                if isinstance(msg_val, ast.List):
                    for elt in msg_val.elts:
                        if isinstance(elt, ast.Dict):
                            kv = {
                                ast.unparse(k).strip(chr(34) + chr(39)): v
                                for k, v in zip(elt.keys, elt.values, strict=False)
                                if k is not None
                            }
                            role_v = kv.get("role")
                            cont_v = kv.get("content")
                            if (
                                isinstance(role_v, ast.Constant)
                                and role_v.value == "system"
                                and cont_v is not None
                                and _is_dynamic_prompt(cont_v)
                            ):
                                findings.append(
                                    Finding(
                                        "AI_PROMPT_FSTRING_INJECTION",
                                        "error",
                                        rel_str,
                                        node.lineno,
                                        msgs["AI_PROMPT_FSTRING_INJECTION"],
                                        "dynamic system role message",
                                    )
                                )
            if (
                cname.endswith(("PromptTemplate.from_template", "ChatPromptTemplate.from_messages"))
                and node.args
                and _is_dynamic_prompt(node.args[0])
            ):
                findings.append(
                    Finding(
                        "AI_PROMPT_FSTRING_INJECTION",
                        "error",
                        rel_str,
                        node.lineno,
                        msgs["AI_PROMPT_FSTRING_INJECTION"],
                        cname,
                    )
                )
            if cname == "json.loads" and has_llm_sdk and node.lineno not in try_lines and node.args:
                arg_src = ast.unparse(node.args[0])
                if LLM_VAR_RE.search(arg_src):
                    findings.append(
                        Finding(
                            "AI_RAW_JSON_LOADS_LLM",
                            "error",
                            rel_str,
                            node.lineno,
                            msgs["AI_RAW_JSON_LOADS_LLM"],
                            arg_src[:50],
                        )
                    )
            if cname.endswith(
                (".similarity_search", ".query_points", "collection.query", "index.query")
            ):
                fval = _kw_val(node, {"filter", "query_filter", "where", "namespace"})
                if _is_empty_filter(fval):
                    findings.append(
                        Finding(
                            "AI_VECTOR_MISSING_FILTER",
                            "error",
                            rel_str,
                            node.lineno,
                            msgs["AI_VECTOR_MISSING_FILTER"],
                            cname,
                        )
                    )
    return findings


def _scan_js(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    raw = path.read_text(encoding="utf-8-sig")
    findings: list[Finding] = []
    if not LLM_HINT_RE.search(raw):
        return findings
    lines = raw.splitlines()
    for idx, line in enumerate(lines, 1):
        if re.search(r"\b(?:completions|messages)\.create\s*\(", line):
            win = NL.join(lines[idx - 1 : min(len(lines), idx + 8)])
            if not re.search(r"max_tokens|max_completion_tokens|max_output_tokens", win):
                findings.append(
                    Finding(
                        "AI_CALL_MISSING_MAX_TOKENS",
                        "error",
                        rel_str,
                        idx,
                        msgs["AI_CALL_MISSING_MAX_TOKENS"],
                        "JS/TS LLM create() missing max tokens",
                    )
                )
        if re.search(r"\bJSON\.parse\s*\([^)]*(?:choices|content|completion|llm)", line, re.I):
            pre_win = NL.join(lines[max(0, idx - 6) : idx])
            if not re.search(r"\btry\s*\{", pre_win):
                findings.append(
                    Finding(
                        "AI_RAW_JSON_LOADS_LLM",
                        "error",
                        rel_str,
                        idx,
                        msgs["AI_RAW_JSON_LOADS_LLM"],
                        "JSON.parse on LLM output",
                    )
                )
    return findings


def _scan_deps(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    raw = path.read_text(encoding="utf-8-sig")
    findings: list[Finding] = []
    for idx, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if AI_SDK_PKG_RE.match(s):
            findings.append(
                Finding(
                    "AI_UNPINNED_AI_SDK_DEP",
                    "error",
                    rel_str,
                    idx,
                    msgs["AI_UNPINNED_AI_SDK_DEP"],
                    s[:60],
                )
            )
    return findings


def _norm_rel_prefix(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.strip("/")


def _is_scannable(path: Path) -> bool:
    name = path.name.lower()
    if path.suffix.lower() in CODE_EXTS:
        return True
    return name == "pyproject.toml" or (name.startswith("requirements") and name.endswith(".txt"))


def _is_test_or_example(rel_path: Path) -> bool:
    parts = {p.lower() for p in rel_path.parts[:-1]}
    if parts & {"tests", "test", "__tests__", "__mocks__", "examples"}:
        return True
    name = rel_path.name.lower()
    return (
        name.startswith("test_")
        or name.endswith("_test.py")
        or ".test." in name
        or ".spec." in name
    )


def _collect_files(
    target: Path, exclude_paths: list[str] | tuple[str, ...] = ()
) -> list[tuple[Path, Path]]:
    excludes = [_norm_rel_prefix(p) for p in exclude_paths if p and p.strip()]
    if target.is_file():
        return [(target, Path(target.name))] if _is_scannable(target) else []
    files: list[tuple[Path, Path]] = []
    for p in gate_common.walk_files_pruned(target, SKIP_DIRS):
        if not p.is_file() or not _is_scannable(p):
            continue
        rel = p.relative_to(target)
        if _is_test_or_example(rel):
            continue
        norm = _norm_rel_prefix(rel.as_posix())
        if any(norm == pref or norm.startswith(pref + "/") for pref in excludes):
            continue
        files.append((p, rel))
    return files


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    baseline_path: Path | None = None,
    no_suppress: bool = False,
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
            unknowns=[UnknownItem("AI_TARGET_NOT_FOUND", target.as_posix(), 0, "target not found")],
        )
    files = _collect_files(target, exclude_paths=exclude_paths)
    if not files:
        return GateReport(
            status="UNKNOWN",
            passed=None,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem(
                    "AI_NO_SCANNED_FILES", target.as_posix(), 0, "no scannable AI/code files found"
                )
            ],
        )
    all_findings: list[Finding] = []
    all_unknowns: list[UnknownItem] = []
    for fp, rel in files:
        rel_str = rel.as_posix()
        try:
            suf = fp.suffix.lower()
            if suf == ".py":
                all_findings.extend(_scan_py(fp, rel_str, messages))
            elif suf in CODE_EXTS:
                all_findings.extend(_scan_js(fp, rel_str, messages))
            else:
                all_findings.extend(_scan_deps(fp, rel_str, messages))
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            all_unknowns.append(
                UnknownItem(
                    "AI_DECODE_ERROR",
                    rel_str,
                    getattr(exc, "lineno", 1) or 1,
                    messages.get("AI_DECODE_ERROR", str(exc)[:120]),
                )
            )
    all_findings, _ = gate_common.filter_suppressed_findings(
        all_findings, target, is_single_file=target.is_file(), no_suppress=no_suppress
    )
    if baseline_path is not None:
        all_findings, _ = gate_common.filter_baseline(
            all_findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    all_findings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    all_unknowns.sort(key=lambda x: (x.file, x.line, x.code))
    status = "FAIL" if all_findings else ("UNKNOWN" if all_unknowns else "PASS")
    return GateReport(
        status=status,
        passed=(True if status == "PASS" else (None if status == "UNKNOWN" else False)),
        scanned_files=len(files),
        findings=all_findings,
        unknowns=all_unknowns,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai_gate",
        description="Zero-dependency static gate for AI, RAG, and Agent safety invariants.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser(
        "check",
        help="Scan code/deps for LLM timeout, token cap, loop, ACL filter, and injection risks.",
    )
    chk.add_argument("target", nargs="?", default=".", help="File or directory to scan.")
    chk.add_argument("--lang", default="zh-CN", help="Locale pack name in locales/.")
    chk.add_argument("--strict-unknown", action="store_true", help="Exit 1 on UNKNOWN.")
    chk.add_argument("--format", choices=["text", "json"], default="text")
    chk.add_argument("--exclude", action="append", default=[], help="Relative prefix to exclude.")
    chk.add_argument("--no-suppress", action="store_true", help="Ignore gate-ignore comments.")
    chk.add_argument("--baseline", type=Path, default=None, help="Baseline JSON path.")
    chk.add_argument("--write-baseline", type=Path, default=None, help="Write baseline JSON.")
    sub.add_parser("self-test", help="Run embedded negative/positive self-tests.")
    return parser


def run_self_test(lang: str = "zh-CN") -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bad = base / "bad_agent.py"
        bad.write_text(
            "from openai import OpenAI"
            + "\n"
            + "client = OpenAI()"
            + "\n"
            + 'client.chat.completions.create(model="gpt-5", messages=[])'
            + "\n",
            encoding="utf-8",
        )
        good = base / "good_agent.py"
        good.write_text(
            "from openai import OpenAI"
            + "\n"
            + "client = OpenAI(timeout=30.0)"
            + "\n"
            + "client.chat.completions.create("
            + 'model="gpt-5", messages=[], max_completion_tokens=512)'
            + "\n",
            encoding="utf-8",
        )
        ok = (
            check_path_report(bad, lang=lang).status == "FAIL"
            and check_path_report(good, lang=lang).status == "PASS"
        )
        print("[PASS] ai_gate self-test OK" if ok else "[FAIL] ai_gate self-test failed")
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
            if report.status == "UNKNOWN":
                for u in report.unknowns:
                    print(f"[UNKNOWN] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
                return 1
            written = gate_common.write_baseline(
                args.write_baseline, report.findings, root_id=Path(args.target).resolve().name
            )
            print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
            return 0
        eff_pass = False if (report.status == "UNKNOWN" and args.strict_unknown) else report.passed
        payload = {
            "status": report.status,
            "passed": eff_pass,
            "scanned_files": report.scanned_files,
            "count": len(report.findings),
            "unknown_count": len(report.unknowns),
            "findings": [asdict(f) for f in report.findings],
            "unknowns": [asdict(u) for u in report.unknowns],
        }
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            if report.status == "PASS":
                print(f"[PASS] ai gate clean ({args.lang}, {report.scanned_files} file(s))")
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
        if report.status == "FAIL" or (report.status == "UNKNOWN" and args.strict_unknown):
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
