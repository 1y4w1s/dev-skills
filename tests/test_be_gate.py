from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import be_gate  # noqa: E402


class TestBeGate(unittest.TestCase):
    def test_detects_all_six_declared_rules(self) -> None:
        bad_code = (
            "import os\n"
            "import subprocess\n"
            "import requests\n\n"
            "SECRET = os.getenv('JWT_SECRET', 'dev-secret')\n\n"
            "def leaky(items=[]):\n"
            "    if os.getenv('TESTING'):\n"
            "        return items\n"
            "    try:\n"
            "        for _ in [1]:\n"
            "            requests.get('https://example.com')\n"
            "        subprocess.run('echo hi', shell=True)\n"
            "    except Exception:\n"
            "        return []\n"
            "    f = open('x.txt', 'w')\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "app.py"
            p.write_text(bad_code, encoding="utf-8")
            report = be_gate.check_path_report(p, lang="en")
            self.assertEqual(report.status, "FAIL")
            self.assertEqual(
                {f.rule_id for f in report.findings},
                set(be_gate.BE_RULE_IDS)
                - {
                    "BE_FOREACH_ASYNC",
                    "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
                    "BE_RUST_UNWRAP_IN_PROD",
                    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
                    "BE_COMMENTED_DEAD_CODE",
                    "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
                    "BE_PROD_LOCALHOST_OR_LOOPBACK",
                    "BE_SILENT_EXCEPTION_FALLBACK",
                    "BE_AUTH_DEV_BYPASS",
                    "BE_JSONB_STRINGIFY_EQUALITY",
                    "BE_BATCH_UNISOLATED_LOOP",
                    "BE_RAW_ERROR_LEAK",
                    "BE_QUOTA_ERROR_CONFLATION",
                    "BE_SUBPROCESS_NO_TIMEOUT",
                },
            )

    def test_variant_recall_matrix(self) -> None:
        cases = [
            (
                "import_alias_requests",
                "import requests as r\nr.post('https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "from_requests_import",
                "from requests import get\nget('https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "httpx_client_inline",
                "import httpx\nhttpx.Client().get('https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "httpx_client_var",
                "import httpx\nc = httpx.Client()\nc.get('https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "requests_session_var",
                "import requests\ns = requests.Session()\ns.post('https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "timeout_none",
                "import requests\nrequests.get('https://a.test', timeout=None)\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "from_subprocess_run",
                "from subprocess import run\nrun('ls', shell=True)\n",
                "BE_SUBPROCESS_SHELL_TRUE",
            ),
            (
                "shell_var_true",
                "import subprocess\nFLAG = True\nsubprocess.run('ls', shell=FLAG)\n",
                "BE_SUBPROCESS_SHELL_TRUE",
            ),
            (
                "os_system",
                "import os\nos.system('ls')\n",
                "BE_SUBPROCESS_SHELL_TRUE",
            ),
            (
                "asyncio_shell",
                "import asyncio\nasync def f():\n    await asyncio.create_subprocess_shell('ls')\n",
                "BE_SUBPROCESS_SHELL_TRUE",
            ),
            (
                "from_os_getenv_secret",
                "from os import getenv\nK = getenv('JWT_SECRET', 'dev-secret')\n",
                "BE_HARDCODED_SECRET_FALLBACK",
            ),
            (
                "db_pass_or_fallback",
                "import os\nP = os.getenv('DB_PASS') or 'root'\n",
                "BE_HARDCODED_SECRET_FALLBACK",
            ),
            (
                "whitespace_secret_fallback",
                "import os\nK = os.environ.get('API_CREDENTIAL', '   ')\n",
                "BE_HARDCODED_SECRET_FALLBACK",
            ),
            (
                "multi_stmt_silent_except",
                (
                    "import logging\ntry:\n    x = 1\n"
                    "except Exception:\n    logging.error('e')\n    pass\n"
                ),
                "BE_BARE_OR_SILENT_EXCEPT",
            ),
            (
                "continue_silent_except",
                (
                    "for i in range(2):\n    try:\n        x = i\n"
                    "    except Exception:\n        continue\n"
                ),
                "BE_BARE_OR_SILENT_EXCEPT",
            ),
            (
                "tuple_broad_except",
                "try:\n    x = 1\nexcept (ValueError, Exception):\n    pass\n",
                "BE_BARE_OR_SILENT_EXCEPT",
            ),
            (
                "prod_mode_var_branch",
                "import os\nTESTING = os.getenv('TESTING')\nif TESTING:\n    pass\n",
                "BE_PROD_TEST_MODE_BRANCH",
            ),
            (
                "prod_mode_ternary",
                "import os\nD = True if os.getenv('TEST_MODE') else False\n",
                "BE_PROD_TEST_MODE_BRANCH",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, code, expected_rule in cases:
                with self.subTest(case=name):
                    p = root / f"{name}.py"
                    p.write_text(code, encoding="utf-8")
                    rep = be_gate.check_path_report(p, lang="en")
                    self.assertEqual(rep.status, "FAIL", f"{name}: got {rep}")
                    self.assertIn(expected_rule, {f.rule_id for f in rep.findings})

    def test_clean_adversarial_corpus_zero_false_positives(self) -> None:
        clean_code = (
            "import os\n"
            "import subprocess\n"
            "import httpx\n"
            "import requests\n\n"
            "SECRET = os.getenv('JWT_SECRET')\n"
            "EMPTY_OPT = os.getenv('API_TOKEN', '')\n\n"
            "def safe(items=None):\n"
            "    items = items or []\n"
            "    with httpx.Client(timeout=5.0) as client:\n"
            "        client.get('https://example.com')\n"
            "    try:\n"
            "        resp = requests.get('https://example.com', timeout=(3, 5))\n"
            "        subprocess.run(['echo', 'hi'], check=True)\n"
            "        return resp.status_code\n"
            "    except ValueError:\n"
            "        return None\n"
            "    except Exception:\n"
            "        raise\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # UTF-8 BOM file must parse cleanly without BE_PARSE_ERROR
            (root / "service.py").write_bytes(b"\xef\xbb\xbf" + clean_code.encode("utf-8"))
            (root / "tests").mkdir()
            (root / "tests" / "test_service.py").write_text(
                "import os\nif os.getenv('TESTING'):\n    pass\n",
                encoding="utf-8",
            )
            report = be_gate.check_path_report(root, lang="zh-CN")
            self.assertEqual(report.status, "PASS", report)
            self.assertEqual(report.findings, [])

    def test_parent_dir_named_test_does_not_disable_prod_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "test" / "proj"
            proj.mkdir(parents=True)
            (proj / "settings.py").write_text(
                "import os\nif os.getenv('TESTING'):\n    pass\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(proj, lang="en")
            self.assertEqual(rep.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep.findings], ["BE_PROD_TEST_MODE_BRANCH"])

    def test_unknown_and_error_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Nonexistent path -> ERROR exit 2
            missing = root / "does_not_exist.py"
            buf_err = io.StringIO()
            with redirect_stdout(buf_err):
                rc_err = be_gate.main(["check", str(missing), "--format", "json"])
            self.assertEqual(rc_err, 2)
            self.assertEqual(json.loads(buf_err.getvalue())["status"], "ERROR")

            # 2. Invalid locale -> exit 2 without traceback
            buf_stderr = io.StringIO()
            with redirect_stderr(buf_stderr):
                rc_loc = be_gate.main(["check", str(root), "--lang", "xx-INVALID"])
            self.assertEqual(rc_loc, 2)
            self.assertIn("[ERROR]", buf_stderr.getvalue())

            # 3. Dynamic kwargs / dynamic secret -> UNKNOWN (strict-unknown exits 1)
            dyn_cases = [
                ("dyn_http", "import requests\ndef f(u, **kw): return requests.get(u, **kw)\n"),
                ("dyn_sub", "import subprocess\ndef f(c, **kw): return subprocess.run(c, **kw)\n"),
                ("dyn_sec", "import os\nD = 'x'\nK = os.getenv('JWT_SECRET', D)\n"),
            ]
            for name, code in dyn_cases:
                with self.subTest(case=name):
                    p = root / f"{name}.py"
                    p.write_text(code, encoding="utf-8")
                    rep = be_gate.check_path_report(p, lang="en")
                    self.assertEqual(rep.status, "UNKNOWN", rep)
                    self.assertEqual(rep.findings, [])
                    self.assertTrue(rep.unknowns)

    def test_round2_p1_and_p2_edge_variants(self) -> None:
        cases = [
            (
                "client_default_overridden_none",
                "import httpx\nhttpx.Client(timeout=5).get('https://a.test', timeout=None)\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "derived_testing_eq",
                "import os\nTESTING = os.getenv('TESTING') == '1'\nif TESTING:\n    pass\n",
                "BE_PROD_TEST_MODE_BRANCH",
            ),
            (
                "derived_testing_bool",
                "import os\nFLAG = bool(os.getenv('TEST_MODE'))\nif FLAG:\n    pass\n",
                "BE_PROD_TEST_MODE_BRANCH",
            ),
            (
                "requests_sessions_submodule",
                "from requests.sessions import Session\nSession().post('https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "getenv_keyword_key",
                "import os\nP = os.getenv(key='DB_PASS', default='root')\n",
                "BE_HARDCODED_SECRET_FALLBACK",
            ),
            (
                "return_set_swallow",
                "try:\n    x = 1\nexcept Exception:\n    return set()\n",
                "BE_BARE_OR_SILENT_EXCEPT",
            ),
            (
                "urlopen_pos_none",
                "from urllib.request import urlopen\nurlopen('https://a.test', None, None)\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
            (
                "os_popen_shell",
                "import os\nos.popen('ls')\n",
                "BE_SUBPROCESS_SHELL_TRUE",
            ),
            (
                "httpx_stream_no_timeout",
                "import httpx\nhttpx.stream('GET', 'https://a.test')\n",
                "BE_HTTP_MISSING_TIMEOUT",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, code, expected in cases:
                with self.subTest(case=name):
                    p = root / f"{name}.py"
                    p.write_text(code, encoding="utf-8")
                    rep = be_gate.check_path_report(p, lang="en")
                    self.assertEqual(rep.status, "FAIL", f"{name}: got {rep}")
                    self.assertIn(expected, {f.rule_id for f in rep.findings})

            # Direct scan of tests/ dir + shell=None + UNKNOWN JSON passed=None
            tdir = root / "tests"
            tdir.mkdir()
            (tdir / "helper.py").write_text(
                "import os\nimport subprocess\n"
                "if os.getenv('TESTING'):\n    subprocess.run(['ls'], shell=None)\n",
                encoding="utf-8",
            )
            rep_tdir = be_gate.check_path_report(tdir, lang="en")
            self.assertEqual(rep_tdir.status, "PASS", rep_tdir)

            empty = root / "empty_sub"
            empty.mkdir()
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = be_gate.main(["check", str(empty), "--format", "json"])
            self.assertEqual(rc, 0)
            self.assertIsNone(json.loads(buf.getvalue())["passed"])

    def test_dogfood_own_scripts_directory_passes_clean(self) -> None:
        report = be_gate.check_path_report(ROOT / "scripts", lang="en")
        self.assertEqual(report.status, "PASS", f"Findings: {report.findings}")

    def test_exclude_and_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            vendor = base / "vendor"
            vendor.mkdir()
            (vendor / "bad.py").write_text("import os\nos.system('ls')\n", encoding="utf-8")
            (base / "ok.py").write_text("x = 1\n", encoding="utf-8")
            rep = be_gate.check_path_report(base, lang="zh-CN", exclude_paths=["vendor"])
            self.assertEqual(rep.status, "PASS")
            dot_cache = base / ".cache"
            dot_cache.mkdir()
            (dot_cache / "bad.py").write_text("import os\nos.system('ls')\n", encoding="utf-8")
            rep_dot = be_gate.check_path_report(
                base, lang="zh-CN", exclude_paths=["vendor", "cache"]
            )
            self.assertEqual(rep_dot.status, "FAIL")
        self.assertEqual(be_gate.main(["self-test"]), 0)

    def test_inprocess_transport_suppression_and_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            inproc = base / "asgi_ok.py"
            inproc.write_text(
                "import httpx\n"
                "from httpx import ASGITransport, WSGITransport\n"
                "t = ASGITransport(app=object())\n"
                "c1 = httpx.AsyncClient(transport=t)\n"
                "c2 = httpx.Client(transport=WSGITransport(app=object()))\n"
                "c3 = httpx.AsyncClient(app=object())\n"
                "c1.get('/health')\n"
                "c2.post('/items')\n"
                "c3.get('/ping')\n",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.check_path_report(inproc, lang="en").status, "PASS")

            ignored = base / "ignored.py"
            ignored.write_text(
                "import requests\n"
                "requests.get('https://legacy.example')  # gate-ignore: BE_HTTP_MISSING_TIMEOUT\n",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.check_path_report(ignored, lang="en").status, "PASS")

            legacy = base / "legacy.py"
            legacy.write_text("import requests\nrequests.get('https://a.test')\n", encoding="utf-8")
            bl = base / "baseline.json"
            self.assertEqual(be_gate.main(["check", str(legacy), "--write-baseline", str(bl)]), 0)
            self.assertEqual(be_gate.main(["check", str(legacy), "--baseline", str(bl)]), 0)
            legacy.write_text(
                "import requests\n# comment shift\nrequests.get('https://a.test')\n",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.main(["check", str(legacy), "--baseline", str(bl)]), 0)
            legacy.write_text(
                "import requests\n"
                "requests.get('https://a.test')\n"
                "requests.post('https://b.test')\n",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.main(["check", str(legacy), "--baseline", str(bl)]), 1)

            # Occurrence counting: 2 identical violations in baseline must catch a 3rd new one
            dup = base / "dup.py"
            dup.write_text(
                "import requests\nrequests.get('https://a.test')\nrequests.get('https://a.test')\n",
                encoding="utf-8",
            )
            bl2 = base / "bl2.json"
            self.assertEqual(be_gate.main(["check", str(dup), "--write-baseline", str(bl2)]), 0)
            self.assertEqual(be_gate.main(["check", str(dup), "--baseline", str(bl2)]), 0)
            dup.write_text(
                "import requests\n"
                "requests.get('https://a.test')\n"
                "requests.get('https://a.test')\n"
                "requests.get('https://a.test')\n",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.main(["check", str(dup), "--baseline", str(bl2)]), 1)

            # Cross-root baseline mismatch -> exit 2; missing target --write-baseline -> exit 2
            other = base / "other.py"
            other.write_text("import requests\nrequests.get('https://a.test')\n", encoding="utf-8")
            self.assertEqual(be_gate.main(["check", str(other), "--baseline", str(bl2)]), 2)
            self.assertEqual(
                be_gate.main(["check", str(base / "nope"), "--write-baseline", str(bl2)]), 2
            )

            # Dynamic transport parameter -> UNKNOWN (not FAIL)
            dyn = base / "dyn.py"
            dyn.write_text(
                "import httpx\n"
                "def call(transport):\n"
                "    c = httpx.AsyncClient(transport=transport)\n"
                "    return c.get('/ping')\n",
                encoding="utf-8",
            )
            rep_dyn = be_gate.check_path_report(dyn, lang="en")
            self.assertEqual(rep_dyn.status, "UNKNOWN")
            self.assertEqual(rep_dyn.unknowns[0].code, "BE_HTTP_DYNAMIC_TRANSPORT")

            unlisted = base / "unlisted.py"
            unlisted.write_text(
                "import aiohttp\nasync def fetch(url):\n"
                "    async with aiohttp.ClientSession() as s:\n        return await s.get(url)\n",
                encoding="utf-8",
            )
            rep_un = be_gate.check_path_report(unlisted, lang="en")
            self.assertEqual(rep_un.status, "UNKNOWN")
            self.assertEqual(rep_un.unknowns[0].code, "BE_HTTP_UNLISTED_CLIENT")
            self.assertEqual(be_gate.main(["check", str(unlisted), "--strict-unknown"]), 1)

            self_sess = base / "self_sess.py"
            self_sess.write_text(
                "import aiohttp\nclass Client:\n    def __init__(self):\n"
                "        self.session = aiohttp.ClientSession()\n    async def get(self, url):\n"
                "        return await self.session.get(url)\n",
                encoding="utf-8",
            )
            rep_ss = be_gate.check_path_report(self_sess, lang="en")
            self.assertEqual(rep_ss.status, "UNKNOWN")
            self.assertEqual(rep_ss.unknowns[0].code, "BE_HTTP_UNLISTED_CLIENT")

            u3 = base / "u3.py"
            u3.write_text(
                "import urllib3\ndef fetch(url):\n"
                "    return urllib3.PoolManager().urlopen(\x27GET\x27, url)\n",
                encoding="utf-8",
            )
            rep_u3 = be_gate.check_path_report(u3, lang="en")
            self.assertEqual(rep_u3.status, "UNKNOWN")
            self.assertEqual(rep_u3.unknowns[0].code, "BE_HTTP_UNLISTED_CLIENT")

            bad_ts = base / "api.ts"
            bad_ts.write_text(
                "export async function load(u: string) {\n"
                "  try { return await fetch(u); } catch (e) {}\n}\n",
                encoding="utf-8",
            )
            rep_ts = be_gate.check_path_report(bad_ts, lang="en")
            self.assertEqual(rep_ts.status, "FAIL")
            self.assertEqual(
                {f.rule_id for f in rep_ts.findings},
                {"BE_HTTP_MISSING_TIMEOUT", "BE_BARE_OR_SILENT_EXCEPT"},
            )

            good_ts = base / "ok.ts"
            good_ts.write_text(
                "export async function load() {\n"
                '  return await fetch("https://api.example.com/items", '
                "{ signal: AbortSignal.timeout(5000) });\n}\n",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.check_path_report(good_ts, lang="en").status, "PASS")

            url_fail_ts = base / "url_fail.ts"
            url_fail_ts.write_text(
                "export async function load() {\n"
                '  await fetch("https://api.example.com/items");\n'
                "  try { return 1; } catch (e) { return; }\n"
                "  const later = { signal: null };\n  return later;\n}\n",
                encoding="utf-8",
            )
            rep_url_fail = be_gate.check_path_report(url_fail_ts, lang="en")
            self.assertEqual(rep_url_fail.status, "FAIL")
            self.assertEqual(
                {f.rule_id for f in rep_url_fail.findings},
                {"BE_HTTP_MISSING_TIMEOUT", "BE_BARE_OR_SILENT_EXCEPT"},
            )

            dts = base / "types.d.ts"
            dts.write_text("declare function fetch(u: string): Promise<void>;\n", encoding="utf-8")
            self.assertEqual(
                be_gate.check_path_report(dts, lang="en").unknowns[0].code,
                "BE_NO_SCANNED_FILES",
            )

            ts_test = base / "api.test.ts"
            ts_test.write_text("fetch('https://x.test');\n", encoding="utf-8")
            self.assertEqual(be_gate.check_path_report(ts_test, lang="en").status, "PASS")

            decoy_js = base / "decoy.js"
            decoy_js.write_text(
                'const a = "fetch(url)";\nconst b = "catch (e) { return; }";\n',
                encoding="utf-8",
            )
            self.assertEqual(be_gate.check_path_report(decoy_js, lang="en").status, "PASS")

            null_sig = base / "null_sig.js"
            null_sig.write_text(
                "fetch('https://x.test', { signal: null });\n"
                "fetch('https://x.test', { signal: undefined });\n"
                "fetch('https://x.test', { signal: null as any });\n"
                "fetch('https://x.test', { signal: (null) });\n"
                "fetch('https://x.test', { signal: void 0 });\n"
                "fetch('https://x.test', { headers: { signal: 'x' } });\n"
                "const q = /'/;\nfetch('https://x.test');\n"
                "function clean(s) { return /['\"]/.test(s); }\nfetch('https://x.test');\n"
                "const arrow = () => /'/;\nfetch('https://x.test');\n",
                encoding="utf-8",
            )
            rep_null = be_gate.check_path_report(null_sig, lang="en")
            self.assertEqual(rep_null.status, "FAIL")
            self.assertEqual(len(rep_null.findings), 9)

    def test_wave2b_be_gate_hardening(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            up = root / "UPPER.PY"
            up.write_text(
                "import os" + chr(10) + "os.system(" + repr("ls") + ")",
                encoding="utf-8",
            )
            self.assertEqual(be_gate.check_path_report(up, lang="en").status, "FAIL")
            py_cases = root / "py_cases.py"
            py_cases.write_text(
                chr(10).join(
                    [
                        "import builtins, contextlib, os, subprocess, requests",
                        "with contextlib.suppress(Exception):",
                        "    pass",
                        "try:",
                        "    x = 1",
                        "except builtins.Exception:",
                        "    pass",
                        "subprocess.getoutput(" + repr("ls") + ")",
                        "match os.getenv(" + repr("TESTING") + "):",
                        "    case " + repr("1") + ": pass",
                        "for u in [" + repr("https://a.test") + "]:",
                        "    requests.get(u, timeout=5)",
                    ]
                ),
                encoding="utf-8",
            )
            rep_py = be_gate.check_path_report(py_cases, lang="en")
            self.assertEqual(rep_py.status, "FAIL")
            rules = {f.rule_id for f in rep_py.findings}
            self.assertIn("BE_BARE_OR_SILENT_EXCEPT", rules)
            self.assertIn("BE_SUBPROCESS_SHELL_TRUE", rules)
            self.assertIn("BE_PROD_TEST_MODE_BRANCH", rules)
            self.assertIn("BE_N_PLUS_ONE_LOOP_IO", rules)
            js_cases = root / "js_cases.ts"
            js_cases.write_text(
                chr(10).join(
                    [
                        "const f = fetch;",
                        "f(" + repr("https://a.test") + ");",
                        "axios.get(" + repr("https://a.test") + ");",
                        "got(" + repr("https://a.test") + ");",
                        "undici.request(" + repr("https://a.test") + ");",
                        "child_process.exec(" + repr("ls") + ");",
                        "const sec = process.env.API_SECRET || " + repr("dev") + ";",
                        "if (process.env.NODE_ENV === " + repr("test") + ") {}",
                        "Promise.resolve().catch(() => {});",
                        "async function load(ids: string[]) { for (const id of ids) {",
                        "await db.query(id); } }",
                    ]
                ),
                encoding="utf-8",
            )
            rep_js = be_gate.check_path_report(js_cases, lang="en")
            self.assertEqual(rep_js.status, "FAIL")
            js_rules = {f.rule_id for f in rep_js.findings}
            self.assertIn("BE_HTTP_MISSING_TIMEOUT", js_rules)
            self.assertIn("BE_SUBPROCESS_SHELL_TRUE", js_rules)
            self.assertIn("BE_HARDCODED_SECRET_FALLBACK", js_rules)
            self.assertIn("BE_PROD_TEST_MODE_BRANCH", js_rules)
            self.assertIn("BE_BARE_OR_SILENT_EXCEPT", js_rules)
            self.assertIn("BE_N_PLUS_ONE_LOOP_IO", js_rules)

    def test_unclosed_resource_and_async_create_task_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "leaks.py"
            bad.write_text(
                "import asyncio, sqlite3\n"
                "async def run():\n"
                "    asyncio.create_task(asyncio.sleep(0))\n"
                "def db():\n"
                "    c = sqlite3.connect(':memory:')\n"
                "    return 1\n",
                encoding="utf-8",
            )
            rep_bad = be_gate.check_path_report(bad, lang="en")
            self.assertEqual(rep_bad.status, "FAIL")
            self.assertEqual(len(rep_bad.findings), 2)
            self.assertTrue(
                all(f.rule_id == "BE_UNCLOSED_RESOURCE_OR_LEAK" for f in rep_bad.findings)
            )

            good = Path(tmp) / "clean_res.py"
            good.write_text(
                "import asyncio, sqlite3\n"
                "async def run():\n"
                "    t = asyncio.create_task(asyncio.sleep(0))\n"
                "    await t\n"
                "def db_factory():\n"
                "    return sqlite3.connect(':memory:')\n"
                "def db_closed():\n"
                "    c = sqlite3.connect(':memory:')\n"
                "    try:\n"
                "        return c.execute('SELECT 1').fetchone()\n"
                "    finally:\n"
                "        c.close()\n",
                encoding="utf-8",
            )
            rep_good = be_gate.check_path_report(good, lang="en")
            self.assertEqual(rep_good.status, "PASS", rep_good.findings)

    def test_js_foreach_async_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            js = Path(tmp) / "worker.ts"
            js.write_text("items.forEach(async (x) => await save(x));\n", encoding="utf-8")
            rep = be_gate.check_path_report(js, lang="en")
            self.assertEqual(rep.status, "FAIL")
            self.assertEqual(rep.findings[0].rule_id, "BE_FOREACH_ASYNC")

    def test_go_and_rust_native_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "svc.go").write_text(
                "package main\n"
                'import "net/http"\n'
                "func fetchAll(urls []string) {\n"
                '    http.Get("https://example.com")\n'
                "    for _, u := range urls {\n"
                "        go func(x string) { _ = x }(u)\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "svc_test.go").write_text(
                'package main\nimport "net/http"\nfunc TestX() { http.Get("https://x") }\n',
                encoding="utf-8",
            )
            (base / "build.rs").write_text("fn main() { Some(1).unwrap(); }\n", encoding="utf-8")
            (base / "odd_lt.rs").write_text(
                "fn odd_lifetime_does_not_hide_unwrap<'a>(x: &str) {\n"
                "    let _ = Some(x).unwrap();\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "main.rs").write_text(
                "fn run() {\n"
                "    let v: Option<i32> = Some(1);\n"
                "    let _ = v.unwrap();\n"
                "}\n"
                "#[cfg(test)]\n"
                "mod tests {\n"
                "    #[test]\n"
                "    fn ok() { let _ = Some(1).unwrap(); }\n"
                "}\n"
                "#[cfg(all(test, windows))]\n"
                "mod win_tests {\n"
                "    fn ok_win() { let _ = Some(1).unwrap(); }\n"
                "}\n"
                "#[cfg(not(test))]\n"
                "fn prod_after_cfg_not_test() { let _ = Some(1).unwrap(); }\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            rule_ids = [f.rule_id for f in rep.findings]
            self.assertEqual(rule_ids.count("BE_GO_UNHANDLED_ERR_OR_GOROUTINE"), 2)
            self.assertEqual(rule_ids.count("BE_RUST_UNWRAP_IN_PROD"), 3)

    def test_ts_retry_loop_not_flagged_as_n_plus_one(self) -> None:
        code = (
            "async function retryFetch(url: string, signal: AbortSignal) {\n"
            "  for (let attempt = 0; attempt <= 2; attempt++) {\n"
            "    const res = await fetch(url, { signal });\n"
            "    if (res.ok) return res;\n"
            "  }\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "client.ts"
            fp.write_text(code, encoding="utf-8")
            rep = be_gate.check_path_report(fp, lang="en")
            n1 = [f for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"]
            self.assertEqual(n1, [])

    def test_readability_complexity_warning_non_blocking(self) -> None:
        code = (
            "def flat_elif(x: int) -> int:\n"
            "    if x == 1: return 1\n"
            "    elif x == 2: return 2\n"
            "    elif x == 3: return 3\n"
            "    elif x == 4: return 4\n"
            "    elif x == 5: return 5\n"
            "    return 0\n\n"
            "def deep_fn(a, b, c, d, e, f, g):\n"
            "    if a:\n"
            "        for i in b:\n"
            "            if c:\n"
            "                while d:\n"
            "                    if e:\n"
            "                        return f + g\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "mod.py"
            target.write_text(code, encoding="utf-8")
            rep = be_gate.check_path_report(target, lang="en")
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(rep.findings, [])
            self.assertEqual(len(rep.warnings), 1)
            (target.parent / "dead.py").write_text(
                "# def old():\n#     x = 1\n#     if x:\n#         return x\n# return 0\n",
                encoding="utf-8",
            )
            rep2 = be_gate.check_path_report(target.parent / "dead.py", lang="en")
            self.assertEqual(rep2.status, "PASS")
            self.assertEqual([w.rule_id for w in rep2.warnings], ["BE_COMMENTED_DEAD_CODE"])
            self.assertEqual(rep.warnings[0].rule_id, "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING")
            self.assertIn("nesting 5 > 4", rep.warnings[0].detail)
            self.assertIn("7 params > 6", rep.warnings[0].detail)

    def test_go_and_rust_deep_nesting_positive_and_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            go_bad = base / "deep.go"
            go_bad.write_text(
                "package main\nfunc f(a bool) {\n  if a {\n    for {\n      if a {\n"
                "        for {\n          if a {\n            if a {\n              _ = 1\n"
                "            }\n          }\n        }\n      }\n    }\n  }\n}\n",
                encoding="utf-8",
            )
            go_ok = base / "ok.go"
            go_ok.write_text(
                'package main\nfunc g() string { return "{{{{{{}}" }\n',
                encoding="utf-8",
            )
            rs_bad = base / "deep.rs"
            rs_bad.write_text(
                "fn f(a: bool) {\n  if a {\n    loop {\n      if a {\n"
                "        loop {\n          if a {\n            if a {\n              let _ = 1;\n"
                "            }\n          }\n        }\n      }\n    }\n  }\n}\n",
                encoding="utf-8",
            )
            rs_ok = base / "ok.rs"
            rs_ok.write_text(
                'fn g() -> &str { "{{{{{{}}" }\n',
                encoding="utf-8",
            )
            self.assertEqual(
                [w.rule_id for w in be_gate.check_path_report(go_bad, lang="en").warnings],
                ["BE_HIGH_COMPLEXITY_OR_DEEP_NESTING"],
            )
            self.assertEqual(be_gate.check_path_report(go_ok, lang="en").warnings, [])
            self.assertEqual(
                [w.rule_id for w in be_gate.check_path_report(rs_bad, lang="en").warnings],
                ["BE_HIGH_COMPLEXITY_OR_DEEP_NESTING"],
            )
            self.assertEqual(be_gate.check_path_report(rs_ok, lang="en").warnings, [])

    def test_prod_boundary_rules_positive_and_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "src"
            src.mkdir()
            (src / "bad_mock.py").write_text(
                "from tests.fixtures import seed_user\n", encoding="utf-8"
            )
            (src / "bad_loopback.py").write_text(
                'import os\nAPI_URL = os.getenv("API_URL", "http://localhost:8000/v1")\n',
                encoding="utf-8",
            )
            (src / "bad_silent.py").write_text(
                'def load_user(uid: str):\n    """Load user.\n\n'
                '    Raises:\n        OSError: on I/O failure.\n    """\n'
                "    try:\n        return fetch(uid)\n"
                "    except OSError:\n        return None\n",
                encoding="utf-8",
            )
            (src / "bad_auth.py").write_text('ALL_SCOPES = ["read", "admin"]\n', encoding="utf-8")
            (src / "bad_tls.ts").write_text(
                "import { seed } from '../mocks/db';\n"
                'const API = process.env.API_URL || "http://localhost:3000";\n'
                'process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0";\n'
                "async function load() { try { return await runJob(); } "
                "catch (e) { return []; } }\n",
                encoding="utf-8",
            )
            rep_js = be_gate.check_path_report(src / "bad_tls.ts", lang="en")
            self.assertEqual(
                {f.rule_id for f in rep_js.findings},
                {
                    "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
                    "BE_PROD_LOCALHOST_OR_LOOPBACK",
                    "BE_AUTH_DEV_BYPASS",
                    "BE_SILENT_EXCEPTION_FALLBACK",
                },
            )
            rep_bad = be_gate.check_path_report(base, lang="en")
            rule_ids = {f.rule_id for f in rep_bad.findings}
            self.assertTrue(
                {
                    "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
                    "BE_PROD_LOCALHOST_OR_LOOPBACK",
                    "BE_SILENT_EXCEPTION_FALLBACK",
                    "BE_AUTH_DEV_BYPASS",
                }.issubset(rule_ids),
                rule_ids,
            )

            ok_dir = base / "clean"
            tests_dir = ok_dir / "tests"
            clean_src = ok_dir / "src"
            tests_dir.mkdir(parents=True)
            clean_src.mkdir(parents=True)
            (tests_dir / "test_ok.py").write_text(
                "import os\n"
                "from tests.fixtures import seed_user\n"
                'URL = "http://localhost:8000"\nALL_SCOPES = ["*"]\n'
                'KEY = os.getenv("OPENAI_API_KEY", "test-mock-key")\n',
                encoding="utf-8",
            )
            (clean_src / "good.py").write_text(
                "import os\nAPI_URL = os.environ['API_URL']\n"
                "def load(u):\n    try:\n        return fetch(u)\n"
                "    except (get_exc(), KeyError):\n        return None\n"
                "    except OSError:\n        raise\n",
                encoding="utf-8",
            )
            pw_dir = ok_dir / "playwright"
            pw_dir.mkdir()
            (pw_dir / "setup.ts").write_text(
                "import { u } from '../fixtures/users';\n"
                'const url = process.env.URL || "http://localhost:3000";\n',
                encoding="utf-8",
            )
            libs_dir = ok_dir / "ui" / "public" / "libs" / "prism"
            libs_dir.mkdir(parents=True)
            (libs_dir / "prism.js").write_text(
                "try { init(); } catch (e) {}\n",
                encoding="utf-8",
            )
            rep_ok = be_gate.check_path_report(ok_dir, lang="en")
            self.assertEqual(rep_ok.findings, [])

    def test_cross_file_n_plus_one_helper_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "db_helpers.py").write_text(
                "def fetch_user(cur, uid: str):\n    return cur.execute('SELECT 1', (uid,))\n",
                encoding="utf-8",
            )
            (base / "service.py").write_text(
                "from db_helpers import fetch_user\n"
                "def load_all(cur, ids):\n"
                "    out = []\n"
                "    for uid in ids:\n"
                "        out.append(fetch_user(cur, uid))\n"
                "    return out\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            self.assertTrue(any(f.rule_id == "BE_N_PLUS_ONE_LOOP_IO" for f in rep.findings))

    def test_retry_loop_exempt_from_n_plus_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "retry_client.py"
            fp.write_text(
                "import requests\n"
                "def fetch_with_retry(url: str):\n"
                "    for attempt in range(3):\n"
                "        resp = requests.get(url, timeout=5)\n"
                "        if resp.status_code == 200:\n"
                "            return resp\n"
                "    return None\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(fp, lang="en")
            self.assertFalse(
                any(f.rule_id == "BE_N_PLUS_ONE_LOOP_IO" for f in rep.findings),
                rep.findings,
            )

    def test_method_call_n_plus_one_and_attempt_var_not_exempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "repo.py").write_text(
                "class Repo:\n"
                "    def load(self, cur, k: str):\n"
                "        return cur.execute('SELECT 1', (k,))\n",
                encoding="utf-8",
            )
            (base / "views.py").write_text(
                "import requests\n"
                "def handler(repo, cur, keys: list[str], attempt_urls: list[str]):\n"
                "    for k in keys:\n"
                "        repo.load(cur, k)\n"
                "    for attempt in attempt_urls:\n"
                "        requests.get(attempt, timeout=5)\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base / "views.py", lang="en")
            n1 = [f for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"]
            self.assertEqual(len(n1), 2, n1)

    def test_loop_iter_expr_exempt_and_dao_get_and_try_attempt_caught(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "dao.py").write_text(
                "class Repo:\n"
                "    def get(self, cur, k: str):\n"
                "        return cur.execute('SELECT 1', (k,))\n"
                "def fetch_batch(cur):\n"
                "    return cur.fetchall()\n",
                encoding="utf-8",
            )
            (base / "api.py").write_text(
                "from dao import fetch_batch\n"
                "def handler(repo, cur, keys: list[str], attempt_urls: list[str]):\n"
                "    out = []\n"
                "    for row in fetch_batch(cur):\n"
                "        out.append(row)\n"
                "    for k in keys:\n"
                "        repo.get(cur, k)\n"
                "    for attempt in attempt_urls:\n"
                "        try:\n"
                "            repo.get(cur, attempt)\n"
                "        except RuntimeError:\n"
                "            pass\n"
                "    return out\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base / "api.py", lang="en")
            n1 = [f for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"]
            self.assertEqual([f.line for f in n1], [7, 10], n1)

            (base / "api2.py").write_text(
                "def handler(self, cur, keys: list[str]):\n"
                "    for k in keys:\n"
                "        self.user_repo.get(cur, k)\n",
                encoding="utf-8",
            )
            rep2 = be_gate.check_path_report(base / "api2.py", lang="en")
            n1_2 = [f for f in rep2.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"]
            self.assertEqual([f.line for f in n1_2], [3], n1_2)

    def test_http_missing_timeout_exempt_in_test_files_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "tests").mkdir()
            (base / "tests" / "test_client.py").write_text(
                "import requests\n"
                "def test_ok():\n"
                "    return requests.get('https://example.test')\n",
                encoding="utf-8",
            )
            (base / "client.py").write_text(
                "import requests\ndef fetch():\n    return requests.get('https://example.test')\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            http_hits = [f.file for f in rep.findings if f.rule_id == "BE_HTTP_MISSING_TIMEOUT"]
            self.assertEqual(http_hits, ["client.py"], rep.findings)

    def test_python_builtins_and_container_methods_not_flagged_as_cross_file_n_plus_one(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "routes.py").write_text(
                "def list(cur):\n    return cur.execute('SELECT 1')\n"
                "def items(cur):\n    return cur.execute('SELECT 2')\n"
                "def add(cur, v):\n    return cur.execute('INSERT INTO t VALUES (?)', (v,))\n",
                encoding="utf-8",
            )
            (base / "logic.py").write_text(
                "def transform(rows: list[dict[str, int]]) -> list[tuple[str, int]]:\n"
                "    seen: set[str] = set()\n"
                "    out: list[tuple[str, int]] = []\n"
                "    for row in rows:\n"
                "        keys = list(row.keys())\n"
                "        for k, v in row.items():\n"
                "            seen.add(k)\n"
                "            out.append((k, v))\n"
                "    return out\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            n1 = [f for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"]
            self.assertEqual(n1, [], n1)

    def test_go_and_rust_cross_file_n_plus_one_from_repo_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "store.go").write_text(
                "package main\nfunc fetchRow(id string) { db.Query(id) }\n",
                encoding="utf-8",
            )
            (base / "ui.js").write_text(
                "export async function delete(id) { return await fetch(id); }\n",
                encoding="utf-8",
            )
            (base / "clean.go").write_text(
                "package main\n"
                "func cleanMap(m map[string]int, ids []string) {\n"
                "    for _, id := range ids { delete(m, id); url.Parse(id) }\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "handler.go").write_text(
                "package main\n"
                "func handle(ids []string) {\n"
                "    for _, id := range ids { fetchRow(id) }\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "repo.rs").write_text(
                "pub async fn load_item(pool: &Pool) {\n"
                '    sqlx::query("SELECT 1").fetch_one(pool).await;\n'
                "}\n"
                "pub async fn start(client: &reqwest::Client) {\n"
                '    let _ = client.get("https://example.test").send().await;\n'
                "}\n",
                encoding="utf-8",
            )
            (base / "tunnel.rs").write_text(
                "pub trait TunnelProvider { fn start(&mut self); }\n"
                "pub struct DisabledTunnel;\n"
                "impl TunnelProvider for DisabledTunnel {\n"
                "    fn start(&mut self) {}\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "svc.rs").write_text(
                "pub async fn run_all(ids: Vec<i64>, pool: &Pool) {\n"
                "    for _id in ids { load_item(pool).await; }\n"
                "}\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            n1_files = sorted(f.file for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO")
            self.assertEqual(n1_files, ["handler.go", "svc.rs"], rep.findings)

    def test_java_cross_file_n_plus_one_and_empty_catch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "UserRepo.java").write_text(
                "public class UserRepo {\n"
                '    public void findUser(long id) { jdbcTemplate.queryForObject("S", id); }\n'
                "}\n",
                encoding="utf-8",
            )
            (base / "UserSvc.java").write_text(
                "public class UserSvc {\n"
                "    public void syncAll(long[] ids) {\n"
                "        for (long id : ids) { findUser(id); }\n"
                "        try { work(); } catch (Exception e) {}\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            rules = sorted(f.rule_id for f in rep.findings)
            self.assertEqual(
                rules, ["BE_BARE_OR_SILENT_EXCEPT", "BE_N_PLUS_ONE_LOOP_IO"], rep.findings
            )

    def test_skips_non_prod_examples_and_benches_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "examples").mkdir()
            (base / "examples" / "demo.rs").write_text(
                "fn main() { let _ = Some(1).unwrap(); }\n", encoding="utf-8"
            )
            (base / "src").mkdir()
            (base / "src" / "lib.rs").write_text("pub fn ok() -> i32 { 1 }\n", encoding="utf-8")
            rep = be_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "PASS", rep.findings)

    def test_read_source_safely_guards_oversized_and_decode_errors(self) -> None:
        import gate_common

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            giant = base / "giant.js"
            giant.write_text("x" * 64, encoding="utf-8")
            text, err = gate_common.read_source_safely(giant, max_bytes=32)
            self.assertIsNone(text)
            self.assertTrue(err and err.startswith("file_too_large:"), err)

            bad_enc = base / "legacy.py"
            bad_enc.write_bytes(b"\xff\xfe\x00\x80")
            text2, err2 = gate_common.read_source_safely(bad_enc)
            self.assertIsNone(text2)
            self.assertTrue(err2 and err2.startswith("decode_error:"), err2)

    def test_java_if_before_close_go_zero_const_mul_and_rust_drop_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "Reader.java").write_text(
                "import java.io.*;\n"
                "public class Reader {\n"
                "    public int readOne(String p, boolean flag) throws Exception {\n"
                "        if (flag) { log(); }\n"
                "        FileInputStream fis = new FileInputStream(p);\n"
                "        fis.close();\n"
                "        return 0;\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "client.go").write_text(
                'package main\nimport ("net/http"; "time")\n'
                "const defaultTimeout = time.Second * 0\n"
                "var c = &http.Client{Timeout: defaultTimeout}\n",
                encoding="utf-8",
            )
            (base / "state.rs").write_text(
                "pub async fn bad1(m: &std::sync::Mutex<i32>, cond: bool) {\n"
                "    let g = m.lock();\n"
                "    if cond { drop(g); }\n"
                "    do_io().await;\n"
                "}\n"
                "pub async fn bad2(m: &std::sync::Mutex<i32>) {\n"
                "    let g = m.lock();\n"
                "    let _f = || drop(g);\n"
                "    do_io().await;\n"
                "}\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            got = sorted((f.file, f.line, f.rule_id) for f in rep.findings)
            self.assertEqual(
                got,
                [
                    ("client.go", 4, "BE_GO_UNHANDLED_ERR_OR_GOROUTINE"),
                    ("state.rs", 2, "BE_UNCLOSED_RESOURCE_OR_LEAK"),
                    ("state.rs", 7, "BE_UNCLOSED_RESOURCE_OR_LEAK"),
                ],
                rep.findings,
            )

    def test_cleanup_and_logged_fallback_except_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "ok.py").write_text(
                "import logging\n"
                "logger = logging.getLogger(__name__)\n"
                "def cleanup(pipe):\n"
                "    try:\n"
                "        pipe.close()\n"
                "    except Exception:\n"
                "        pass\n"
                "def check_health(client):\n"
                "    try:\n"
                "        return client.ping()\n"
                "    except Exception:\n"
                "        logger.warning('health failed')\n"
                "        return False\n",
                encoding="utf-8",
            )
            (base / "ok.js").write_text(
                "async function run(client) {\n"
                "  try { return await client.eval(); }\n"
                "  finally { await client.close().catch(() => {}); }\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "bad.js").write_text(
                "function load() { fetchUser().catch(() => {}); }\n",
                encoding="utf-8",
            )
            rep_ok_py = be_gate.check_path_report(base / "ok.py", lang="en")
            self.assertEqual(rep_ok_py.status, "PASS", rep_ok_py.findings)
            rep_ok_js = be_gate.check_path_report(base / "ok.js", lang="en")
            self.assertEqual(rep_ok_js.status, "PASS", rep_ok_js.findings)
            rep_bad_js = be_gate.check_path_report(base / "bad.js", lang="en")
            self.assertEqual(
                [f.rule_id for f in rep_bad_js.findings],
                ["BE_BARE_OR_SILENT_EXCEPT"],
            )

    def test_fetch_spread_options_with_signal_in_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "ok.js").write_text(
                "async function callApi(url, headers) {\n"
                "  const controller = new AbortController();\n"
                "  const fetchOptions = {\n"
                "    method: 'POST',\n"
                "    headers: { 'User-Agent': 'x', ...headers },\n"
                "    signal: controller.signal,\n"
                "  };\n"
                "  return fetch(url, { ...fetchOptions, redirect: 'manual' });\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "bad.js").write_text(
                "async function callApi(url, headers) {\n"
                "  const fetchOptions = { method: 'POST', headers: { ...headers } };\n"
                "  return fetch(url, { ...fetchOptions, redirect: 'manual' });\n"
                "}\n",
                encoding="utf-8",
            )
            rep_ok = be_gate.check_path_report(base / "ok.js", lang="en")
            self.assertEqual(rep_ok.status, "PASS", rep_ok.findings)
            rep_bad = be_gate.check_path_report(base / "bad.js", lang="en")
            self.assertEqual([f.rule_id for f in rep_bad.findings], ["BE_HTTP_MISSING_TIMEOUT"])

    def test_rust_channel_drain_while_let_not_flagged_as_n_plus_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "helper.rs").write_text(
                "pub async fn restart_core(pool: &Pool) {\n"
                '    sqlx::query("SELECT 1").fetch_one(pool).await;\n'
                "}\n",
                encoding="utf-8",
            )
            (base / "supervisor.rs").write_text(
                "pub async fn run(rx: &Receiver<String>, ids: Vec<&str>, pool: &Pool) {\n"
                "    while let Ok(_msg) = rx.try_recv() {\n"
                "        restart_core(pool).await;\n"
                "    }\n"
                "    for _url in ids {\n"
                "        restart_core(pool).await;\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            n1_lines = [
                (f.file, f.line) for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"
            ]
            self.assertEqual(n1_lines, [("supervisor.rs", 6)], rep.findings)

    def test_bounded_redirect_loop_not_flagged_as_n_plus_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "fetcher.py").write_text(
                "import httpx\n"
                "_MAX_REDIRECTS = 5\n"
                "async def fetch(url: str) -> str:\n"
                "    async with httpx.AsyncClient(timeout=10) as client:\n"
                "        for _hop in range(_MAX_REDIRECTS + 1):\n"
                "            resp = await client.get(url)\n"
                "            if resp.status_code != 302:\n"
                "                return resp.text\n"
                "    return ''\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base / "fetcher.py", lang="en")
            n1 = [f for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"]
            self.assertEqual(n1, [], rep.findings)

    def test_go_retry_and_failover_loop_not_flagged_as_n_plus_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "client.go").write_text(
                "package main\nfunc forwardUpstream(req string) error { return http.Post(req) }\n",
                encoding="utf-8",
            )
            (base / "handler.go").write_text(
                "package main\n"
                "func handleFailover(req string) error {\n"
                "    for {\n"
                "        err := forwardUpstream(req)\n"
                "        if err == nil { return nil }\n"
                "        if isFailoverExhausted(err) { return err }\n"
                "    }\n"
                "}\n"
                "func handleBatch(reqs []string) {\n"
                "    for _, r := range reqs {\n"
                "        _ = forwardUpstream(r)\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            rep = be_gate.check_path_report(base, lang="en")
            n1_lines = [
                (f.file, f.line) for f in rep.findings if f.rule_id == "BE_N_PLUS_ONE_LOOP_IO"
            ]
            self.assertEqual(n1_lines, [("handler.go", 11)], rep.findings)


if __name__ == "__main__":
    unittest.main()
