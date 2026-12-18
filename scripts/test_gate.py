from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gate_common

TEST_RULE_IDS = (
    "TEST_NO_ASSERTION",
    "TEST_TRIVIAL_ASSERT",
    "TEST_PROCESS_EXIT",
    "TEST_UNREASONED_SKIP",
    "TEST_SLEEP_WAIT",
    "TEST_CONDITIONAL_ASSERT",
    "TEST_REAL_ENV_LEAK",
    "TEST_OVERMOCKED_CORE",
    "TEST_DECODE_ERROR",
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

JS_TEST_RE = re.compile(r".*\.(?:test|spec|cy)\.(?:[mc]?[jt]sx?)$", re.I)
PY_TEST_RE = re.compile(r"^(?:test_.*|.*_test)\.py$", re.I)
GO_RS_TEST_RE = re.compile(r".*_test\.(?:go|rs)$", re.I)
JAVA_TEST_RE = re.compile(r".*(?:Test|Tests|IT)\.java$")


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


def _is_test_file(path: Path) -> bool:
    name = path.name
    if PY_TEST_RE.match(name) or name == "conftest.py":
        return True
    if JS_TEST_RE.match(name) or GO_RS_TEST_RE.match(name) or JAVA_TEST_RE.match(name):
        return True
    if "__tests__" in path.parts and path.suffix.lower() in {
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".mjs",
        ".mts",
        ".cjs",
    }:
        return True
    return False


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _is_nonempty_reason_expr(expr: ast.expr) -> bool:
    if isinstance(expr, ast.Constant):
        return isinstance(expr.value, str) and bool(expr.value.strip())
    if isinstance(expr, ast.JoinedStr):
        return bool(expr.values)
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return _is_nonempty_reason_expr(expr.left) or _is_nonempty_reason_expr(expr.right)
    return False


def _has_reason_arg(call: ast.Call, mark_name: str) -> bool:
    for kw in call.keywords:
        if kw.arg == "reason" and _is_nonempty_reason_expr(kw.value):
            return True
    if mark_name != "skipif" and call.args:
        if _is_nonempty_reason_expr(call.args[0]):
            return True
    return False


def _iter_module_and_class_fns(
    tree: ast.Module,
) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    fns: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for item in tree.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fns.append(item)
        elif isinstance(item, ast.ClassDef):
            for member in item.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    fns.append(member)
    return fns


def _collect_assert_helpers(tree: ast.Module) -> set[str]:
    direct: set[str] = set()
    calls_map: dict[str, set[str]] = {}
    for top in _iter_module_and_class_fns(tree):
        if not top.name.startswith("test_"):
            callees: set[str] = set()
            has_a = False
            for sub in ast.walk(top):
                if isinstance(sub, ast.Assert):
                    has_a = True
                elif isinstance(sub, ast.Call):
                    cn = _call_name(sub.func)
                    if _is_assertion_call(cn):
                        has_a = True
                    callees.add(cn)
                    if "." in cn:
                        callees.add(cn.split(".")[-1])
            if has_a:
                direct.add(top.name)
                direct.add(f"self.{top.name}")
            calls_map[top.name] = callees
    for _ in range(2):
        added = False
        for fn, callees in calls_map.items():
            if fn not in direct and (callees & direct):
                direct.add(fn)
                direct.add(f"self.{fn}")
                added = True
        if not added:
            break
    return direct


def _is_assertion_call(name: str) -> bool:
    tail = name.split(".")[-1]
    if name in {"pytest.raises", "pytest.warns", "pytest.fail"}:
        return True
    if name.startswith("self.assert") or name == "self.fail":
        return True
    return tail.startswith(("assert_", "_assert", "verify_", "check_"))


_STDIO_ENV_TARGETS = {"sys", "os", "os.environ", "stdin", "stdout", "stderr"}


def _internal_mock_target(call: ast.Call, aliases: dict[str, str]) -> str | None:
    raw_cname = _call_name(call.func)
    head_part, *rest_parts = raw_cname.split(".", 1)
    cname = aliases.get(
        raw_cname,
        aliases.get(head_part, head_part) + ("." + rest_parts[0] if rest_parts else ""),
    )
    if cname in {"patch.dict", "unittest.mock.patch.dict", "mock.patch.dict"}:
        return None
    is_patch = cname in {"patch", "mock.patch", "unittest.mock.patch"} or cname.endswith(
        (".patch", ".patch.object")
    )
    is_mp = cname.endswith(".setattr") and "monkeypatch" in cname
    if not (is_patch or is_mp):
        return None
    if call.args:
        a0 = call.args[0]
        if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
            if a0.value.startswith(("sys.std", "os.environ")):
                return None
            return a0.value
        if isinstance(a0, ast.Name) and a0.id in _STDIO_ENV_TARGETS:
            if len(call.args) > 1 and isinstance(call.args[1], ast.Constant):
                if str(call.args[1].value) in {"stdin", "stdout", "stderr", "environ"}:
                    return None
        return "|".join(ast.dump(a) for a in call.args[:2])
    return f"call@{call.lineno}"


def _scan_py_test(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    raw, read_err = gate_common.read_source_safely(path)
    if read_err is not None or raw is None:
        if read_err and read_err.startswith("decode_error:"):
            raise UnicodeDecodeError("utf-8", b"", 0, 1, read_err)
        return []
    tree = gate_common.parse_python_ast_cached(path, raw)
    findings: list[Finding] = []
    has_mock = bool(re.search(r"\b(?:monkeypatch|mock|patch|responses|httpretty)\b", raw))
    check_try_else = "try:" in raw and "else:" in raw
    aliases: dict[str, str] = {}
    safe_except_ids: set[int] = set()
    for top in ast.walk(tree):
        if isinstance(top, ast.Import):
            for al in top.names:
                aliases[al.asname or al.name] = al.name
        elif isinstance(top, ast.ImportFrom) and top.module:
            for al in top.names:
                aliases[al.asname or al.name] = f"{top.module}.{al.name}"
        elif check_try_else and isinstance(top, ast.Try) and top.orelse:
            has_fail_or_assert = any(
                isinstance(s, (ast.Raise, ast.Assert))
                or (isinstance(s, ast.Call) and _call_name(s.func) in {"pytest.fail", "self.fail"})
                for st in top.orelse
                for s in ast.walk(st)
            )
            if has_fail_or_assert:
                for h in top.handlers:
                    safe_except_ids.add(id(h))
    assert_helpers = _collect_assert_helpers(tree)
    for node in _iter_module_and_class_fns(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            mock_targets: set[str] = set()
            for dec in node.decorator_list:
                if isinstance(dec, ast.Attribute) and dec.attr in {"skip", "xfail"}:
                    findings.append(
                        Finding(
                            "TEST_UNREASONED_SKIP",
                            "error",
                            rel_str,
                            dec.lineno,
                            msgs["TEST_UNREASONED_SKIP"],
                            f"@{dec.attr} without reason",
                        )
                    )
                elif isinstance(dec, ast.Call):
                    m_tgt = _internal_mock_target(dec, aliases)
                    if m_tgt:
                        mock_targets.add(m_tgt)
                    dname = _call_name(dec.func)
                    last = dname.split(".")[-1]
                    if last in {"skip", "skipif", "xfail"} and (
                        "mark." in dname or "unittest." in dname
                    ):
                        if not _has_reason_arg(dec, last):
                            findings.append(
                                Finding(
                                    "TEST_UNREASONED_SKIP",
                                    "error",
                                    rel_str,
                                    dec.lineno,
                                    msgs["TEST_UNREASONED_SKIP"],
                                    f"@{dname} without reason",
                                )
                            )
            is_test_fn = node.name.startswith("test_")
            has_assert = False
            for stmt in node.body:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Assert):
                        has_assert = True
                        if (isinstance(sub.test, ast.Constant) and bool(sub.test.value)) or (
                            isinstance(sub.test, ast.UnaryOp)
                            and isinstance(sub.test.op, ast.Not)
                            and isinstance(sub.test.operand, ast.Constant)
                            and not bool(sub.test.operand.value)
                        ):
                            findings.append(
                                Finding(
                                    "TEST_TRIVIAL_ASSERT",
                                    "error",
                                    rel_str,
                                    sub.lineno,
                                    msgs["TEST_TRIVIAL_ASSERT"],
                                    "assert constant truthy literal",
                                )
                            )
                        elif (
                            isinstance(sub.test, ast.Compare)
                            and len(sub.test.ops) == 1
                            and isinstance(sub.test.ops[0], (ast.Eq, ast.Is))
                        ):
                            if ast.dump(sub.test.left) == ast.dump(
                                sub.test.comparators[0]
                            ) and not any(isinstance(n, ast.Call) for n in ast.walk(sub.test.left)):
                                findings.append(
                                    Finding(
                                        "TEST_TRIVIAL_ASSERT",
                                        "error",
                                        rel_str,
                                        sub.lineno,
                                        msgs["TEST_TRIVIAL_ASSERT"],
                                        "tautological self-comparison",
                                    )
                                )
                    elif isinstance(sub, ast.ExceptHandler) and id(sub) not in safe_except_ids:
                        for h_node in ast.walk(sub):
                            if isinstance(h_node, ast.Assert) or (
                                isinstance(h_node, ast.Call)
                                and _call_name(h_node.func).startswith("self.assert")
                            ):
                                findings.append(
                                    Finding(
                                        "TEST_CONDITIONAL_ASSERT",
                                        "error",
                                        rel_str,
                                        h_node.lineno,
                                        msgs["TEST_CONDITIONAL_ASSERT"],
                                        "assertion inside except block",
                                    )
                                )
                    elif isinstance(sub, ast.Call):
                        if has_mock:
                            m_tgt = _internal_mock_target(sub, aliases)
                            if m_tgt:
                                mock_targets.add(m_tgt)
                        raw_cname = _call_name(sub.func)
                        head_part, *rest_parts = raw_cname.split(".", 1)
                        cname = aliases.get(
                            raw_cname,
                            aliases.get(head_part, head_part)
                            + ("." + rest_parts[0] if rest_parts else ""),
                        )
                        if (
                            _is_assertion_call(cname)
                            or raw_cname in assert_helpers
                            or cname in assert_helpers
                        ):
                            has_assert = True
                        if (
                            cname in {"self.assertTrue", "self.assertFalse"}
                            and len(sub.args) == 1
                            and isinstance(sub.args[0], ast.Constant)
                        ):
                            if (cname.endswith("True") and sub.args[0].value is True) or (
                                cname.endswith("False") and sub.args[0].value is False
                            ):
                                findings.append(
                                    Finding(
                                        "TEST_TRIVIAL_ASSERT",
                                        "error",
                                        rel_str,
                                        sub.lineno,
                                        msgs["TEST_TRIVIAL_ASSERT"],
                                        f"{cname}({sub.args[0].value})",
                                    )
                                )
                        if cname in {"os._exit", "sys.exit"}:
                            findings.append(
                                Finding(
                                    "TEST_PROCESS_EXIT",
                                    "error",
                                    rel_str,
                                    sub.lineno,
                                    msgs["TEST_PROCESS_EXIT"],
                                    cname,
                                )
                            )
                        if cname in {"pytest.skip", "pytest.xfail"} and not _has_reason_arg(
                            sub, cname.split(".")[-1]
                        ):
                            findings.append(
                                Finding(
                                    "TEST_UNREASONED_SKIP",
                                    "error",
                                    rel_str,
                                    sub.lineno,
                                    msgs["TEST_UNREASONED_SKIP"],
                                    f"{cname}() without reason",
                                )
                            )
                        if cname in {"time.sleep", "asyncio.sleep"}:
                            findings.append(
                                Finding(
                                    "TEST_SLEEP_WAIT",
                                    "error",
                                    rel_str,
                                    sub.lineno,
                                    msgs["TEST_SLEEP_WAIT"],
                                    cname,
                                )
                            )
                        if cname in {"Path.home", "pathlib.Path.home"} or (
                            cname == "os.path.expanduser"
                            and sub.args
                            and isinstance(sub.args[0], ast.Constant)
                            and isinstance(sub.args[0].value, str)
                            and sub.args[0].value.startswith("~")
                        ):
                            findings.append(
                                Finding(
                                    "TEST_REAL_ENV_LEAK",
                                    "error",
                                    rel_str,
                                    sub.lineno,
                                    msgs["TEST_REAL_ENV_LEAK"],
                                    cname,
                                )
                            )
                        if (
                            not has_mock
                            and cname.startswith(("requests.", "httpx.", "urllib.request."))
                            and sub.args
                            and isinstance(sub.args[0], ast.Constant)
                            and isinstance(sub.args[0].value, str)
                        ):
                            u = sub.args[0].value
                            if u.startswith(("http://", "https://")) and not re.match(
                                r"^https?://(?:localhost|127\.0\.0\.1|\[::1\]|example\.(?:com|org))\b",
                                u,
                                re.I,
                            ):
                                findings.append(
                                    Finding(
                                        "TEST_REAL_ENV_LEAK",
                                        "error",
                                        rel_str,
                                        sub.lineno,
                                        msgs["TEST_REAL_ENV_LEAK"],
                                        u[:60],
                                    )
                                )
            if is_test_fn and len(mock_targets) >= 3:
                findings.append(
                    Finding(
                        "TEST_OVERMOCKED_CORE",
                        "warning",
                        rel_str,
                        node.lineno,
                        msgs["TEST_OVERMOCKED_CORE"],
                        f"{node.name} stacks {len(mock_targets)} mocks",
                    )
                )
            if is_test_fn and not has_assert:
                findings.append(
                    Finding(
                        "TEST_NO_ASSERTION",
                        "error",
                        rel_str,
                        node.lineno,
                        msgs["TEST_NO_ASSERTION"],
                        node.name,
                    )
                )
    return findings


_C_COMMENT_STRIP_RE = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\x27(?:\\.|[^\x27\\\n])*\x27|`[^`]*`|//[^\n]*|/\*[\s\S]*?\*/'
)


def _strip_js_comments(text: str) -> str:
    if "//" not in text and "/*" not in text:
        return text
    return _C_COMMENT_STRIP_RE.sub(
        lambda m: m.group(0) if m.group(0)[0] in '"\x27`' else "\n" * m.group(0).count("\n"),
        text,
    )


