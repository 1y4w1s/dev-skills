from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import test_gate  # noqa: E402


class TestTestGate(unittest.TestCase):
    def test_detects_all_python_and_js_rules(self) -> None:
        bad_py = chr(10).join(
            [
                "import os, sys, time, pytest, requests",
                "from pathlib import Path",
                "from unittest.mock import patch",
                "@pytest.mark.skip",
                "def test_bad():",
                "    time.sleep(0.1)",
                "    Path.home()",
                '    requests.get("https://prod.internal/api")',
                "    assert True",
                "    try:",
                "        pass",
                "    except ValueError:",
                "        assert False",
                "    sys.exit(0)",
                "def test_empty():",
                "    x = 1 + 1",
                "@patch('app.svc.a')",
                "@patch('app.svc.b')",
                "@patch('app.svc.c')",
                "def test_overmocked(a, b, c):",
                "    assert a is not None",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            p = base / "test_bad.py"
            p.write_text(bad_py, encoding="utf-8")
            rep = test_gate.check_path_report(p, lang="en")
            self.assertEqual(rep.status, "FAIL")
            expected = set(test_gate.TEST_RULE_IDS) - {
                "TEST_DECODE_ERROR",
                "TEST_OVERMOCKED_CORE",
            }
            self.assertEqual({f.rule_id for f in rep.findings}, expected)
            self.assertEqual([w.rule_id for w in rep.warnings], ["TEST_OVERMOCKED_CORE"])
            js = base / "app.spec.ts"
            js.write_text(
                chr(10).join(
                    [
                        'test.only("x", async ({ page }) => {',
                        "  await page.waitForTimeout(100);",
                        '  try { await page.click("#a"); } catch (e) { expect(true).toBe(true); }',
                        "  process.exit(0);",
                        "});",
                    ]
                ),
                encoding="utf-8",
            )
            r_js = test_gate.check_path_report(js, lang="en")
            self.assertEqual(r_js.status, "FAIL")
            js_ids = {f.rule_id for f in r_js.findings}
            self.assertIn("TEST_PROCESS_EXIT", js_ids)
            self.assertIn("TEST_UNREASONED_SKIP", js_ids)
            self.assertIn("TEST_SLEEP_WAIT", js_ids)
            self.assertIn("TEST_TRIVIAL_ASSERT", js_ids)
            self.assertIn("TEST_CONDITIONAL_ASSERT", js_ids)

    def test_clean_and_self_test_and_decode_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            good = base / "test_ok.py"
            good.write_text(
                "import pytest"
                + chr(10)
                + '@pytest.mark.skip(reason="manual")'
                + chr(10)
                + "def test_ok(tmp_path):"
                + chr(10)
                + '    assert (tmp_path / "a").name == "a"'
                + chr(10),
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(good, lang="zh-CN").status, "PASS")
            gbk = base / "test_gbk.py"
            gbk.write_bytes("# 中文".encode("gbk"))
            rep_gbk = test_gate.check_path_report(gbk, lang="en")
            self.assertEqual(rep_gbk.status, "UNKNOWN")
            self.assertEqual(rep_gbk.unknowns[0].code, "TEST_DECODE_ERROR")
        self.assertEqual(test_gate.main(["self-test"]), 0)

    def test_redteam_alias_and_js_block_bypass_hardening(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            py = base / "test_alias.py"
            py.write_text(
                "from sys import exit"
                + chr(10)
                + "from time import sleep"
                + chr(10)
                + "def test_x():"
                + chr(10)
                + "    sleep(1)"
                + chr(10)
                + "    assert not False"
                + chr(10)
                + "    exit(0)"
                + chr(10),
                encoding="utf-8",
            )
            r_py = test_gate.check_path_report(py, lang="en")
            self.assertEqual(
                {f.rule_id for f in r_py.findings},
                {"TEST_SLEEP_WAIT", "TEST_TRIVIAL_ASSERT", "TEST_PROCESS_EXIT"},
            )
            js = base / "blocks.spec.ts"
            js.write_text(
                "it('a', () => { expect(1).toBe(2); });"
                + chr(10)
                + "it('b', async () => { await new Promise(r => setTimeout(r, 100)); });"
                + chr(10),
                encoding="utf-8",
            )
            r_js = test_gate.check_path_report(js, lang="en")
            self.assertEqual(
                {f.rule_id for f in r_js.findings}, {"TEST_SLEEP_WAIT", "TEST_NO_ASSERTION"}
            )

    def test_js_https_url_not_stripped_as_comment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "api.test.ts"
            p.write_text(
                "it("
                + chr(39)
                + "hits prod"
                + chr(39)
                + ", async () => { expect(await fetch("
                + chr(34)
                + "https://api.prod.com/v1"
                + chr(34)
                + ")).toBeTruthy(); });"
                + chr(10),
                encoding="utf-8",
            )
            rep = test_gate.check_path_report(p, lang="en")
            self.assertEqual([f.rule_id for f in rep.findings], ["TEST_REAL_ENV_LEAK"])

    def test_stdio_and_env_patches_not_flagged_as_overmocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test_io_ok.py"
            p.write_text(
                "import io, sys\nfrom unittest.mock import patch\n"
                "def test_cli():\n"
                "    with patch.dict('os.environ', {'X': '1'}), "
                "patch.object(sys, 'stdin', io.StringIO('')), "
                "patch.object(sys, 'stdout', io.StringIO()):\n"
                "        assert sys.stdin.read() == ''\n",
                encoding="utf-8",
            )
            rep = test_gate.check_path_report(p, lang="en")
            self.assertEqual(rep.status, "PASS", rep.findings)

    def test_playwright_destructured_param_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "admin.spec.ts"
            p.write_text(
                'import { expect, test } from "@playwright/test";\n'
                'test("shows heading", async ({ page }) => {\n'
                '  await page.goto("/admin");\n'
                '  await expect(page.getByRole("heading")).toBeVisible();\n'
                "});\n",
                encoding="utf-8",
            )
            rep = test_gate.check_path_report(p, lang="en")
            self.assertEqual(rep.status, "PASS", rep.findings)

    def test_go_and_rust_unreasoned_skip_positive_and_negative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            go_bad = base / "foo_test.go"
            go_bad.write_text(
                "package foo\nfunc TestX(t *testing.T) { t.SkipNow() }\n",
                encoding="utf-8",
            )
            go_ok = base / "bar_test.go"
            go_ok.write_text(
                'package foo\nfunc TestY(t *testing.T) { t.Skip("needs docker") }\n',
                encoding="utf-8",
            )
            rs_bad = base / "lib_test.rs"
            rs_bad.write_text(
                "#[test]\n#[ignore]\nfn it_works() { assert_eq!(1, 1); }\n",
                encoding="utf-8",
            )
            rs_ok = base / "ok_test.rs"
            rs_ok.write_text(
                '#[test]\n#[ignore = "requires network"]\nfn it_works() { assert_eq!(1, 1); }\n',
                encoding="utf-8",
            )
            self.assertEqual(
                [f.rule_id for f in test_gate.check_path_report(go_bad, lang="en").findings],
                ["TEST_UNREASONED_SKIP"],
            )
            self.assertEqual(test_gate.check_path_report(go_ok, lang="en").status, "PASS")
            self.assertEqual(
                [f.rule_id for f in test_gate.check_path_report(rs_bad, lang="en").findings],
                ["TEST_UNREASONED_SKIP"],
            )
            self.assertEqual(test_gate.check_path_report(rs_ok, lang="en").status, "PASS")

            pw_ok = base / "pw.spec.ts"
            pw_ok.write_text(
                'test("conditional", async () => {\n'
                '  test.skip(!process.env.SPLIT, "single-domain setup");\n'
                "  expect(res.ok).toBe(true);\n});\n",
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(pw_ok, lang="en").status, "PASS")

            go_clean = base / "field_test.go"
            go_clean.write_text(
                'package core\nfunc TestField(t *testing.T) { if 1 != 1 { t.Fatalf("bad") } }\n',
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(go_clean, lang="en").status, "PASS")

            node_assert = base / "embed.test.ts"
            node_assert.write_text(
                'it("embeds", async () => { assert.deepStrictEqual(res, [1, 2]); });\n',
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(node_assert, lang="en").status, "PASS")
            vitest_cases = base / "vitest_cases.test.ts"
            vitest_cases.write_text(
                "it('returns {brace}', () => expect(res).toBe(1));\n"
                "it('generic', () => { expectTypeOf<string>('a').toBeString(); });\n"
                "it('nested_generic', () => {\n"
                "  expectTypeOf<IsLiteralUnion<'a' | 'b', string>>().toEqualTypeOf<true>();\n"
                "});\n"
                "it('type_expect', () => { type verify = Expect<Equal<A, B>>; });\n"
                "it('helper', runSharedCase);\n",
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(vitest_cases, lang="en").status, "PASS")

            fp_cases = base / "test_real_world_fp.py"
            fp_cases.write_text(
                "import pytest\n"
                "def _run(x):\n"
                "    assert x > 0\n"
                "def test_helper_assert():\n"
                "    _run(1)\n"
                "def test_try_else_fail():\n"
                "    try:\n"
                "        raise RuntimeError('boom')\n"
                "    except RuntimeError as exc:\n"
                "        assert 'boom' in str(exc)\n"
                "    else:\n"
                "        raise AssertionError('expected error')\n"
                "def test_value_obj_eq():\n"
                "    assert dict(a=1) == dict(a=1)\n"
                "def test_fstring_skip(flag):\n"
                "    if not flag:\n"
                "        pytest.skip(f'missing {flag}')\n"
                "    assert flag\n"
                "class TestClassHelpers:\n"
                "    def _verify(self, v):\n"
                "        assert v == 1\n"
                "    def test_nested_task_fixture(self):\n"
                "        def test_task():\n"
                "            pass\n"
                "        self._verify(1)\n",
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(fp_cases, lang="en").status, "PASS")

            import gate_common

            (base / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
            (base / "examples").mkdir()
            ctx = gate_common.detect_repo_context(base)
            self.assertIn("python", ctx["languages"])
            self.assertIn("pytest", ctx["test_frameworks"])
            self.assertTrue(ctx["has_examples_dir"])
            self.assertTrue(gate_common.is_non_prod_path(Path("examples/demo.py")))
            self.assertFalse(gate_common.is_non_prod_path(Path("src/app.py")))

            java_bad = base / "OrderServiceTest.java"
            java_bad.write_text(
                "public class OrderServiceTest {\n"
                "    @Test\n"
                "    public void noAssert() { doWork(); }\n"
                "    @Disabled\n"
                "    @Test\n"
                "    public void skipped() { assertEquals(1, 1); }\n"
                "}\n",
                encoding="utf-8",
            )
            rep_jb = test_gate.check_path_report(java_bad, lang="en")
            self.assertEqual(
                sorted(f.rule_id for f in rep_jb.findings),
                ["TEST_NO_ASSERTION", "TEST_UNREASONED_SKIP"],
                rep_jb.findings,
            )

            java_ok = base / "OrderGoodTest.java"
            java_ok.write_text(
                "@DisabledInNativeImage\n"
                "public class OrderGoodTest {\n"
                '    @Disabled("waiting for upstream fix")\n'
                "    @Test\n"
                "    public void ok() { assertThat(1).isEqualTo(1); }\n"
                "    @Test\n"
                "    public void mvc() { mockMvc.perform(get(1)).andExpect(status().isOk()); }\n"
                "}\n",
                encoding="utf-8",
            )
            self.assertEqual(test_gate.check_path_report(java_ok, lang="en").status, "PASS")

            cy_bad = base / "login.cy.ts"
            cy_bad.write_text("it('waits', () => { cy.wait(500); expect(res).toBe(2); });\n")
            rep_cy = test_gate.check_path_report(cy_bad, lang="en")
            self.assertEqual([f.rule_id for f in rep_cy.findings], ["TEST_SLEEP_WAIT"])

            overmock = base / "mock.spec.mts"
            overmock.write_text(
                "it('m', () => {\n"
                "  vi.mock('a'); vi.mock('b'); vi.mock('c'); expect(res).toBe(2);\n"
                "});\n"
            )
            rep_mock = test_gate.check_path_report(overmock, lang="en")
            self.assertEqual(rep_mock.status, "PASS")
            self.assertEqual([w.rule_id for w in rep_mock.warnings], ["TEST_OVERMOCKED_CORE"])

            passthrough_spy = base / "spy.spec.ts"
            passthrough_spy.write_text(
                "it('observes real objects', () => {\n"
                "  vi.spyOn(qc, 'invalidateQueries');\n"
                "  vi.spyOn(notify, 'success');\n"
                "  vi.spyOn(audit, 'record');\n"
                "  expect(res).toBe(2);\n"
                "});\n"
            )
            rep_spy = test_gate.check_path_report(passthrough_spy, lang="en")
            self.assertEqual(rep_spy.warnings, [])

            stubbed_spy = base / "stub_spy.spec.ts"
            stubbed_spy.write_text(
                "it('stubs', () => {\n"
                "  vi.spyOn(a, 'f').mockReturnValue(1);\n"
                "  vi.spyOn(b, 'g').mockResolvedValue(2);\n"
                "  vi.spyOn(c, 'h').mockImplementation(() => 3);\n"
                "  expect(res).toBe(2);\n"
                "});\n"
            )
            rep_stub = test_gate.check_path_report(stubbed_spy, lang="en")
            self.assertEqual([w.rule_id for w in rep_stub.warnings], ["TEST_OVERMOCKED_CORE"])


if __name__ == "__main__":
    unittest.main()
