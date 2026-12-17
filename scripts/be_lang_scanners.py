from __future__ import annotations

import re
from pathlib import Path

import code_ir
import gate_common
import lang_lexer
import repo_index
from be_constants import (
    SECRET_KEY_RE,
    Finding,
    UnknownItem,
    _read_be_source,
)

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


_C_MASK_ALL_RE = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\x27(?:\\.|[^\x27\\\n])*\x27|`[^`]*`|//[^\n]*|/\*[\s\S]*?\*/'
)
_NON_NL_BE_RE = re.compile(r"[^\n]")


def _mask_c_comments_and_strings(text: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        s = m.group(0)
        if s[0] in '"\x27`' and len(s) >= 2:
            return s[0] + _NON_NL_BE_RE.sub(" ", s[1:-1]) + s[-1]
        return _NON_NL_BE_RE.sub(" ", s)

    return _C_MASK_ALL_RE.sub(_repl, text)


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
            tail = "".join(out[-32:]).rstrip()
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
    if _is_js_test_file(rel_path, root_is_test_dir):
        return [], []
    rel_str = rel_path.as_posix()
    raw, read_unk = _read_be_source(js_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    if gate_common.is_generated_source_text(raw):
        return [], []
    cleaned = _strip_js_comments_keep_lines(raw)
    findings: list[Finding] = []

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
    js_peak = lang_lexer.max_brace_nesting(raw, "js")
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
    is_seed = bool(re.search(r"(?:^|/)(?:setup|seed|migrate|migrations?)\.", rel_str, re.I))
    for hdr_tokens, body_tokens in lang_lexer.iter_loop_bodies(raw, "js"):
        hdr_text = " ".join(t.value for t in hdr_tokens)
        if re.search(r"\b(?:retry|retries|backoff)\b", hdr_text, re.I) or re.search(
            r"\bfor\s*\(\s*(?:let|var)\s+(?:attempt|attempts)\s*=",
            hdr_text,
            re.I,
        ):
            continue
        matched_direct = False
        for callee, line_no in lang_lexer.iter_awaited_calls_in_tokens(body_tokens):
            is_direct_io = callee in ("fetch", "got", "undici.request") or callee.startswith(
                ("axios.", "db.", "prisma.", "pool.")
            )
            if not is_direct_io:
                continue
            if is_seed and callee.startswith(("db.", "prisma.", "pool.")):
                continue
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
            matched_direct = True
            break
        if not matched_direct and repo_io_helpers:
            for cname, line_no in lang_lexer.iter_calls_in_tokens(body_tokens, lang="js"):
                head = cname.split(".")[0]
                cands: set[str] = {cname}
                if head in js_imports:
                    cands.add(js_imports[head] + cname[len(head) :])
                if cur_module and "." not in cname:
                    cands.add(f"{cur_module}.{cname}")
                if cands & repo_io_helpers:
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
    _batch_fn_re = re.compile(
        r"^(?:advance|poll|worker|processBatch|runBatch|sweep|drain|tick)", re.I
    )
    for fn_unit in code_ir.extract_functions(raw, "js"):
        if not _batch_fn_re.match(fn_unit.name):
            continue
        for hdr_toks, body_toks in lang_lexer.iter_loop_bodies(fn_unit.body_text, "js"):
            has_await = any(t.kind == "IDENT" and t.value == "await" for t in body_toks)
            has_try = any(
                t.kind == "IDENT"
                and t.value == "try"
                and idx + 1 < len(body_toks)
                and body_toks[idx + 1].value == "{"
                for idx, t in enumerate(body_toks)
            )
            if has_await and not has_try:
                lp_line = fn_unit.start_line + (hdr_toks[0].line - 1 if hdr_toks else 0)
                findings.append(
                    Finding(
                        "BE_BATCH_UNISOLATED_LOOP",
                        "error",
                        rel_str,
                        lp_line,
                        messages["BE_BATCH_UNISOLATED_LOOP"],
                        "worker/batch loop without per-item try/catch",
                    )
                )
                break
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


_GO_RETRY_HINT_RE = re.compile(
    r"(?:retry|retries|attempt|failover|backoff|switchcount|maxretries|maxattempts)",
    re.IGNORECASE,
)


def _is_go_retry_or_failover_loop(
    hdr: list[lang_lexer.Token], body_tokens: list[lang_lexer.Token]
) -> bool:
    if any(t.kind == "IDENT" and t.value == "range" for t in hdr):
        return False
    if any(t.kind == "IDENT" and _GO_RETRY_HINT_RE.search(t.value) for t in hdr):
        return True
    has_return = False
    has_retry_body = False
    for t in body_tokens:
        if t.kind != "IDENT":
            continue
        if t.value == "return":
            has_return = True
        elif _GO_RETRY_HINT_RE.search(t.value):
            has_retry_body = True
        if has_return and has_retry_body:
            return True
    return False


def _scan_go_file(
    go_path: Path,
    rel_path: Path,
    messages: dict[str, str],
    root_is_test_dir: bool = False,
    repo_io_helpers: set[str] | frozenset[str] = frozenset(),
    cur_module: str = "",
) -> tuple[list[Finding], list[UnknownItem]]:
    if _is_go_test_file(rel_path, root_is_test_dir):
        return [], []
    rel_str = rel_path.as_posix()
    raw, read_unk = _read_be_source(go_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    if gate_common.is_generated_source_text(raw):
        return [], []
    cleaned = _mask_c_comments_and_strings(raw)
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
    for _hdr, body_tokens in lang_lexer.iter_loop_bodies(cleaned, "go"):
        for idx in range(len(body_tokens) - 2):
            if (
                body_tokens[idx].kind == "IDENT"
                and body_tokens[idx].value == "go"
                and body_tokens[idx + 1].kind == "IDENT"
                and body_tokens[idx + 1].value == "func"
                and body_tokens[idx + 2].value == "("
            ):
                findings.append(
                    Finding(
                        "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
                        "error",
                        rel_str,
                        body_tokens[idx].line,
                        msg,
                        "unbounded go func() spawned inside loop",
                    )
                )
        if repo_io_helpers and not _is_go_retry_or_failover_loop(_hdr, body_tokens):
            for cname, call_line in lang_lexer.iter_calls_in_tokens(body_tokens, lang="go"):
                if _match_repo_io_helper(cname, cur_module, repo_io_helpers, _GO_BUILTINS):
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            call_line,
                            messages.get(
                                "BE_N_PLUS_ONE_LOOP_IO",
                                "Avoid I/O or DB queries inside loops (N+1)",
                            ),
                            f"loop calls I/O helper {cname}()",
                        )
                    )
                    break
    go_peak = lang_lexer.max_brace_nesting(cleaned, "go")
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
    if _is_rust_test_file(rel_path, root_is_test_dir):
        return [], []
    rel_str = rel_path.as_posix()
    raw, read_unk = _read_be_source(rs_path, rel_str, messages)
    if raw is None:
        return [], [read_unk] if read_unk is not None else []
    if gate_common.is_generated_source_text(raw):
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
        for _hdr, body_tokens in lang_lexer.iter_loop_bodies(cleaned, "rust"):
            for cname, call_line in lang_lexer.iter_calls_in_tokens(body_tokens, lang="rust"):
                if _match_repo_io_helper(cname, cur_module, repo_io_helpers):
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            call_line,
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
    if gate_common.is_generated_source_text(raw):
        return [], []
    cleaned = _mask_c_comments_and_strings(raw)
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
        for _hdr, body_tokens in lang_lexer.iter_loop_bodies(cleaned, "java"):
            for cname, call_line in lang_lexer.iter_calls_in_tokens(body_tokens, lang="java"):
                if _match_repo_io_helper(cname, cur_module, repo_io_helpers):
                    findings.append(
                        Finding(
                            "BE_N_PLUS_ONE_LOOP_IO",
                            "error",
                            rel_str,
                            call_line,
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