def _scan_go_rs_test(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    text, read_err = gate_common.read_source_safely(path)
    if read_err is not None or text is None:
        if read_err and read_err.startswith("decode_error:"):
            raise UnicodeDecodeError("utf-8", b"", 0, 1, read_err)
        return []
    raw = _strip_js_comments(text)
    findings: list[Finding] = []
    for idx, line in enumerate(raw.splitlines(), 1):
        if re.search(r"\bt\.Skip(?:Now)?\s*\(\s*\)|#\[ignore\]", line):
            findings.append(
                Finding(
                    "TEST_UNREASONED_SKIP",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_UNREASONED_SKIP"],
                    line.strip()[:60],
                )
            )
        if re.search(
            r"\b(?:time\.Sleep|std::thread::sleep|thread::sleep|tokio::time::sleep)\s*\(", line
        ):
            findings.append(
                Finding(
                    "TEST_SLEEP_WAIT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_SLEEP_WAIT"],
                    line.strip()[:60],
                )
            )
    return findings


def _balanced_js_paren(raw: str, open_idx: int) -> int:
    depth = 0
    i = open_idx
    quote: str | None = None
    while i < len(raw):
        ch = raw[i]
        if quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", '"', "`"):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _scan_java_test(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    raw, read_err = gate_common.read_source_safely(path)
    if read_err is not None or raw is None:
        if read_err and read_err.startswith("decode_error:"):
            raise UnicodeDecodeError("utf-8", b"", 0, 1, read_err)
        return []
    findings: list[Finding] = []
    for idx, line in enumerate(raw.splitlines(), 1):
        if re.search(r"@Disabled(?![A-Za-z0-9_])", line) and not re.search(
            r'@Disabled\s*\(\s*"[^"]+"', line
        ):
            findings.append(
                Finding(
                    "TEST_UNREASONED_SKIP",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_UNREASONED_SKIP"],
                    "@Disabled without reason",
                )
            )
        if re.search(r"\bThread\.sleep\s*\(", line):
            findings.append(
                Finding(
                    "TEST_SLEEP_WAIT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_SLEEP_WAIT"],
                    "Thread.sleep() in Java test",
                )
            )
        if re.search(r"\b(?:assertTrue\s*\(\s*true\s*\)|assertFalse\s*\(\s*false\s*\))", line):
            findings.append(
                Finding(
                    "TEST_TRIVIAL_ASSERT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_TRIVIAL_ASSERT"],
                    line.strip()[:60],
                )
            )
    for m in re.finditer(r"@Test(?:\s*\([^)]*\))?", raw):
        ann = m.group(0)
        if "expected" in ann:
            continue
        brace = raw.find("{", m.end())
        if brace == -1:
            continue
        depth = 0
        end = brace
        while end < len(raw):
            if raw[end] == "{":
                depth += 1
            elif raw[end] == "}":
                depth -= 1
                if depth == 0:
                    break
            end += 1
        body = raw[brace : end + 1]
        if not re.search(
            r"(?:\b(?:assert\w*|Assertions\.\w+|assertThat\w*|verify\w*|fail)\s*\(|\.(?:andExpect|andExpectAll|expectStatus|expectBody|expectHeader|statusCode)\s*\(|StepVerifier\.)",
            body,
        ):
            findings.append(
                Finding(
                    "TEST_NO_ASSERTION",
                    "error",
                    rel_str,
                    raw[: m.start()].count("\n") + 1,
                    msgs["TEST_NO_ASSERTION"],
                    "Java @Test method has no assertion",
                )
            )
    return findings


def _scan_js_test(path: Path, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    text, read_err = gate_common.read_source_safely(path)
    if read_err is not None or text is None:
        if read_err and read_err.startswith("decode_error:"):
            raise UnicodeDecodeError("utf-8", b"", 0, 1, read_err)
        return []
    raw = _strip_js_comments(text)
    findings: list[Finding] = []
    for idx, line in enumerate(raw.splitlines(), 1):
        if re.search(r"\bprocess\.exit\s*\(", line):
            findings.append(
                Finding(
                    "TEST_PROCESS_EXIT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_PROCESS_EXIT"],
                    "process.exit()",
                )
            )
        if re.search(
            r"\b(?:it|test|describe)\.(?:skip|only)\b|\b(?:xit|xtest|xdescribe|fit|fdescribe)\s*\("
            r"|\bt\.Skip(?:Now)?\s*\(\s*\)|#\[ignore\]",
            line,
        ) and not re.search(r"\btest\.skip\s*\([^,]+,\s*[\x27\x22`][^\x27\x22`]+[\x27\x22`]", line):
            findings.append(
                Finding(
                    "TEST_UNREASONED_SKIP",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_UNREASONED_SKIP"],
                    line.strip()[:60],
                )
            )
        if re.search(
            r"\b(?:page\.waitForTimeout|cy\.wait)\s*\(|new\s+Promise\s*\([^)]*\bsetTimeout\b", line
        ):
            findings.append(
                Finding(
                    "TEST_SLEEP_WAIT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_SLEEP_WAIT"],
                    "page.waitForTimeout() / cy.wait()",
                )
            )
        if re.search(
            r"expect\s*\(\s*(?:true|1)\s*\)\s*\.\s*(?:toBe|toEqual|toStrictEqual|toBeTruthy)\s*\(\s*(?:true|1)?\s*\)",
            line,
        ):
            findings.append(
                Finding(
                    "TEST_TRIVIAL_ASSERT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_TRIVIAL_ASSERT"],
                    line.strip()[:60],
                )
            )
        if (
            re.search(r"\bcatch\s*\([^)]*\)\s*\{[^}]*\bexpect\s*\(", line)
            and "expect.assertions(" not in raw
        ):
            findings.append(
                Finding(
                    "TEST_CONDITIONAL_ASSERT",
                    "error",
                    rel_str,
                    idx,
                    msgs["TEST_CONDITIONAL_ASSERT"],
                    "expect inside catch without expect.assertions()",
                )
            )
    for m_it in re.finditer(r"(?<![.\w$])(?:it|test)\s*\(", raw):
        open_p = m_it.end() - 1
        end_call = _balanced_js_paren(raw, open_p)
        if end_call == -1:
            continue
        body = raw[open_p : end_call + 1]
        if not re.search(r"=>\s*|\bfunction\b", body):
            continue
        if not re.search(
            r"\b(?:expect|assert|verify)(?:\w*|\.[A-Za-z_]\w*)(?:\s*\(|<(?=[A-Za-z_{'\"(]))|\bExpect\s*<|@ts-expect-error\b",
            body,
        ):
            ln = raw[: m_it.start()].count("\n") + 1
            findings.append(
                Finding(
                    "TEST_NO_ASSERTION",
                    "error",
                    rel_str,
                    ln,
                    msgs["TEST_NO_ASSERTION"],
                    "JS/TS test block has no expect/assert",
                )
            )
        js_mocks = len(re.findall(r"\b(?:vi|jest)\.mock\s*\(", body)) + len(
            re.findall(
                r"\b(?:vi|jest)\.spyOn\s*\([^)]*\)\s*\.\s*mock"
                r"(?:Implementation|ReturnValue|ResolvedValue|RejectedValue)(?:Once)?\b",
                body,
            )
        )
        if js_mocks >= 3:
            ln = raw[: m_it.start()].count("\n") + 1
            findings.append(
                Finding(
                    "TEST_OVERMOCKED_CORE",
                    "warning",
                    rel_str,
                    ln,
                    msgs["TEST_OVERMOCKED_CORE"],
                    f"JS/TS test stacks {js_mocks} mocks",
                )
            )
    if not re.search(r"\b(?:vi\.mock|jest\.mock|nock|msw|page\.route)\b", raw):
        for idx, line in enumerate(raw.splitlines(), 1):
            m_u = re.search(
                r"\bfetch\s*\(\s*["
                + chr(39)
                + chr(34)
                + r"`](https?://[^"
                + chr(39)
                + chr(34)
                + r"`\s]+)["
                + chr(39)
                + chr(34)
                + r"`]",
                line,
            )
            if m_u and not re.match(
                r"^https?://(?:localhost|127\.0\.0\.1|\[::1\]|example\.(?:com|org))\b",
                m_u.group(1),
                re.I,
            ):
                findings.append(
                    Finding(
                        "TEST_REAL_ENV_LEAK",
                        "error",
                        rel_str,
                        idx,
                        msgs["TEST_REAL_ENV_LEAK"],
                        m_u.group(1)[:60],
                    )
                )
    return findings


def _norm_rel_prefix(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.strip("/")


def _collect_test_files(
    target: Path, exclude_paths: list[str] | tuple[str, ...] = ()
) -> list[tuple[Path, Path]]:
    excludes = [_norm_rel_prefix(p) for p in exclude_paths if p and p.strip()]
    if target.is_file():
        return [(target, Path(target.name))] if _is_test_file(target) else []
    files: list[tuple[Path, Path]] = []
    for p in gate_common.walk_files_pruned(target, SKIP_DIRS):
        if not _is_test_file(p):
            continue
        rel = p.relative_to(target)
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
            unknowns=[
                UnknownItem("TEST_TARGET_NOT_FOUND", target.as_posix(), 0, "target not found")
            ],
        )
    test_files = _collect_test_files(target, exclude_paths=exclude_paths)
    if not test_files:
        return GateReport(
            status="UNKNOWN",
            passed=None,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem("TEST_NO_SCANNED_FILES", target.as_posix(), 0, "no test files found")
            ],
        )
    all_findings: list[Finding] = []
    all_unknowns: list[UnknownItem] = []
    is_dir_target = not target.is_file()
    code_fp = gate_common.gate_code_fingerprint(
        (Path(__file__).resolve(), Path(gate_common.__file__).resolve())
    )
    result_cache = gate_common.GateResultCache(
        "test_gate", target, code_fp, enabled=is_dir_target
    )
    ctx_digest = gate_common.stable_context_digest(
        [lang, str(locales_dir) if locales_dir is not None else ""]
    )
    active_rels: set[str] = set()
    for tp, rel in test_files:
        rel_str = rel.as_posix()
        active_rels.add(rel_str)
        hit = result_cache.get(rel_str, tp, ctx_digest, Finding, UnknownItem)
        if hit is not None:
            all_findings.extend(hit[0])
            all_unknowns.extend(hit[1])
            continue
        file_findings: list[Finding] = []
        file_unknowns: list[UnknownItem] = []
        try:
            if tp.suffix.lower() == ".py":
                file_findings.extend(_scan_py_test(tp, rel_str, messages))
            elif tp.suffix.lower() in {".go", ".rs"}:
                file_findings.extend(_scan_go_rs_test(tp, rel_str, messages))
            elif tp.suffix.lower() == ".java":
                file_findings.extend(_scan_java_test(tp, rel_str, messages))
            else:
                file_findings.extend(_scan_js_test(tp, rel_str, messages))
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            file_unknowns.append(
                UnknownItem(
                    "TEST_DECODE_ERROR",
                    rel_str,
                    getattr(exc, "lineno", 1) or 1,
                    messages.get("TEST_DECODE_ERROR", str(exc)[:120]),
                )
            )
        all_findings.extend(file_findings)
        all_unknowns.extend(file_unknowns)
        if is_dir_target:
            result_cache.put(rel_str, tp, ctx_digest, file_findings, file_unknowns)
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
    warnings = sorted(
        [f for f in all_findings if f.severity == "warning"],
        key=lambda x: (x.file, x.line, x.rule_id),
    )
    all_findings = [f for f in all_findings if f.severity != "warning"]
    all_findings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    all_unknowns.sort(key=lambda x: (x.file, x.line, x.code))
    status = "FAIL" if all_findings else ("UNKNOWN" if all_unknowns else "PASS")
    return GateReport(
        status=status,
        passed=(True if status == "PASS" else (None if status == "UNKNOWN" else False)),
        scanned_files=len(test_files),
        findings=all_findings,
        unknowns=all_unknowns,
        warnings=warnings,
    )


def build_parser() -> argparse.ArgumentParser:
    return gate_common.build_standard_gate_parser(
        "test_gate",
        "Zero-dependency static quality & anti-cheating gate for tests.",
        "Scan test files for anti-cheating, flakiness, and leak invariants.",
    )


def run_self_test(lang: str = "zh-CN") -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bad = base / "test_bad.py"
        bad.write_text("def test_empty():" + "\n" + "    assert True" + "\n", encoding="utf-8")
        good = base / "test_good.py"
        good.write_text("def test_add():" + "\n" + "    assert 1 + 2 == 3" + "\n", encoding="utf-8")
        ok = (
            check_path_report(bad, lang=lang).status == "FAIL"
            and check_path_report(good, lang=lang).status == "PASS"
        )
        print("[PASS] test_gate self-test OK" if ok else "[FAIL] test_gate self-test failed")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    return gate_common.run_standard_gate_main(
        "test", build_parser(), check_path_report, run_self_test, argv
    )


if __name__ == "__main__":
    sys.exit(main())
