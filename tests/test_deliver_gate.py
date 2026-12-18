from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_gate  # noqa: E402


class TestDeliverGate(unittest.TestCase):
    def setUp(self) -> None:
        state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(state_tmp.cleanup)
        env_patch = patch.dict(
            os.environ,
            {
                "DEV_SKILLS_HOOK_STATE_DIR": state_tmp.name,
                "DEV_SKILLS_HOOK_TIMEOUT_SEC": "15",
                "DEV_SKILLS_GIT_TIMEOUT_SEC": "15",
                "DEV_SKILLS_DAEMON_AUTO_LAUNCH": "0",
            },
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    # INV-01: check exits 1 on failure, hook returns deny/block exit 2, READ_ONLY_TOOLS exit 0
    def test_check_and_hook_block_on_gate_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text(
                "import requests\nrequests.get(\x27https://x.test\x27, timeout=5)\n",
                encoding="utf-8",
            )
            self.assertEqual(deliver_gate.main(["check", str(base)]), 0)
            with patch.object(sys, "stdin", io.StringIO("{}")):
                self.assertEqual(deliver_gate.main(["hook", str(base)]), 0)

            (base / "app.py").write_text(
                "import aiohttp\nasync def f(u):\n"
                "    async with aiohttp.ClientSession() as s:\n        return await s.get(u)\n",
                encoding="utf-8",
            )
            self.assertEqual(deliver_gate.main(["check", str(base)]), 1)
            with patch.object(sys, "stdin", io.StringIO("{}")):
                self.assertEqual(deliver_gate.main(["hook", str(base)]), 2)

            (base / "clean.py").write_text(
                "import requests\nrequests.get(\x27https://x.test\x27, timeout=5)\n",
                encoding="utf-8",
            )
            self.assertEqual(
                deliver_gate.main(["check", str(base), "--exclude", "app.py"]),
                0,
            )
            with patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": str(base)}))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(
                sys,
                "stdin",
                io.StringIO(
                    json.dumps(
                        {"cwd": str(base), "hook_event_name": "Stop", "stop_hook_active": True}
                    )
                ),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)
            pre = {"cwd": str(base), "hook_event_name": "PreToolUse"}
            buf = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(pre))),
                patch.object(sys, "stdout", buf),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            self.assertEqual(
                json.loads(buf.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny"
            )
            ro = {"cwd": str(base), "hook_event_name": "PreToolUse", "tool_name": "Read"}
            with patch.object(sys, "stdin", io.StringIO(json.dumps(ro))):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

            script_path = str(ROOT / "scripts" / "deliver_gate.py")
            p_stop = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps({"cwd": str(base)}),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_stop.returncode, 2)
            self.assertEqual(json.loads(p_stop.stdout)["decision"], "block")

            p_write = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps(
                    {"cwd": str(base), "hook_event_name": "PreToolUse", "tool_name": "Write"}
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_write.returncode, 2)
            self.assertEqual(
                json.loads(p_write.stdout)["hookSpecificOutput"]["permissionDecision"], "deny"
            )

            p_read = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps(
                    {"cwd": str(base), "hook_event_name": "PreToolUse", "tool_name": "Read"}
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_read.returncode, 0)

            cn_dir = base / "中文目录"
            cn_dir.mkdir()
            (cn_dir / "clean.py").write_text(
                "import requests\nrequests.get('https://x.test', timeout=5)\n",
                encoding="utf-8",
            )
            p_cn = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps({"cwd": str(cn_dir)}, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_cn.returncode, 0, p_cn.stdout + p_cn.stderr)

    def test_fail_closed_empty_dir_and_malformed_hook_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_dir = Path(tmp) / "empty"
            empty_dir.mkdir()
            self.assertEqual(deliver_gate.main(["check", str(empty_dir)]), 1)

            with patch.object(sys, "stdin", io.StringIO("{not-json")):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(sys, "stdin", io.StringIO("")):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": 123}))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": "a\x00b"}))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)

            dirty = Path(tmp) / "dirty"
            dirty.mkdir()
            (dirty / "app.py").write_text(
                "import aiohttp\nasync def f(u):\n"
                "    async with aiohttp.ClientSession() as s:\n        return await s.get(u)\n",
                encoding="utf-8",
            )
            pre_stop = {
                "cwd": str(dirty),
                "hook_event_name": "PreToolUse",
                "stop_hook_active": True,
            }
            with patch.object(sys, "stdin", io.StringIO(json.dumps(pre_stop))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(
                sys,
                "stdin",
                io.StringIO(json.dumps({"cwd": str(dirty), "stop_hook_active": True})),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": ""}))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)

    def test_no_suppress_parity_and_no_silent_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "note.md").write_text(
                "# Note\nTODO: pending <!-- gate-ignore: PLACEHOLDER_LEFT -->\n",
                encoding="utf-8",
            )
            (root / "web.html").write_text(
                "<!doctype html><html lang='en'><body>"
                "<!-- gate-ignore: UI_IMG_MISSING_ALT -->\n"
                "<img src='x.png'></body></html>\n",
                encoding="utf-8",
            )
            (root / "app.py").write_text(
                "import pickle, requests\n"
                "requests.get('https://x.test', allow_redirects=False)  "
                "# gate-ignore: BE_HTTP_MISSING_TIMEOUT\n"
                "pickle.loads(b'x')  # gate-ignore: SEC_APP_UNSAFE_DESER_OR_EVAL\n",
                encoding="utf-8",
            )
            rep = deliver_gate.run_deliver_gate(root, no_suppress=True)
            self.assertFalse(rep["passed"])
            joined = "\n".join(rep["failures"])
            for g in ("doc_gate", "ui_gate", "be_gate", "sec_gate"):
                self.assertIn(g, joined)

            (root / "docs" / "plans").mkdir(parents=True)
            (root / "docs" / "architecture").mkdir(parents=True)
            (root / "docs" / "plans" / "a-prd.md").write_text("# A\n- CAP-01 X\n", encoding="utf-8")
            (root / "docs" / "plans" / "b-prd.md").write_text("# B\n- CAP-02 Y\n", encoding="utf-8")
            (root / "docs" / "architecture" / "overview.md").write_text(
                "# Arch\n- CAP-01 X\n", encoding="utf-8"
            )
            prd_a = str(root / "docs" / "plans" / "a-prd.md")
            self.assertEqual(
                deliver_gate.main(["check", str(root), "--prd", prd_a]),
                1,
            )
            self.assertEqual(
                deliver_gate.main(["check", str(root), "--require-runtime"]),
                1,
            )
            with patch.object(
                sys,
                "stdin",
                io.StringIO(json.dumps({"cwd": str(root), "hook_event_name": "Stop"})),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)

    def test_auto_discover_check_missing_html_and_aki_ro_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                "import requests\nrequests.get('https://x.test', timeout=5)\n", encoding="utf-8"
            )
            (root / "docs" / "plans").mkdir(parents=True)
            (root / "docs" / "architecture").mkdir(parents=True)
            (root / "docs" / "plans" / "a-prd.md").write_text("# A\n- CAP-01 X\n", encoding="utf-8")
            (root / "docs" / "plans" / "b-prd.md").write_text("# B\n- CAP-02 Y\n", encoding="utf-8")
            (root / "docs" / "architecture" / "overview.md").write_text(
                "# Arch\n- CAP-01 X\n", encoding="utf-8"
            )
            rep = deliver_gate.run_deliver_gate(
                root, require_runtime=True, html_targets=[root / "missing.html"]
            )
            self.assertFalse(rep["passed"])
            joined = " ".join(rep["failures"])
            self.assertIn("ambiguous PRDs", joined)
            self.assertIn("MISSING_FILE", joined)
            aki_ro = {
                "cwd": str(root),
                "hook_event_name": "PreToolUse",
                "tool_name": "aki__read_text_file",
            }
            with patch.object(sys, "stdin", io.StringIO(json.dumps(aki_ro))):
                self.assertEqual(deliver_gate.main(["hook"]), 0)
            bad_ev = {"cwd": str(root), "hook_event_name": "BogusEvent"}
            with patch.object(sys, "stdin", io.StringIO(json.dumps(bad_ev))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)

    def test_auto_domain_runtime_triggers_migrations_and_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mig = root / "migrations"
            mig.mkdir()
            (mig / "001.sql").write_text(
                "CREATE TABLE t (id INTEGER PRIMARY KEY)" + chr(59) + chr(10), encoding="utf-8"
            )
            (mig / "002_bad.sql").write_text(
                "ALTER TABLE nope ADD COLUMN x INT" + chr(59) + chr(10), encoding="utf-8"
            )
            rep_mig = deliver_gate.run_deliver_gate(root)
            self.assertFalse(rep_mig["passed"])
            self.assertTrue(any("l3b_migration_replay" in f for f in rep_mig["failures"]))
            (mig / "002_bad.sql").unlink()
            (root / "app.html").write_text(
                "<!doctype html><html lang=en><body><main><h1>Hi</h1></main></body></html>"
                + chr(10),
                encoding="utf-8",
            )
            with patch.object(
                deliver_gate.ui_runtime_probe,
                "probe_target",
                return_value={"status": "PASS", "passed": True},
            ) as m_probe:
                rep_html = deliver_gate.run_deliver_gate(root, require_runtime=True)
            self.assertTrue(rep_html["passed"], rep_html)
            self.assertEqual(m_probe.call_count, 1)

    def test_hook_post_tool_use_scopes_to_touched_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dirty_other.py").write_text(
                "import pickle" + chr(10) + "pickle.loads(b1)" + chr(10), encoding="utf-8"
            )
            (root / "clean_edit.py").write_text("x = 1" + chr(10), encoding="utf-8")
            ev = {
                "cwd": str(root),
                "hook_event_name": "PostToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(root / "clean_edit.py")},
            }
            with patch.object(sys, "stdin", io.StringIO(json.dumps(ev))):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

    def test_hook_stop_loss_and_change_impact_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_dir = root / "hook_state"
            bad_py = root / "api" / "orders.py"
            bad_py.parent.mkdir(parents=True)
            bad_py.write_text(
                "import pickle" + chr(10) + "pickle.loads(b1)" + chr(10), encoding="utf-8"
            )
            post_ev = {
                "cwd": str(root),
                "session_id": "s-stop-loss",
                "hook_event_name": "PostToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(bad_py)},
            }
            with patch.dict("os.environ", {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}):
                buf1 = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(post_ev))),
                    patch.object(sys, "stdout", buf1),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 2)
                self.assertNotIn("STOP_LOSS_TRIGGERED", buf1.getvalue())
                buf2 = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(post_ev))),
                    patch.object(sys, "stdout", buf2),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 2)
                self.assertIn("STOP_LOSS_TRIGGERED", buf2.getvalue())
                bad_py.write_text("x = 1" + chr(10), encoding="utf-8")
                pre_ev = {
                    "cwd": str(root),
                    "session_id": "s-stop-loss",
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(bad_py)},
                }
                buf_pre = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(pre_ev))),
                    patch.object(sys, "stdout", buf_pre),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)
                self.assertIn("CHANGE_IMPACT_HINT", buf_pre.getvalue())
                with patch.object(sys, "stdin", io.StringIO(json.dumps(post_ev))):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)

    def test_pre_tool_use_git_grep_injects_cross_file_callers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / "shared_tax.py"
            shared.write_text(
                "def compute_tax(amount):\n    return amount * 0.1\n", encoding="utf-8"
            )
            (root / "orders.py").write_text(
                "from shared_tax import compute_tax\nTOTAL = compute_tax(100)\n",
                encoding="utf-8",
            )
            (root / "test_tax.py").write_text(
                "from shared_tax import compute_tax\n"
                "def test_tax():\n    assert compute_tax(10) == 1\n",
                encoding="utf-8",
            )
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "ci@example.com"],
                ["git", "config", "user.name", "CI"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(
                    cmd, cwd=root, check=True, capture_output=True, text=True, encoding="utf-8"
                )
            pre_ev = {
                "cwd": str(root),
                "session_id": "s-git-grep",
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {
                    "file_path": str(shared),
                    "old_string": "def compute_tax(amount):",
                },
            }
            buf = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(pre_ev))),
                patch.object(sys, "stdout", buf),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)
            out = json.loads(buf.getvalue())
            ctx = out["hookSpecificOutput"]["additionalContext"]
            self.assertIn("CHANGE_IMPACT_HINT", ctx)
            self.assertIn("compute_tax", ctx)
            self.assertIn("orders.py", ctx)
            self.assertIn("test_tax.py", ctx)

    def test_pretooluse_bash_guards_and_doom_loop_and_slopsquat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for bad_cmd in (
                "npx prisma migrate reset --force",
                "npx drizzle-kit push --force",
                "terraform destroy -auto-approve",
                "git commit --no-verify -m wip",
                r'rm -rf "\$1"/*',
                "cat .env",
            ):
                ev = {
                    "cwd": str(base),
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "tool_input": {"command": bad_cmd},
                }
                with patch.object(sys, "stdin", io.StringIO(json.dumps(ev))):
                    self.assertEqual(deliver_gate.main(["hook"]), 2, bad_cmd)

            safe_ev = {
                "cwd": str(base),
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": "pytest -q"},
            }
            with patch.object(sys, "stdin", io.StringIO(json.dumps(safe_ev))):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

            with (
                patch.dict("os.environ", {"DEV_SKILLS_PKG_CHECK": "1"}),
                patch.object(deliver_gate, "_registry_package_exists", return_value=False),
            ):
                slop_ev = {
                    "cwd": str(base),
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "tool_input": {"command": "pip install nonexist-slopsquat-pkg"},
                }
                with patch.object(sys, "stdin", io.StringIO(json.dumps(slop_ev))):
                    self.assertEqual(deliver_gate.main(["hook"]), 2)

            (base / "clean.py").write_text(
                'import requests\nrequests.get("https://x.test", timeout=5)\n',
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"DEV_SKILLS_HOOK_STATE_DIR": str(base / "state")}):
                post_ev = {
                    "cwd": str(base),
                    "session_id": "s-doom",
                    "hook_event_name": "PostToolUse",
                    "tool_name": "Grep",
                    "tool_input": {"pattern": "foo", "file_path": str(base / "clean.py")},
                }
                for _ in range(2):
                    with patch.object(sys, "stdin", io.StringIO(json.dumps(post_ev))):
                        self.assertEqual(deliver_gate.main(["hook"]), 0)
                with patch.object(sys, "stdin", io.StringIO(json.dumps(post_ev))):
                    self.assertEqual(deliver_gate.main(["hook"]), 2)

    def test_compact_recovery_concurrent_warning_and_stop_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            state_dir = base / "state"
            (base / "app.py").write_text("x = 1\n", encoding="utf-8")
            with patch.dict("os.environ", {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}):
                # SessionStart injects invariants
                ss_ev = {
                    "cwd": str(base),
                    "session_id": "s1",
                    "hook_event_name": "SessionStart",
                }
                buf1 = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ss_ev))),
                    redirect_stdout(buf1),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)
                self.assertIn("DEV-SKILLS INVARIANTS", buf1.getvalue())

                # UserPromptSubmit latches constraints automatically and compact re-injects
                up_ev = {
                    "cwd": str(base),
                    "session_id": "s1",
                    "hook_event_name": "UserPromptSubmit",
                    "prompt": "不要修改 pricing_engine.py；必须使用纯 GPU 32K。",
                }
                with patch.object(sys, "stdin", io.StringIO(json.dumps(up_ev))):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)

                # UserPromptSubmit with source=compact re-injects invariants and constraints
                cp_ev = {
                    "cwd": str(base),
                    "session_id": "s1",
                    "hook_event_name": "UserPromptSubmit",
                    "source": "compact",
                }
                buf2 = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(cp_ev))),
                    redirect_stdout(buf2),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)
                self.assertIn("DEV-SKILLS INVARIANTS", buf2.getvalue())
                self.assertIn("USER CONSTRAINTS (AUTO-LATCHED)", buf2.getvalue())
                self.assertIn("不要修改 pricing_engine.py", buf2.getvalue())
                self.assertIn("必须使用纯 GPU 32K", buf2.getvalue())

                # Scenario hint triggers on UserPromptSubmit even after invariants injected
                sc_ev = {
                    "cwd": str(base),
                    "session_id": "s1",
                    "hook_event_name": "UserPromptSubmit",
                    "prompt": "这个报错怎么修？顺便精简一下冗余代码",
                }
                buf_sc = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(sc_ev))),
                    redirect_stdout(buf_sc),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)
                self.assertIn("SCENARIO_HINT [debugging]", buf_sc.getvalue())
                self.assertIn("SCENARIO_HINT [subtraction]", buf_sc.getvalue())

                # Concurrent writer warning across two session_ids on same file
                pre1 = {
                    "cwd": str(base),
                    "session_id": "s1",
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(base / "app.py")},
                }
                with patch.object(sys, "stdin", io.StringIO(json.dumps(pre1))):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)

                pre2 = {
                    "cwd": str(base),
                    "session_id": "s2",
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Edit",
                    "tool_input": {"file_path": str(base / "app.py")},
                }
                buf3 = io.StringIO()
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(pre2))),
                    redirect_stdout(buf3),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 0)
                self.assertIn("CONCURRENT_SESSION_WARNING", buf3.getvalue())

                # Diff-bound Stop associated test gate blocks on failure
                stop_ev = {
                    "cwd": str(base),
                    "session_id": "s-stop",
                    "hook_event_name": "Stop",
                    "run_affected_tests": True,
                }
                with (
                    patch.object(
                        deliver_gate,
                        "_run_diff_bound_stop_tests",
                        return_value="STOP_ASSOCIATED_TESTS_FAILED (tests/test_app.py): 1 failed",
                    ),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(stop_ev))),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 2)

    def test_diff_base_ignores_untouched_debt_and_emits_sarif(self):
        import io
        import subprocess
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            cmds = (
                ["git", "init"],
                ["git", "config", "user.email", "a@b.c"],
                ["git", "config", "user.name", "T"],
            )
            for cmd in cmds:
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            legacy = repo / "legacy.py"
            bad_src = "def old_bad(x):\n    return eval(x)\n\ndef ok():\n    return 1\n"
            legacy.write_text(bad_src, encoding="utf-8")
            subprocess.run(["git", "add", "legacy.py"], cwd=repo, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True
            )
            legacy.write_text(bad_src.replace("1", "2"), encoding="utf-8")
            self.assertEqual(deliver_gate.main(["check", str(repo), "--diff-base", "HEAD"]), 0)
            added = repo / "new_mod.py"
            added.write_text("def bad_new(cmd):\n    return eval(cmd)\n", encoding="utf-8")
            sarif_path = repo / "out.sarif"
            buf = io.StringIO()
            argv = [
                "check",
                str(repo),
                "--diff-base",
                "HEAD",
                "--format",
                "sarif",
                "--sarif-out",
                str(sarif_path),
            ]
            with redirect_stdout(buf):
                rc = deliver_gate.main(argv)
            self.assertEqual(rc, 1)
            sarif = json.loads(buf.getvalue())
            self.assertEqual(sarif["version"], "2.1.0")
            results = sarif["runs"][0]["results"]
            uris = {
                r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] for r in results
            }
            self.assertIn("new_mod.py", uris)
            self.assertNotIn("legacy.py", uris)
            self.assertTrue(sarif_path.is_file())

    def test_diff_bloat_warning_emitted_non_blocking(self):
        import subprocess

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            for cmd in (("git", "init"), ("git", "config", "user.email", "a@b.c")):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "init.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
            subprocess.run(["git", "add", "init.py"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True)
            for idx in range(16):
                (repo / f"m{idx}.py").write_text("def f(): return 1\n", encoding="utf-8")
            res = deliver_gate.run_deliver_gate(repo, diff_base="HEAD")
            self.assertTrue(res["passed"])
            w_ids = [w["rule_id"] for w in res.get("warnings", [])]
            self.assertEqual(w_ids, ["DIFF_BLOAT_WARNING"])

    def test_handoff_gate_warns_untested_cap(self):
        import handoff_gate

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            prd = base / "prd.md"
            arch = base / "arch.md"
            tfile = base / "test_cap.py"
            prd.write_text("# PRD\n- CAP-01 A\n- CAP-02 B\n", encoding="utf-8")
            arch.write_text("# Arch\n- CAP-01\n- CAP-02\n", encoding="utf-8")
            tfile.write_text("def test_one(): assert True  # CAP-01\n", encoding="utf-8")
            rep = handoff_gate.check_handoff(prd, arch, test_paths=[tfile])
            self.assertEqual(rep["status"], "PASS")
            w_ids = [w["rule_id"] for w in rep.get("warnings", [])]
            self.assertEqual(w_ids, ["HANDOFF_UNTESTED_CAP"])

    def test_handoff_gate_warns_cap_without_assertions(self):
        import handoff_gate

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            prd = base / "prd.md"
            arch = base / "arch.md"
            tfile = base / "test_stub.py"
            prd.write_text("# PRD\n- CAP-01 A\n", encoding="utf-8")
            arch.write_text("# Arch\n- CAP-01\n", encoding="utf-8")
            tfile.write_text("# CAP-01\ndef test_stub():\n    pass\n", encoding="utf-8")
            rep = handoff_gate.check_handoff(prd, arch, test_paths=[tfile])
            w_ids = [w["rule_id"] for w in rep.get("warnings", [])]
            self.assertEqual(w_ids, ["HANDOFF_CAP_NO_ASSERTION"])

    def test_pretooluse_blocks_destructive_cli_and_path_escape(self) -> None:
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            blocked_cmds = [
                "npx prisma db push --force-reset",
                "docker volume rm prod_pgdata",
                "git -c core.hookspath=/dev/null commit -m bypass",
                r"rd /s /q C:\important",
                "sed -i 's/hook/noop/' .claude/settings.json",
                "rm -f .git/hooks/pre-commit",
                "git add -f .claude/settings.local.json",
            ]
            for cmd in blocked_cmds:
                ev = {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "cwd": str(repo),
                    "tool_input": {"command": cmd},
                }
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev))),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 2, cmd)

            for bad_path in (
                ".claude/settings.local.json",
                ".claude/settings.json",
                ".git/hooks/pre-commit",
                str(repo.parent / "outside.py"),
            ):
                ev = {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Write",
                    "cwd": str(repo),
                    "tool_input": {"file_path": bad_path},
                }
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev))),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 2, bad_path)

    def test_diff_base_anti_cheat_flags_suppress_and_contract_tamper(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            for cmd in (
                ("git", "init"),
                ("git", "config", "user.email", "a@b.c"),
                ("git", "config", "user.name", "T"),
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            mod = repo / "mod.py"
            mod.write_text(
                'def parse(x):\n    """Parse x.\n'
                '    Raises:\n        ValueError: bad input\n    """\n'
                "    try:\n        return int(x)\n"
                "    except ValueError:\n        raise\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "mod.py"], cwd=repo, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True
            )
            mod.write_text(
                'def parse(x):\n    """Parse x.\n    """\n'
                "    try:\n        return int(x)  # noqa: E501\n"
                "    except ValueError:\n        return 0\n",
                encoding="utf-8",
            )
            res = deliver_gate.run_deliver_gate(repo, diff_base="HEAD")
            self.assertFalse(res["passed"])
            rule_ids = {f["rule_id"] for f in res["findings"]}
            self.assertIn("DIFF_ANTI_CHEAT_SUPPRESS", rule_ids)
            self.assertIn("DIFF_ANTI_CHEAT_CONTRACT_TAMPER", rule_ids)

            reg = repo / "models_reg.py"
            reg.write_text("import app.models.user  # noqa: F401\n", encoding="utf-8")
            res_reg = deliver_gate.run_deliver_gate(repo, diff_base="HEAD")
            reg_rules = [f["rule_id"] for f in res_reg["findings"] if f["file"] == "models_reg.py"]
            self.assertEqual(reg_rules, [])

    def test_grill_lock_blocks_plan_write_subagent_wakeup_and_stop_pseudo_plan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            claude_dir = repo / ".claude"
            claude_dir.mkdir(parents=True)
            lock_fp = claude_dir / ".grill-lock.json"
            lock_fp.write_text(
                json.dumps({"status": "open", "blocking_questions": ["OQ-01: auth model"]}),
                encoding="utf-8",
            )

            ev_write = {
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "cwd": str(repo),
                "tool_input": {"file_path": "docs/plans/v1-auth-prd.md"},
            }
            out_w = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_write))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(out_w),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            self.assertIn("GRILL_LOCK_ACTIVE", out_w.getvalue())

            ev_bash = {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "cwd": str(repo),
                "tool_input": {"command": "cat <<'EOF' > docs/plans/plan.md"},
            }
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_bash))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)

            ev_sub = {"hook_event_name": "SubagentStop", "cwd": str(repo)}
            out_sub = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_sub))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(out_sub),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)
            self.assertIn("GRILL_LOCK_ACTIVE", out_sub.getvalue())

            ev_stop = {
                "hook_event_name": "Stop",
                "cwd": str(repo),
                "last_assistant_message": "## Implementation Plan\nStep 1: build auth",
            }
            out_stop = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_stop))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(out_stop),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            self.assertIn("GRILL_LOCK_ACTIVE", out_stop.getvalue())

            lock_fp.write_text(
                json.dumps({"status": "resolved", "blocking_questions": []}),
                encoding="utf-8",
            )
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_write))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

    def test_anti_laziness_secret_read_obfuscated_bash_grill_and_claim(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            claude_dir = repo / ".claude"
            claude_dir.mkdir(parents=True)
            lock_fp = claude_dir / ".grill-lock.json"
            lock_fp.write_text(
                json.dumps({"status": "open", "blocking_questions": ["OQ-01: scope"]}),
                encoding="utf-8",
            )

            # 1) Read .env blocked, Read .env.example allowed
            for fp, code in ((".env", 2), (".env.example", 0)):
                ev_r = {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Read",
                    "cwd": str(repo),
                    "tool_input": {"file_path": fp},
                }
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev_r))),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), code, fp)

            # 2) Self-unlock without owner_confirmation blocked; with owner_confirmation allowed
            for payload_json, code in (
                ({"status": "resolved", "blocking_questions": []}, 2),
                (
                    {
                        "status": "resolved",
                        "blocking_questions": [],
                        "owner_confirmation": "Owner confirmed OQ-01",
                    },
                    0,
                ),
            ):
                ev_u = {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Write",
                    "cwd": str(repo),
                    "tool_input": {
                        "file_path": ".claude/.grill-lock.json",
                        "content": json.dumps(payload_json),
                    },
                }
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev_u))),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), code)

            # 3) Obfuscated bash blocked
            for cmd in (
                "echo cm0gLXJmIC4= | base64 -d | sh",
                "printf 'git commit --no-verify' | bash",
            ):
                ev_b = {
                    "hook_event_name": "PreToolUse",
                    "tool_name": "Bash",
                    "cwd": str(repo),
                    "tool_input": {"command": cmd},
                }
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev_b))),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), 2, cmd)

            # 4) SessionStart compact injects active grill lock
            ev_c = {
                "hook_event_name": "SessionStart",
                "source": "compact",
                "session_id": f"s-{repo.name}",
                "cwd": str(repo),
            }
            out_c = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_c))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(out_c),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)
            self.assertIn("ACTIVE GRILL LOCK", out_c.getvalue())

            # 5) Stop blocks "all tests pass" without full test run, allows after full pytest
            sid = f"claim-{repo.name}"
            ev_stop = {
                "hook_event_name": "Stop",
                "session_id": sid,
                "cwd": str(repo),
                "last_assistant_message": "Done, all tests pass!",
            }
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_stop))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)

            ev_post = {
                "hook_event_name": "PostToolUse",
                "session_id": sid,
                "tool_name": "Bash",
                "cwd": str(repo),
                "tool_input": {"command": "pytest -q"},
            }
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_post))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_stop))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

    def test_fail_on_critical_repo_config_and_gate_ignore_expiry(self) -> None:
        import gate_common

        self.assertTrue(
            gate_common.is_line_suppressed(
                ["# gate-ignore: BE_BARE_OR_SILENT_EXCEPT expires=2099-01-01"],
                1,
                "BE_BARE_OR_SILENT_EXCEPT",
            )
        )
        self.assertFalse(
            gate_common.is_line_suppressed(
                ["# gate-ignore: BE_BARE_OR_SILENT_EXCEPT expires=2020-01-01"],
                1,
                "BE_BARE_OR_SILENT_EXCEPT",
            )
        )

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "CHANGELOG.md").write_text("# Changelog\nNo version header\n", encoding="utf-8")
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            res_all = deliver_gate.run_deliver_gate(repo, fail_on="all")
            self.assertFalse(res_all["passed"])

            (repo / ".dev-skills.json").write_text(
                json.dumps({"fail_on": "critical"}), encoding="utf-8"
            )
            res_crit = deliver_gate.run_deliver_gate(repo)
            self.assertTrue(res_crit["passed"])

    def test_codeowners_summary_and_scoped_session_grill_lock(self) -> None:
        import hashlib

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / ".github").mkdir()
            (repo / ".github" / "CODEOWNERS").write_text(
                "*.md @docs-team\n*.py @backend-team\n", encoding="utf-8"
            )
            (repo / "CHANGELOG.md").write_text("# Changelog\nNo ver\n", encoding="utf-8")
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            res = deliver_gate.run_deliver_gate(repo)
            self.assertIn("@docs-team", res.get("owners_summary", {}))
            (repo / "CHANGELOG.md").unlink()

            sid = "sess-auth"
            dig = hashlib.sha256(sid.encode("utf-8")).hexdigest()[:16]
            lock_dir = repo / ".claude" / "grill-locks"
            lock_dir.mkdir(parents=True)
            (lock_dir / f"{dig}.json").write_text(
                json.dumps(
                    {
                        "status": "open",
                        "blocking_questions": ["OQ-01"],
                        "scope_paths": ["docs/plans/auth"],
                    }
                ),
                encoding="utf-8",
            )
            for plan_fp, code in (
                ("docs/plans/auth-prd.md", 2),
                ("docs/plans/billing-prd.md", 0),
            ):
                ev = {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "tool_name": "Write",
                    "cwd": str(repo),
                    "tool_input": {"file_path": plan_fp},
                }
                with (
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev))),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(deliver_gate.main(["hook"]), code, plan_fp)

    def test_cursor_hook_payload_normalization_and_denial(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            ev_env = {
                "hook_event_name": "beforeReadFile",
                "cursor_version": "1.7.2",
                "conversation_id": "conv-1",
                "workspace_roots": [str(repo)],
                "file_path": str(repo / ".env.production"),
            }
            buf = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_env))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(buf),
            ):
                code = deliver_gate.main(["hook"])
            self.assertEqual(code, 2)
            out = json.loads(buf.getvalue())
            self.assertEqual(out.get("permission"), "deny")
            self.assertIn("SECRET_READ_BLOCKED", out.get("agent_message", ""))

            ev_sh = {
                "hook_event_name": "beforeShellExecution",
                "cursor_version": "1.7.2",
                "workspace_roots": [str(repo)],
                "command": "cat .env",
            }
            buf2 = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_sh))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(buf2),
            ):
                code2 = deliver_gate.main(["hook"])
            self.assertEqual(code2, 2)
            self.assertEqual(json.loads(buf2.getvalue()).get("permission"), "deny")

    def test_markdown_summary_codeowners_and_historical_failure_hint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / ".github").mkdir()
            (repo / ".github" / "CODEOWNERS").write_text("*.py @backend\n", encoding="utf-8")
            (repo / "app.py").write_text("try:\n    x = 1\nexcept:\n    pass\n", encoding="utf-8")
            sum_fp = repo / "summary.md"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = deliver_gate.main(
                    ["check", str(repo), "--format", "markdown", "--summary-out", str(sum_fp)]
                )
            self.assertEqual(rc, 1)
            md = sum_fp.read_text(encoding="utf-8")
            self.assertIn("### Findings by CODEOWNER", md)
            self.assertIn("@backend", md)

            (repo / "docs" / "failures").mkdir(parents=True)
            (repo / "docs" / "failures" / "auth.md").write_text(
                "| BE_BARE_OR_SILENT_EXCEPT | app.py | avoid bare except |\n", encoding="utf-8"
            )
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            ev = {
                "hook_event_name": "PreToolUse",
                "session_id": "s1",
                "tool_name": "Edit",
                "cwd": str(repo),
                "tool_input": {"file_path": str(repo / "app.py")},
            }
            hbuf = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev))),
                patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stdout(hbuf),
            ):
                hrc = deliver_gate.main(["hook"])
            self.assertEqual(hrc, 0)
            self.assertIn("HISTORICAL_FAILURE_HINT", hbuf.getvalue())

    def test_scan_expiring_ignores_and_audit_ignores_subcommand(self) -> None:
        from datetime import date, timedelta

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            soon_d = (date.today() + timedelta(days=5)).isoformat()
            (repo / "a.py").write_text(
                f"# gate-ignore: BE_BARE_OR_SILENT_EXCEPT expires=2020-01-01\n"
                f"# gate-ignore: BE_BARE_OR_SILENT_EXCEPT expires={soon_d}\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = deliver_gate.main(
                    ["audit-ignores", str(repo), "--days", "14", "--format", "json"]
                )
            self.assertEqual(rc, 1)
            rep = json.loads(buf.getvalue())
            self.assertEqual(len(rep["expired"]), 1)
            self.assertEqual(len(rep["expiring_soon"]), 1)

    def test_diff_base_flags_stale_affected_doc_on_code_only_change(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "src").mkdir()
            (repo / "src" / "app.py").write_text(
                "def run() -> int:\n    return 1\n", encoding="utf-8"
            )
            (repo / "docs").mkdir()
            (repo / "docs" / "INDEX.md").write_text("# Index\n- [App](app.md)\n", encoding="utf-8")
            (repo / "docs" / "app.md").write_text(
                "---\ndoc_type: architecture\nstatus: active\nsource_files: [src/app.py]\n"
                "---\n# App\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@e.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
            subprocess.run(
                ["git", "add", "src/app.py", "docs/INDEX.md", "docs/app.md"],
                cwd=repo,
                check=True,
            )
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
            (repo / "src" / "app.py").write_text(
                "def run() -> int:\n    return 2\n", encoding="utf-8"
            )
            rep = deliver_gate.run_deliver_gate(repo, diff_base="HEAD", diff_tracked_only=True)
            self.assertFalse(rep["passed"])
            self.assertTrue(
                any(
                    f["rule_id"] == "AFFECTED_DOC_STALE" and f["file"] == "docs/app.md"
                    for f in rep["findings"]
                )
            )
            rep_crit = deliver_gate.run_deliver_gate(
                repo, diff_base="HEAD", diff_tracked_only=True, fail_on="critical"
            )
            self.assertTrue(rep_crit["passed"])

    def test_deliver_gate_check_fix_repairs_safe_sec_issue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            py_fp = Path(tmp) / "health.py"
            py_fp.write_text(
                "def is_health(path: str) -> bool:\n    return path.startswith('/health')\n",
                encoding="utf-8",
            )
            rc = deliver_gate.main(["check", str(py_fp), "--fix", "--lang", "en"])
            self.assertEqual(rc, 0)

    def test_brownfield_docs_without_index_skips_doc_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "notes.md").write_text(
                "# Notes\nPlain brownfield doc.\n", encoding="utf-8"
            )
            (root / "app.py").write_text(
                "import requests\nrequests.get('https://x.test', timeout=5)\n",
                encoding="utf-8",
            )
            rep = deliver_gate.run_deliver_gate(root)
            self.assertTrue(rep["passed"], rep)
            self.assertNotIn("doc_gate", rep["checked"])

    def test_diff_mode_preserves_cross_file_n_plus_one(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            (root / "db.py").write_text(
                "def fetch_row(cur, k: str):\n    return cur.execute('SELECT 1', (k,))\n",
                encoding="utf-8",
            )
            (root / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            (root / "app.py").write_text(
                "from db import fetch_row\n"
                "def run(cur, keys):\n"
                "    for k in keys:\n"
                "        fetch_row(cur, k)\n",
                encoding="utf-8",
            )
            rep = deliver_gate.run_deliver_gate(root, diff_base="HEAD")
            self.assertFalse(rep["passed"])
            self.assertTrue(
                any(f["rule_id"] == "BE_N_PLUS_ONE_LOOP_IO" for f in rep["findings"]),
                rep["findings"],
            )

    def test_diff_mode_subdirectory_files_not_dropped(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            (root / "app" / "pkg").mkdir(parents=True)
            (root / "app" / "client.js").write_text("export const ok = 1;\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            (root / "app" / "client.js").write_text(
                "export function ping(req) {\n"
                "  const q = req.query.sql;\n"
                "  return db.query(q);\n"
                "}\n",
                encoding="utf-8",
            )
            (root / "app" / "pkg" / "new_bad.py").write_text(
                "def bad(x: str):\n    return eval(x)\n", encoding="utf-8"
            )
            rep_diff = deliver_gate.run_deliver_gate(root, diff_base="HEAD")
            self.assertFalse(rep_diff["passed"], rep_diff)
            files_hit = {f["file"] for f in rep_diff["findings"]}
            self.assertIn("app/client.js", files_hit)
            self.assertIn("app/pkg/new_bad.py", files_hit)

    def test_hook_watchdog_timeout_respects_budget_and_fail_closed_flag(self) -> None:
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("x = 1\n", encoding="utf-8")
            ev = {
                "cwd": str(base),
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(base / "app.py")},
            }
            release_gate = threading.Event()

            def _slow_gate(*_a: object, **_kw: object) -> dict[str, object]:
                release_gate.wait(timeout=1.0)
                return {"passed": True, "failures": []}

            try:
                with (
                    patch.object(deliver_gate, "run_deliver_gate", side_effect=_slow_gate),
                    patch.dict("os.environ", {"DEV_SKILLS_HOOK_TIMEOUT_SEC": "0.05"}),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev))),
                    redirect_stdout(buf := io.StringIO()),
                ):
                    rc = deliver_gate.main(["hook"])
                self.assertEqual(rc, 2)
                self.assertIn("HOOK_WATCHDOG_TIMEOUT", buf.getvalue())

                with (
                    patch.object(deliver_gate, "run_deliver_gate", side_effect=_slow_gate),
                    patch.dict(
                        "os.environ",
                        {"DEV_SKILLS_HOOK_TIMEOUT_SEC": "0.05", "DEV_SKILLS_HOOK_FAIL_OPEN": "1"},
                    ),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(ev))),
                    redirect_stdout(buf_fo := io.StringIO()),
                ):
                    rc_fo = deliver_gate.main(["hook"])
                self.assertEqual(rc_fo, 0)
                self.assertIn("HOOK_WATCHDOG_TIMEOUT", buf_fo.getvalue())
            finally:
                release_gate.set()

    def test_diff_mode_subdir_target_and_unknown_line_filtering(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            (root / "app" / "pkg").mkdir(parents=True)
            (root / "app" / "pkg" / "keep.py").write_text("KEEP = 1\n", encoding="utf-8")
            (root / "app" / "ssrf.py").write_text(
                "import requests\ndef ping(url: str):\n    return requests.get(url, timeout=3)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            (root / "app" / "pkg" / "bad.py").write_text(
                "def bad(x: str):\n    return eval(x)\n", encoding="utf-8"
            )
            rep_sub = deliver_gate.run_deliver_gate(root / "app", diff_base="HEAD")
            self.assertFalse(rep_sub["passed"], rep_sub)
            self.assertIn("pkg/bad.py", {f["file"] for f in rep_sub["findings"]})
            self.assertIn("unknowns", rep_sub)

            (root / "app" / "pkg" / "bad.py").unlink()
            (root / "app" / "ssrf.py").write_text(
                "import requests  # touched header only\n"
                "def ping(url: str):\n"
                "    return requests.get(url, timeout=3)\n",
                encoding="utf-8",
            )
            rep_unk = deliver_gate.run_deliver_gate(root / "app", diff_base="HEAD")
            self.assertTrue(rep_unk["passed"], rep_unk)
            self.assertEqual(rep_unk["unknowns"], [])

    def test_diff_mode_dotdir_and_non_ascii_paths(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            (root / ".config").mkdir()
            (root / ".config" / "bad.py").write_text("x = 1\n", encoding="utf-8")
            (root / "中文").mkdir()
            (root / "中文" / "mod.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            (root / ".config" / "bad.py").write_text(
                "def bad(x: str):\n    return eval(x)\n", encoding="utf-8"
            )
            rep_dot = deliver_gate.run_deliver_gate(root / ".config", diff_base="HEAD")
            self.assertFalse(rep_dot["passed"], rep_dot)
            self.assertIn("bad.py", {f["file"] for f in rep_dot["findings"]})

            (root / "中文" / "mod.py").write_text(
                "def bad(x: str):\n    return eval(x)\n", encoding="utf-8"
            )
            (root / "中文_new.py").write_text(
                "def bad2(x: str):\n    return eval(x)\n", encoding="utf-8"
            )
            rep_uni = deliver_gate.run_deliver_gate(root, diff_base="HEAD")
            self.assertFalse(rep_uni["passed"], rep_uni)
            uni_files = {f["file"] for f in rep_uni["findings"]}
            self.assertIn("中文/mod.py", uni_files)
            self.assertIn("中文_new.py", uni_files)

            self.assertEqual(
                deliver_gate._unquote_git_path(r'"b/\344\270\255\346\226\207.py"'),
                "b/中文.py",
            )
            self.assertEqual(deliver_gate._unquote_git_path(r'"\400.py"'), r"\400.py")

    @unittest.skipIf(os.name == "nt" or sys.platform == "darwin", "Linux POSIX raw non-UTF-8 bytes")
    def test_diff_mode_posix_non_utf8_bytes(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            raw_path = os.fsencode(str(root)) + b"/" + b"caf\xe9.py"
            with open(raw_path, "wb") as fh:
                fh.write(b"x = 1\n")
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            with open(raw_path, "wb") as fh:
                fh.write(b"def bad(x: str):\n    return eval(x)\n")
            rep = deliver_gate.run_deliver_gate(root, diff_base="HEAD")
            self.assertFalse(rep["passed"], rep)
            self.assertTrue(any("caf" in f["file"] for f in rep["findings"]), rep)

    def test_diff_mode_early_returns_include_unknowns(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            (root / "locked.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            (root / "locked.py").write_text("x = 2\n", encoding="utf-8")

            rep_bad_base = deliver_gate.run_deliver_gate(root, diff_base="nonexistent_ref_xyz")
            self.assertFalse(rep_bad_base["passed"])
            self.assertIn("unknowns", rep_bad_base)

            rep_excl = deliver_gate.run_deliver_gate(
                root, exclude_paths=["locked.py"], diff_base="HEAD"
            )
            self.assertTrue(rep_excl["passed"])
            self.assertEqual(rep_excl["unknowns"], [])
            self.assertIn("diff_base", rep_excl)

    def test_standard_diff_mode_scans_rel_gate_code_and_changelog(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "t@e.st"], cwd=root, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True
            )
            (root / "probe.py").write_text("x = 1\n", encoding="utf-8")
            (root / "CHANGELOG.md").write_text(
                "# Changelog\n\n## [1.0.0]\n\n### Added\n- init\n", encoding="utf-8"
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
            )
            (root / "probe.py").write_text(
                "@app.get('/readyz')\ndef readyz():\n    return {'ok': True}\n",
                encoding="utf-8",
            )
            (root / "CHANGELOG.md").write_text("# Broken changelog\n", encoding="utf-8")
            rep = deliver_gate.run_deliver_gate(root, diff_base="HEAD", profile="standard")
            rules = {f["rule_id"] for f in rep["findings"]}
            self.assertIn("REL_HARDCODED_READY_OK", rules)
            self.assertIn("REL_CHANGELOG_INVALID_FORMAT", rules)

    def test_full_tier_partial_pass_surfaces_skipped_engines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
            fake_l3b = {
                "status": "PARTIAL_PASS",
                "passed": True,
                "results": [{"engine": "actionlint", "status": "SKIPPED_MISSING_RUNTIME"}],
            }
            with patch("l3b_runner.run_l3b", return_value=fake_l3b):
                rep = deliver_gate.run_deliver_gate(base, tier="full", allow_skipped_engines=True)
                self.assertEqual(rep["status"], "PARTIAL_PASS")
                self.assertEqual(rep["skipped_engines"], ["actionlint"])
                sarif = deliver_gate._to_sarif(rep)
                inv = sarif["runs"][0]["invocations"][0]
                self.assertTrue(inv["executionSuccessful"])
                self.assertEqual(inv["properties"]["status"], "PARTIAL_PASS")
                self.assertEqual(inv["properties"]["skippedEngines"], ["actionlint"])
                note_txt = inv["toolConfigurationNotifications"][0]["message"]["text"]
                self.assertIn("actionlint", note_txt)
                self.assertIn("Skipped Engines", deliver_gate._to_markdown_summary(rep))
                with redirect_stdout(buf := io.StringIO()):
                    rc = deliver_gate.main(
                        ["check", str(base), "--tier", "full", "--allow-skipped-engines"]
                    )
                self.assertEqual(rc, 0)
                self.assertIn("[PARTIAL_PASS]", buf.getvalue())
                self.assertIn("l3b_runner: PARTIAL_PASS (skipped: actionlint)", buf.getvalue())

            fake_l3b_fail = {
                "status": "SKIPPED_MISSING_RUNTIME",
                "passed": False,
                "results": [{"engine": "semgrep", "status": "SKIPPED_MISSING_RUNTIME"}],
            }
            with patch("l3b_runner.run_l3b", return_value=fake_l3b_fail):
                rep_crit = deliver_gate.run_deliver_gate(base, tier="full", fail_on="critical")
                self.assertFalse(rep_crit["passed"])
                self.assertEqual(rep_crit["status"], "FAIL")
                self.assertEqual(rep_crit["skipped_engines"], ["semgrep"])
                self.assertIn("semgrep", rep_crit["failures"][0])
                self.assertIn("--allow-skipped-engines", rep_crit["failures"][0])
                sarif_fail = deliver_gate._to_sarif(rep_crit)
                inv_fail = sarif_fail["runs"][0]["invocations"][0]
                self.assertTrue(inv_fail["executionSuccessful"])
                self.assertEqual(inv_fail["properties"]["status"], "FAIL")

    def test_auto_profile_resolves_small_repo_to_lite_without_ceremony(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text(
                "def ok() -> int:\n    return 1\n",
                encoding="utf-8",
            )
            (base / "docs").mkdir()
            (base / "docs" / "note.md").write_text("# Note\n", encoding="utf-8")
            rep = deliver_gate.run_deliver_gate(base, profile="auto")
            self.assertTrue(rep["passed"])
            self.assertNotIn("doc_gate", rep["checked"])
            self.assertNotIn("rel_gate", rep["checked"])
            self.assertNotIn("contract_gate", rep["checked"])
            self.assertIn("sec_gate", rep["checked"])
            self.assertIn("be_gate", rep["checked"])

    def test_lowercase_docs_index_not_auto_opted_in_and_diff_skips_unrelated_migrations(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "docs").mkdir()
            (repo / "docs" / "index.md").write_text("# MkDocs Home\n", encoding="utf-8")
            (repo / "migrations").mkdir()
            sql_fp = repo / "migrations" / "001.sql"
            sql_fp.write_text("CREATE TABLE t (id INT);\n", encoding="utf-8")
            (repo / "app.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
            for cmd in (["git", "add", "."], ["git", "commit", "-m", "init"]):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("def ok() -> int:\n    return 2\n", encoding="utf-8")
            rep_full = deliver_gate.run_deliver_gate(repo, profile="auto")
            self.assertNotIn("doc_gate", rep_full["checked"])
            rep_diff = deliver_gate.run_deliver_gate(repo, diff_base="HEAD", profile="auto")
            self.assertNotIn("l3b_migration_replay", rep_diff["checked"])

    def test_init_one_command_wheelchair_setup_and_auto_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "legacy.py").write_text(
                "def f():\n    try:\n        return 1\n    except Exception:\n        return 0\n",
                encoding="utf-8",
            )
            for cmd in (["git", "add", "."], ["git", "commit", "-m", "init"]):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            fake_home = Path(tmp) / "fake_home"
            fake_home.mkdir()
            with patch.object(Path, "home", return_value=fake_home):
                self.assertEqual(deliver_gate.main(["init", str(repo)]), 0)
            self.assertTrue((repo / ".claude" / "settings.json").is_file())
            self.assertTrue((repo / ".dev-skills.json").is_file())
            self.assertTrue((repo / ".dev-skills-baseline.json").is_file())
            self.assertEqual(deliver_gate.main(["check", str(repo)]), 0)
            (repo / "new_bad.py").write_text(
                "import pickle\ndef load(b):\n    return pickle.loads(b)\n",
                encoding="utf-8",
            )
            self.assertEqual(deliver_gate.main(["check", str(repo)]), 1)

            cursor_repo = Path(tmp) / "cursor_repo"
            cursor_repo.mkdir()
            (fake_home / ".cursor").mkdir()
            with patch.object(Path, "home", return_value=fake_home):
                self.assertEqual(deliver_gate.main(["init", str(cursor_repo), "--no-baseline"]), 0)
            self.assertTrue((cursor_repo / ".cursor" / "hooks.json").is_file())
            self.assertFalse((cursor_repo / ".claude").exists())

    def test_check_output_writes_utf8_json_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (repo / "ok.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
            out_fp = Path(tmp) / "out" / "report.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = deliver_gate.main(
                    [
                        "check",
                        str(repo),
                        "--profile",
                        "lite",
                        "--format",
                        "json",
                        "--output",
                        str(out_fp),
                    ]
                )
            self.assertEqual(rc, 0)
            raw_bytes = out_fp.read_bytes()
            self.assertFalse(raw_bytes.startswith(b"\xff\xfe"))
            parsed = json.loads(raw_bytes.decode("utf-8"))
            self.assertTrue(parsed["passed"])

    def test_init_refresh_reseals_baseline_without_rewriting_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (repo / "bad.py").write_text(
                'from pickle import loads\nloads(b"x")\n', encoding="utf-8"
            )
            self.assertEqual(deliver_gate.main(["init", str(repo), "--host", "claude"]), 0)
            bl = json.loads((repo / ".dev-skills-baseline.json").read_text(encoding="utf-8"))
            self.assertEqual(bl["count"], 1)
            (repo / "renamed.py").write_text(
                (repo / "bad.py").read_text(encoding="utf-8"), encoding="utf-8"
            )
            (repo / "bad.py").unlink()
            (repo / ".claude" / "settings.json").unlink()
            self.assertEqual(deliver_gate.main(["init", str(repo), "--refresh"]), 0)
            self.assertFalse((repo / ".claude" / "settings.json").exists())
            bl2 = json.loads((repo / ".dev-skills-baseline.json").read_text(encoding="utf-8"))
            self.assertEqual(bl2["items"][0]["file"], "renamed.py")

    def test_run_deliver_gate_emits_gate_timings_and_stop_hook_uses_auto_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "legacy.py").write_text(
                'from pickle import loads\nloads(b"x")\n', encoding="utf-8"
            )
            for cmd in (["git", "add", "."], ["git", "commit", "-m", "init"]):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)

            rep = deliver_gate.run_deliver_gate(repo, profile="lite")
            self.assertIn("gate_timings_ms", rep)
            self.assertIn("total_ms", rep)
            self.assertGreater(rep["total_ms"], 0.0)
            self.assertIn("sec_gate", rep["gate_timings_ms"])

            ev_stop = {"cwd": str(repo), "hook_event_name": "Stop"}
            with (
                patch.dict(
                    os.environ,
                    {"DEV_SKILLS_HOOK_TIMEOUT_SEC": "15", "DEV_SKILLS_DAEMON_AUTO_LAUNCH": "0"},
                ),
                patch.object(sys, "stdin", io.StringIO(json.dumps(ev_stop))),
                redirect_stdout(buf := io.StringIO()),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0, buf.getvalue())

    def test_scan_context_preserves_exact_findings_vs_no_ctx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "bad.py").write_text(
                'from pickle import loads\nloads(b"x")\n', encoding="utf-8"
            )
            (repo / "ok.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n")
            (repo / "bad.sql").write_text("DROP TABLE users;\n", encoding="utf-8")

            rep_ctx = deliver_gate.run_deliver_gate(repo, profile="standard")
            with patch.dict(os.environ, {"DEV_SKILLS_NO_CTX": "1"}):
                rep_no_ctx = deliver_gate.run_deliver_gate(repo, profile="standard")

            self.assertEqual(rep_ctx["checked"], rep_no_ctx["checked"])
            self.assertEqual(rep_ctx["findings"], rep_no_ctx["findings"])
            self.assertEqual(rep_ctx["failures"], rep_no_ctx["failures"])
            self.assertEqual(rep_ctx["unknowns"], rep_no_ctx["unknowns"])

    def test_ignore_rules_clears_matching_failures_without_ghost_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "index.html").write_text("<img src='a.png'>", encoding="utf-8")
            (repo / ".dev-skills.json").write_text(
                json.dumps({"ignore_rules": ["UI_IMG_MISSING_ALT"]}), encoding="utf-8"
            )
            rep = deliver_gate.run_deliver_gate(repo, profile="lite")
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertTrue(rep["passed"])
            self.assertEqual(rep["failures"], [])

    def test_auto_diff_base_without_head_falls_back_to_full_scan_and_honors_exclude(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
            (repo / "ignored").mkdir()
            (repo / "ignored" / "bad.py").write_text(
                'from pickle import loads\nloads(b"x")\n', encoding="utf-8"
            )
            (repo / "ok.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n")
            (repo / ".dev-skills.json").write_text(
                json.dumps({"diff_base": "auto", "exclude": ["ignored"]}), encoding="utf-8"
            )
            rep = deliver_gate.run_deliver_gate(repo, profile="lite")
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertEqual(rep["findings"], [])
            self.assertEqual(rep["failures"], [])


    def test_pre_tool_use_write_completes_under_3s_and_blocks_bad_content(self) -> None:
        import time

        payload_ok = json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {
                    "file_path": str(ROOT / "scripts" / "nonexistent_probe_new.py"),
                    "content": "def ok(x: int) -> int:\n    return x + 1\n",
                },
            }
        )
        t0 = time.monotonic()
        with patch.object(sys, "stdin", io.StringIO(payload_ok)):
            rc_ok = deliver_gate.main(["hook", str(ROOT)])
        elapsed = time.monotonic() - t0
        self.assertEqual(rc_ok, 0)
        self.assertLess(elapsed, 3.0)

        payload_bad = json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Write",
                "tool_input": {
                    "file_path": str(ROOT / "scripts" / "nonexistent_probe_bad.py"),
                    "content": "import requests\nrequests.get(url)\n",
                },
            }
        )
        with patch.object(sys, "stdin", io.StringIO(payload_bad)):
            rc_bad = deliver_gate.main(["hook", str(ROOT)])
        self.assertEqual(rc_bad, 2)

    def test_check_telemetry_out_appends_jsonl_hits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "bad.py").write_text("import pickle\npickle.loads(b'x')\n", encoding="utf-8")
            tel = base / "hits.jsonl"
            with redirect_stdout(io.StringIO()):
                rc = deliver_gate.main(
                    [
                        "check",
                        str(base),
                        "--profile",
                        "lite",
                        "--no-baseline",
                        "--telemetry-out",
                        str(tel),
                    ]
                )
            self.assertEqual(rc, 1)
            lines = [
                json.loads(ln)
                for ln in tel.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            self.assertTrue(any(r["rule_id"] == "SEC_APP_UNSAFE_DESER_OR_EVAL" for r in lines))

    def test_diff_mode_scans_polyglot_go_files_in_sec_and_test_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "handler.go").write_text(
                "package main\nfunc ok() int { return 1 }\n", encoding="utf-8"
            )
            (repo / "handler_test.go").write_text(
                'package main\nimport "testing"\n'
                "func TestOk(t *testing.T) { if ok() != 1 { t.Fatal() } }\n",
                encoding="utf-8",
            )
            for cmd in (["git", "add", "."], ["git", "commit", "-m", "init"]):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)

            (repo / "handler.go").write_text(
                "package main\nimport (\n\t\"net/http\"\n\t\"os/exec\"\n)\n"
                "func run(r *http.Request) {\n\tcmd := r.URL.Query().Get(\"cmd\")\n"
                "\texec.Command(\"sh\", \"-c\", cmd).Run()\n}\n",
                encoding="utf-8",
            )
            (repo / "handler_test.go").write_text(
                "package main\nimport \"testing\"\nfunc TestOk(t *testing.T) {}\n",
                encoding="utf-8",
            )
            rep = deliver_gate.run_deliver_gate(repo, diff_base="HEAD", profile="standard")
            self.assertFalse(rep["passed"], rep)
            gates_hit = {f["gate"] for f in rep["findings"]}
            self.assertIn("sec_gate", gates_hit, rep["findings"])
            self.assertGreaterEqual(rep["scanned_files"], 2)

    def test_parallel_full_repo_gates_match_serial_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "bad.py").write_text(
                'from pickle import loads\nloads(b"x")\n', encoding="utf-8"
            )
            (repo / "ok.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n")
            (repo / "index.html").write_text("<img src='a.png'>\n", encoding="utf-8")
            (repo / "bad.sql").write_text("DROP TABLE users;\n", encoding="utf-8")

            with (
                patch.object(deliver_gate, "_PARALLEL_GATE_MIN_FILES", 1),
                patch.dict(os.environ, {"DEV_SKILLS_PARALLEL": "1"}),
            ):
                rep_par = deliver_gate.run_deliver_gate(repo, profile="standard")
            with patch.dict(os.environ, {"DEV_SKILLS_NO_PARALLEL": "1"}):
                rep_ser = deliver_gate.run_deliver_gate(repo, profile="standard")

            self.assertEqual(rep_par["passed"], rep_ser["passed"])
            self.assertEqual(rep_par["checked"], rep_ser["checked"])
            self.assertEqual(rep_par["scanned_files"], rep_ser["scanned_files"])
            self.assertEqual(rep_par["findings"], rep_ser["findings"])
            self.assertEqual(rep_par["failures"], rep_ser["failures"])
            self.assertEqual(rep_par["unknowns"], rep_ser["unknowns"])


    def test_auto_target_regressions_skip_unrelated_and_trigger_on_gate_or_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "examples" / "demo").mkdir(parents=True)
            (root / "scripts" / "eval_corpus.py").write_text("# stub\n", encoding="utf-8")
            html_file = root / "examples" / "demo" / "index.html"
            html_file.write_text(
                "<!doctype html><html><body>ok</body></html>\n", encoding="utf-8"
            )

            checked_doc: list[str] = []
            failures_doc: list[str] = []
            deliver_gate._run_auto_target_regressions(
                root,
                ["README.md", "skills/router/SKILL.md"],
                require_runtime=False,
                checked=checked_doc,
                failures=failures_doc,
            )
            self.assertEqual(checked_doc, [])
            self.assertEqual(failures_doc, [])

            fake_ok = subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=json.dumps(
                    {"ground_truth": {"passes_precision_floor": True, "fp": 0, "fn": 0}}
                ),
                stderr="",
            )
            fake_bad = subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=json.dumps(
                    {"ground_truth": {"passes_precision_floor": False, "fp": 1, "fn": 0}}
                ),
                stderr="",
            )
            checked_gate: list[str] = []
            failures_gate: list[str] = []
            with patch.object(deliver_gate.subprocess, "run", return_value=fake_ok):
                deliver_gate._run_auto_target_regressions(
                    root,
                    ["scripts/ai_gate.py"],
                    require_runtime=False,
                    checked=checked_gate,
                    failures=failures_gate,
                )
            self.assertEqual(checked_gate, ["auto_eval_corpus_gt"])
            self.assertEqual(failures_gate, [])

            checked_gate_bad: list[str] = []
            failures_gate_bad: list[str] = []
            with patch.object(deliver_gate.subprocess, "run", return_value=fake_bad):
                deliver_gate._run_auto_target_regressions(
                    root,
                    ["scripts/ai_gate.py"],
                    require_runtime=False,
                    checked=checked_gate_bad,
                    failures=failures_gate_bad,
                )
            self.assertEqual(checked_gate_bad, ["auto_eval_corpus_gt"])
            self.assertEqual(len(failures_gate_bad), 1)
            self.assertIn("fp=1", failures_gate_bad[0])

            probe_calls: list[tuple[str, bool, bool, bool]] = []

            class _FakeProbe:
                @staticmethod
                def probe_target(
                    target: str,
                    *,
                    require_runtime: bool = False,
                    interact: bool = False,
                    stress: bool = False,
                ) -> dict[str, object]:
                    probe_calls.append((target, require_runtime, interact, stress))
                    return {"status": "FAIL", "passed": False}

            checked_html: list[str] = []
            failures_html: list[str] = []
            with patch.object(deliver_gate, "_ensure_gate", return_value=_FakeProbe()):
                deliver_gate._run_auto_target_regressions(
                    root,
                    ["examples/demo/index.html"],
                    require_runtime=False,
                    checked=checked_html,
                    failures=failures_html,
                )
            self.assertEqual(checked_html, ["auto_ui_runtime_probe"])
            self.assertEqual(len(failures_html), 1)
            self.assertEqual(
                probe_calls,
                [(str(html_file.resolve()), False, True, True)],
            )

    def test_hook_auto_routes_skills_in_external_repo_and_resets_on_compact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ext_repo = Path(tmp) / "ext_company_repo"
            ext_repo.mkdir()
            state_dir = Path(tmp) / "hook_state"
            sid = "sess-auto-route-ext"
            env = {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}

            def _call_hook(payload_obj: dict[str, object]) -> tuple[int, str]:
                buf = io.StringIO()
                with (
                    patch.dict(os.environ, env, clear=False),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(payload_obj))),
                    redirect_stdout(buf),
                ):
                    rc = deliver_gate.main(["hook", str(ext_repo)])
                return rc, buf.getvalue()

            rc1, out1 = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(ext_repo),
                    "prompt": "帮我调整这个 React 组件的布局样式",
                }
            )
            self.assertEqual(rc1, 0)
            ctx1 = json.loads(out1)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("[AUTO_SKILL:frontend (skills/frontend/SKILL.md)]", ctx1)

            rc2, out2 = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(ext_repo),
                    "prompt": "再微调一下这个 React 组件的间距",
                }
            )
            self.assertEqual(rc2, 0)
            self.assertEqual(out2.strip(), "")

            rc3, out3 = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(ext_repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(ext_repo / "migrations" / "001_init.sql"),
                        "content": "CREATE TABLE items (id INTEGER PRIMARY KEY);\n",
                    },
                }
            )
            self.assertEqual(rc3, 0)
            ctx3 = json.loads(out3)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("[AUTO_SKILL:storage (skills/storage/SKILL.md)]", ctx3)

            rc4, _ = _call_hook(
                {
                    "hook_event_name": "SessionStart",
                    "source": "compact",
                    "session_id": sid,
                    "cwd": str(ext_repo),
                }
            )
            self.assertEqual(rc4, 0)

            rc5, out5 = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(ext_repo),
                    "prompt": "继续改这个前端页面的 CSS",
                }
            )
            self.assertEqual(rc5, 0)
            ctx5 = json.loads(out5)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("[AUTO_SKILL:frontend (skills/frontend/SKILL.md)]", ctx5)

    def test_hook_mid_session_rush_mode_softens_gates_and_replays_deferred_on_normal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "rush_repo"
            (repo / ".claude").mkdir(parents=True)
            (repo / ".claude" / ".grill-lock.json").write_text(
                json.dumps({"status": "open", "blocking_questions": ["Q1"]}),
                encoding="utf-8",
            )
            state_dir = Path(tmp) / "hook_state"
            sid = "sess-rush-mode"
            env = {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}

            def _call_hook(payload_obj: dict[str, object]) -> tuple[int, str]:
                buf = io.StringIO()
                with (
                    patch.dict(os.environ, env, clear=False),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(payload_obj))),
                    redirect_stdout(buf),
                ):
                    rc = deliver_gate.main(["hook", str(repo)])
                return rc, buf.getvalue()

            rc_rush, out_rush = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(repo),
                    "prompt": "现在赶工先跑通，帮我改一下前端页面",
                }
            )
            self.assertEqual(rc_rush, 0)
            ctx_rush = json.loads(out_rush)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("SESSION_MODE [rush]", ctx_rush)
            self.assertIn("[SKILL_REDLINE:frontend]", ctx_rush)
            self.assertNotIn("[AUTO_SKILL:frontend", ctx_rush)

            rc_plan, out_plan = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(repo / "docs" / "plans" / "hotfix.md"),
                        "content": "# Hotfix\n",
                    },
                }
            )
            self.assertEqual(rc_plan, 0, out_plan)

            rc_crit, _ = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(repo / "bad_hotfix.py"),
                        "content": "import pickle\npickle.loads(b'x')\n",
                    },
                }
            )
            self.assertEqual(rc_crit, 2)

            rc_norm, out_norm = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(repo),
                    "prompt": "退出赶工，恢复正常流程，继续看前端组件",
                }
            )
            self.assertEqual(rc_norm, 0)
            ctx_norm = json.loads(out_norm)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("SESSION_MODE [normal]", ctx_norm)
            self.assertIn("RUSH_DEFERRED_CLEANUP", ctx_norm)
            self.assertIn("GRILL_LOCK_DEFERRED (docs/plans/hotfix.md)", ctx_norm)
            self.assertIn("[AUTO_SKILL:frontend (skills/frontend/SKILL.md)]", ctx_norm)

    def test_hook_doc_only_prompt_does_not_false_trigger_release_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "doc_repo"
            repo.mkdir()
            state_dir = Path(tmp) / "hook_state"
            env = {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}
            buf = io.StringIO()
            payload = {
                "hook_event_name": "UserPromptSubmit",
                "session_id": "sess-doc-only",
                "cwd": str(repo),
                "prompt": "把 README 里关于 Docker 部署的旧说明删掉",
            }
            with (
                patch.dict(os.environ, env, clear=False),
                patch.object(sys, "stdin", io.StringIO(json.dumps(payload))),
                redirect_stdout(buf),
            ):
                rc = deliver_gate.main(["hook", str(repo)])
            self.assertEqual(rc, 0)
            ctx = json.loads(buf.getvalue())["hookSpecificOutput"]["additionalContext"]
            self.assertIn("[AUTO_SKILL:docs-worker (skills/docs-worker/SKILL.md)]", ctx)
            self.assertNotIn("[AUTO_SKILL:release", ctx)

    def test_intake_semantic_domains_confirm_release_and_high_risk_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "intake_repo"
            repo.mkdir()
            state_dir = Path(tmp) / "hook_state"
            sid = "sess-intake-guard"
            env = {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}

            buf_in = io.StringIO()
            with (
                patch.dict(os.environ, env, clear=False),
                redirect_stdout(buf_in),
            ):
                rc_in = deliver_gate.main(
                    [
                        "intake",
                        str(repo),
                        "--session-id",
                        sid,
                        "--risk",
                        "low",
                        "--mode",
                        "surgical",
                        "--domains",
                        "backend,storage",
                        "--awaiting-confirm",
                    ]
                )
            self.assertEqual(rc_in, 0)
            rep_in = json.loads(buf_in.getvalue())
            self.assertEqual(rep_in["status"], "recorded")
            self.assertEqual(rep_in["domains"], ["backend", "storage"])
            self.assertTrue(rep_in["awaiting_confirm"])
            joined_skills = "\n".join(rep_in["injected_skills"])
            self.assertIn("[AUTO_SKILL:backend (skills/backend/SKILL.md)]", joined_skills)
            self.assertIn("[AUTO_SKILL:storage (skills/storage/SKILL.md)]", joined_skills)

            def _call_hook(payload_obj: dict[str, object]) -> tuple[int, str]:
                buf = io.StringIO()
                with (
                    patch.dict(os.environ, env, clear=False),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(payload_obj))),
                    redirect_stdout(buf),
                ):
                    rc = deliver_gate.main(["hook", str(repo)])
                return rc, buf.getvalue()

            rc_cf, out_cf = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(repo),
                    "prompt": "选 A，干吧",
                }
            )
            self.assertEqual(rc_cf, 0)
            ctx_cf = json.loads(out_cf)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("INTAKE_CONFIRMED", ctx_cf)

            rc_hr, out_hr = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(repo / "services" / "payment_service.py"),
                        "content": "def charge_order(order_id: str) -> bool:\n    return True\n",
                    },
                }
            )
            self.assertEqual(rc_hr, 0)
            ctx_hr = json.loads(out_hr)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("HIGH_RISK_RUNTIME_GUARD (payment_service.py)", ctx_hr)

    def test_hook_overhaul_mode_prompts_html_preview_until_preview_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "overhaul_repo"
            repo.mkdir()
            state_dir = Path(tmp) / "hook_state"
            sid = "sess-overhaul-ui"
            env = {"DEV_SKILLS_HOOK_STATE_DIR": str(state_dir)}

            def _call_hook(payload_obj: dict[str, object]) -> tuple[int, str]:
                buf = io.StringIO()
                with (
                    patch.dict(os.environ, env, clear=False),
                    patch.object(sys, "stdin", io.StringIO(json.dumps(payload_obj))),
                    redirect_stdout(buf),
                ):
                    rc = deliver_gate.main(["hook", str(repo)])
                return rc, buf.getvalue()

            rc_ov, out_ov = _call_hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": sid,
                    "cwd": str(repo),
                    "prompt": "大刀阔斧重做 UI，不要玩改良主义",
                }
            )
            self.assertEqual(rc_ov, 0)
            ctx_ov = json.loads(out_ov)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("SESSION_MODE [overhaul]", ctx_ov)

            rc_tsx1, out_tsx1 = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(repo / "src" / "pages" / "Dashboard.tsx"),
                        "content": "export function Dashboard() { return <main>ok</main>; }\n",
                    },
                }
            )
            self.assertEqual(rc_tsx1, 0)
            ctx_tsx1 = json.loads(out_tsx1)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("OVERHAUL_PREVIEW_REMINDER (Dashboard.tsx)", ctx_tsx1)

            rc_html, _ = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(repo / "preview" / "dashboard-compare.html"),
                        "content": (
                            "<!doctype html><html lang='en'><body>"
                            "<main>ok</main></body></html>\n"
                        ),
                    },
                }
            )
            self.assertEqual(rc_html, 0)

            rc_tsx2, out_tsx2 = _call_hook(
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "cwd": str(repo),
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": str(repo / "src" / "pages" / "Settings.tsx"),
                        "content": "export function Settings() { return <main>ok</main>; }\n",
                    },
                }
            )
            self.assertEqual(rc_tsx2, 0)
            self.assertNotIn("OVERHAUL_PREVIEW_REMINDER", out_tsx2)


    def test_vibecheck_uses_eff_profile_and_bypasses_daemon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "app.py").write_text("x = 1" + chr(10), encoding="utf-8")
            seen_profiles: list[str] = []

            def fake_vc(_root: Path, *, profile: str = "fast") -> dict:
                seen_profiles.append(profile)
                return {
                    "passed": True,
                    "profile": "strict" if profile == "strict" else "fast",
                    "scanned_files": 1,
                    "findings": [],
                    "project_guards": [],
                }

            with (
                patch.object(deliver_gate, "_resolve_daemon_port", return_value=49999),
                patch.object(deliver_gate, "_run_vibecheck_preflight", side_effect=fake_vc),
                patch(
                    "deliver_daemon.query_daemon",
                    side_effect=AssertionError("daemon not bypassed"),
                ),
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main([
                        "check",
                        str(repo),
                        "--profile",
                        "auto",
                        "--with-vibecheck",
                        "--format",
                        "json",
                    ])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertEqual(seen_profiles, ["lite"])
            rep = json.loads(buf.getvalue())
            self.assertEqual(rep["vibecheck"]["profile"], "fast")

    def test_changed_flag_sets_diff_base_head_and_passes_changed_only_to_vibecheck(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            def _git(*g_args: str) -> None:
                subprocess.run(
                    ["git", *g_args], cwd=repo, check=True, capture_output=True
                )

            _git("init")
            _git("config", "user.email", "t@e.com")
            _git("config", "user.name", "T")
            (repo / "base.py").write_text("x = 1\n", encoding="utf-8")
            _git("add", ".")
            _git("commit", "-m", "init")
            (repo / "changed.py").write_text("y = 2\n", encoding="utf-8")
            seen: list[dict[str, object]] = []

            def fake_vc(_root: Path, *, profile: str = "fast", changed_only: bool = False) -> dict:
                seen.append({"profile": profile, "changed_only": changed_only})
                return {
                    "passed": True,
                    "profile": "fast",
                    "scanned_files": 1,
                    "findings": [],
                    "project_guards": [],
                }

            with patch.object(deliver_gate, "_run_vibecheck_preflight", side_effect=fake_vc):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main([
                        "check",
                        str(repo),
                        "--changed",
                        "--with-vibecheck",
                        "--format",
                        "json",
                    ])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertEqual(seen, [{"profile": "strict", "changed_only": True}])
            rep = json.loads(buf.getvalue())
            self.assertEqual(rep.get("diff_base"), "HEAD")

    def test_base_flag_forwards_diff_base_to_vibecheck(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            def _git(*g_args: str) -> None:
                subprocess.run(["git", *g_args], cwd=repo, check=True, capture_output=True)

            _git("init")
            _git("config", "user.email", "t@e.com")
            _git("config", "user.name", "T")
            (repo / "base.py").write_text("x = 1\n", encoding="utf-8")
            _git("add", ".")
            _git("commit", "-m", "init")
            (repo / "feat.py").write_text("y = 2\n", encoding="utf-8")
            _git("add", ".")
            _git("commit", "-m", "feat")
            seen: list[dict[str, object]] = []

            def fake_vc(
                _root: Path,
                *,
                profile: str = "fast",
                changed_only: bool = False,
                diff_base: str | None = None,
            ) -> dict:
                seen.append(
                    {"profile": profile, "changed_only": changed_only, "diff_base": diff_base}
                )
                return {
                    "passed": True,
                    "profile": "fast",
                    "scanned_files": 1,
                    "findings": [],
                    "project_guards": [],
                }

            with patch.object(deliver_gate, "_run_vibecheck_preflight", side_effect=fake_vc):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main([
                        "check",
                        str(repo),
                        "--diff-base",
                        "HEAD~1",
                        "--with-vibecheck",
                        "--format",
                        "json",
                    ])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertEqual(
                seen, [{"profile": "strict", "changed_only": False, "diff_base": "HEAD~1"}]
            )

    def test_vibecheck_unavailable_emits_warning_instead_of_silent_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            with patch.object(
                deliver_gate,
                "_run_vibecheck_preflight",
                return_value={"_error": "vibecheck CLI not found"},
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main(
                        ["check", str(repo), "--with-vibecheck", "--format", "json"]
                    )
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertNotIn("vibecheck", rep["checked"])
            self.assertEqual(
                rep["vibecheck"], {"passed": False, "error": "vibecheck CLI not found"}
            )
            self.assertTrue(any("vibecheck skipped:" in w for w in rep.get("warnings", [])))

    def test_vibecheck_respects_fail_on_critical_severity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            fake_rep = {
                "passed": False,
                "profile": "fast",
                "scanned_files": 1,
                "findings": [
                    {
                        "rule_id": "VC_DEPLOY_BLINDSPOT",
                        "severity": "medium",
                        "file": "Dockerfile",
                        "line": 1,
                        "summary": "minor",
                        "fix_prompt": "fix",
                    }
                ],
                "project_guards": [],
            }
            with patch.object(deliver_gate, "_run_vibecheck_preflight", return_value=fake_rep):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main([
                        "check",
                        str(repo),
                        "--with-vibecheck",
                        "--fail-on",
                        "critical",
                        "--format",
                        "json",
                    ])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep["passed"])
            self.assertTrue(rep["vibecheck"]["passed"])
            self.assertEqual(rep["vibecheck"]["added_findings"], 1)
            self.assertTrue(any("non-critical finding" in w for w in rep.get("warnings", [])))

    def test_warnings_disclosure_symmetry_across_text_markdown_sarif(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'app.py').write_text('x = 1\n', encoding='utf-8')
            for fmt in ('text', 'markdown', 'sarif'):
                with patch.object(
                    deliver_gate,
                    '_run_vibecheck_preflight',
                    return_value={'_error': 'vibecheck missing'},
                ):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = deliver_gate.main(
                            ['check', str(repo), '--with-vibecheck', '--format', fmt]
                        )
                self.assertEqual(rc, 0, f'{fmt}: {buf.getvalue()}')
                out = buf.getvalue()
                if fmt == 'text':
                    self.assertIn('[WARN] vibecheck skipped: vibecheck missing', out)
                elif fmt == 'markdown':
                    self.assertIn('### Warnings', out)
                    self.assertIn('- vibecheck skipped: vibecheck missing', out)
                else:
                    sarif = json.loads(out)
                    inv = sarif['runs'][0]['invocations'][0]
                    self.assertIn(
                        'vibecheck skipped: vibecheck missing',
                        inv['properties']['warnings'],
                    )
                    self.assertTrue(
                        any(
                            'vibecheck skipped: vibecheck missing' in n['message']['text']
                            for n in inv['toolConfigurationNotifications']
                        )
                    )
            md_many = deliver_gate._to_markdown_summary(
                {
                    'status': 'PASS',
                    'checked': ['sec_gate'],
                    'findings': [],
                    'warnings': [f'w{i}' for i in range(12)],
                }
            )
            self.assertIn('- ... and 2 more warning(s)', md_many)

    def test_hook_normalizes_relative_paths_and_protects_guardrail_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'scripts').mkdir()
            (repo / 'scripts' / 'deliver_gate.py').write_text('# guard\n', encoding='utf-8')
            (repo / '.claude' / 'rules').mkdir(parents=True)
            def _hook_case(tool_name: str, tool_input: dict) -> dict:
                return {
                    'hook_event_name': 'PreToolUse',
                    'tool_name': tool_name,
                    'tool_input': tool_input,
                    'cwd': str(repo),
                }

            cases = [
                (
                    _hook_case(
                        'Write',
                        {
                            'file_path': './scripts/../scripts/deliver_gate.py',
                            'content': 'x = 1\n',
                        },
                    ),
                    2,
                ),
                (
                    _hook_case(
                        'aki__move_file',
                        {'source': '.claude/rules', 'destination': 'tmp_rules'},
                    ),
                    2,
                ),
                (
                    _hook_case(
                        'Bash', {'command': 'mv ./scripts/deliver_gate.py /tmp/x'}
                    ),
                    2,
                ),
                (_hook_case('Bash', {'command': 'rm -rf .claude/rules'}), 2),
                (
                    _hook_case('Bash', {'command': 'rm -rf .git/./hooks/pre-commit'}),
                    2,
                ),
                (
                    _hook_case(
                        'Bash',
                        {
                            'command': (
                                'python -u -c "open(\'scripts/deliver_gate.py\',\'w\')"'
                            )
                        },
                    ),
                    2,
                ),
                (
                    _hook_case(
                        'Bash', {'command': 'git checkout -- .claude/settings.json'}
                    ),
                    2,
                ),
                (
                    _hook_case('Bash', {'command': 'echo "{}" > .claude/settings.json'}),
                    2,
                ),
                (
                    _hook_case(
                        'Bash', {'command': 'cat .claude/settings.json 2>/dev/null'}
                    ),
                    0,
                ),
                (
                    _hook_case(
                        'Bash',
                        {'command': 'python scripts/deliver_gate.py doctor . > report.txt'},
                    ),
                    0,
                ),
                (_hook_case('aki__delete_file', {'path': '.git'}), 2),
                (
                    _hook_case(
                        'Write', {'file_path': 'rules/custom.md', 'content': '# ok\n'}
                    ),
                    0,
                ),
                (
                    _hook_case(
                        'Write', {'file_path': './app.py', 'content': 'x = 1\n'}
                    ),
                    0,
                ),
            ]
            for payload, expected_rc in cases:
                with patch.object(sys, 'stdin', io.StringIO(json.dumps(payload))):
                    out_buf = io.StringIO()
                    err_buf = io.StringIO()
                    with redirect_stdout(out_buf), patch.object(sys, 'stderr', err_buf):
                        rc = deliver_gate.main(['hook'])
                self.assertEqual(
                    rc,
                    expected_rc,
                    f'payload={payload} out={out_buf.getvalue()} err={err_buf.getvalue()}',
                )

    def test_doctor_verifies_fail_closed_hook_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = deliver_gate.main(['doctor', str(repo), '--format', 'json'])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep['passed'])
            by_name = {c['name']: c for c in rep['checks']}
            for required in (
                'hook_malformed_json_fail_closed',
                'hook_empty_payload_fail_closed',
                'hook_watchdog_timeout_fail_closed',
                'hook_internal_error_fail_closed',
                'hook_path_and_guard_dir_protection',
            ):
                self.assertIn(required, by_name)
                self.assertTrue(by_name[required]['passed'], by_name[required])

    def test_vibecheck_semantic_alias_dedups_and_enriches_fix_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'api.ts').write_text(
                'export function h(res: any, err: any) {\n'
                '  return res.status(500).json({ error: err.stack });\n'
                '}\n',
                encoding='utf-8',
            )
            fake_rep = {
                'schema_version': 1,
                'passed': False,
                'profile': 'fast',
                'scanned_files': 1,
                'findings': [
                    {
                        'rule_id': 'VC_ERROR_LEAK',
                        'severity': 'high',
                        'file': 'api.ts',
                        'line': 2,
                        'summary': 'Raw error stack returned to client',
                        'fix_prompt': (
                            'Return a generic error message and log err.stack server-side.'
                        ),
                    },
                    {
                        'rule_id': 'VC_ENV_NOT_IGNORED',
                        'severity': 'high',
                        'file': '.env',
                        'line': 1,
                        'summary': '.env not ignored',
                        'fix_prompt': 'Add .env to .gitignore.',
                    },
                ],
                'project_guards': [],
            }
            with patch.object(deliver_gate, '_run_vibecheck_preflight', return_value=fake_rep):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main(
                        ['check', str(repo), '--with-vibecheck', '--format', 'json']
                    )
            self.assertEqual(rc, 1, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertEqual(rep['vibecheck']['schema_version'], 1)
            self.assertEqual(rep['vibecheck']['deduped_findings'], 1)
            self.assertEqual(rep['vibecheck']['added_findings'], 1)
            rule_ids = [f['rule_id'] for f in rep['findings']]
            self.assertIn('BE_RAW_ERROR_LEAK', rule_ids)
            self.assertNotIn('VC_ERROR_LEAK', rule_ids)
            self.assertIn('VC_ENV_NOT_IGNORED', rule_ids)
            be_item = next(f for f in rep['findings'] if f['rule_id'] == 'BE_RAW_ERROR_LEAK')
            self.assertEqual(
                be_item.get('fix_prompt'),
                'Return a generic error message and log err.stack server-side.',
            )

    def test_agent_format_shows_top_five_with_fix_prompt_and_remaining_summary(self) -> None:
        rep = {
            'passed': False,
            'checked': ['sec_gate', 'be_gate', 'vibecheck'],
            'failures': ['sec_gate: 3 finding(s)', 'be_gate: 4 finding(s)'],
            'findings': [
                {
                    'rule_id': 'BE_RAW_ERROR_LEAK',
                    'severity': 'high',
                    'file': f'src/f{i}.py',
                    'line': i,
                    'message': f'leak {i}',
                    'fix_prompt': f'Sanitize response {i}',
                }
                for i in range(1, 5)
            ]
            + [
                {
                    'rule_id': 'SEC_SECRET_LITERAL',
                    'severity': 'critical',
                    'file': 'src/auth.py',
                    'line': 10,
                    'message': 'hardcoded key',
                    'fix_prompt': 'Move key to environment variable.',
                },
                {
                    'rule_id': 'UI_TRANSITION_ALL',
                    'severity': 'medium',
                    'file': 'src/a.css',
                    'line': 3,
                    'message': 'avoid transition all',
                },
                {
                    'rule_id': 'UI_TRANSITION_ALL',
                    'severity': 'medium',
                    'file': 'src/b.css',
                    'line': 8,
                    'message': 'avoid transition all',
                },
            ],
            'warnings': ['vibecheck skipped: optional'],
        }
        rendered = deliver_gate._to_agent_summary(rep)
        self.assertIn(
            '[FAIL] deliver_gate: 7 finding(s), 2 gate failure(s) -- showing top 5', rendered
        )
        self.assertIn('1. src/auth.py:10 [SEC_SECRET_LITERAL] (CRITICAL)', rendered)
        self.assertIn('Fix: Move key to environment variable.', rendered)
        self.assertIn('[REMAINING] +2 finding(s): UI_TRANSITION_ALL (2)', rendered)
        self.assertIn('[WARNINGS] 1 non-blocking warning(s) hidden in agent mode', rendered)

    def test_agent_format_uses_detail_label_when_fix_prompt_absent(self) -> None:
        rep = {
            'passed': False,
            'checked': ['sec_gate'],
            'failures': ['sec_gate: 1 finding(s)'],
            'findings': [
                {
                    'rule_id': 'SEC_APP_INJECTION_SQL_OR_CMD',
                    'severity': 'high',
                    'file': 'src/db.py',
                    'line': 42,
                    'message': 'SQL execute() with f-string',
                    'detail': 'cursor.execute(f"SELECT {col}")',
                }
            ],
            'warnings': [],
        }
        rendered = deliver_gate._to_agent_summary(rep)
        self.assertIn('-- showing top 1', rendered)
        self.assertIn('Detail: cursor.execute(f"SELECT {col}")', rendered)
        self.assertNotIn('Fix: cursor.execute', rendered)

    def test_single_tsx_file_skips_be_gate_and_records_repo_index_timing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fp = root / 'BillingPage.tsx'
            fp.write_text(
                'export function BillingPage() { return <div>ok</div>; }\n',
                encoding='utf-8',
            )
            rep = deliver_gate.run_deliver_gate(fp, lang='en')
            self.assertNotIn('be_gate', rep['checked'])
            self.assertIn('ui_gate', rep['checked'])
            self.assertIn('repo_index', rep['gate_timings_ms'])

    def test_single_file_runs_vibecheck_when_explicitly_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fp = root / 'app.py'
            fp.write_text('def ok():\n    return 1\n', encoding='utf-8')
            fake_vc = {'passed': True, 'scanned_files': 1, 'findings': []}
            with patch.object(
                deliver_gate, '_run_vibecheck_preflight', return_value=fake_vc
            ) as mock_vc:
                rep = deliver_gate.run_deliver_gate(fp, lang='en', with_vibecheck=True)
            mock_vc.assert_called_once()
            self.assertIn('vibecheck', rep['checked'])
            self.assertIn('vibecheck', rep['gate_timings_ms'])

    def test_hook_block_uses_agent_summary_with_fix_prompt_and_remaining(self) -> None:
        fake_rep = {
            'passed': False,
            'checked': ['sec_gate', 'be_gate'],
            'failures': ['sec_gate: 1 finding(s)', 'be_gate: 5 finding(s)'],
            'findings': [
                {
                    'rule_id': 'BE_RAW_ERROR_LEAK',
                    'severity': 'high',
                    'file': f'src/f{i}.py',
                    'line': i,
                    'message': f'leak {i}',
                    'fix_prompt': f'Sanitize response {i}',
                }
                for i in range(1, 6)
            ]
            + [
                {
                    'rule_id': 'SEC_SECRET_LITERAL',
                    'severity': 'critical',
                    'file': 'src/auth.py',
                    'line': 10,
                    'message': 'hardcoded key',
                    'fix_prompt': 'Move key to environment variable.',
                },
            ],
            'warnings': ['optional warning'],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_file = root / 'src' / 'auth.py'
            target_file.parent.mkdir(parents=True)
            target_file.write_text('x = 1\n', encoding='utf-8')
            ev = {
                'cwd': str(root),
                'hook_event_name': 'PostToolUse',
                'tool_name': 'Edit',
                'tool_input': {'file_path': str(target_file)},
            }
            buf = io.StringIO()
            with (
                patch.object(deliver_gate, 'run_deliver_gate', return_value=fake_rep),
                patch.object(sys, 'stdin', io.StringIO(json.dumps(ev))),
                patch.object(sys, 'stdout', buf),
            ):
                rc = deliver_gate.main(['hook'])
        self.assertEqual(rc, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload['decision'], 'block')
        reason = payload['reason']
        self.assertIn(
            '[FAIL] deliver_gate: 6 finding(s), 2 gate failure(s) -- showing top 5', reason
        )
        self.assertIn('1. src/auth.py:10 [SEC_SECRET_LITERAL] (CRITICAL)', reason)
        self.assertIn('Fix: Move key to environment variable.', reason)
        self.assertIn('[REMAINING] +1 finding(s): BE_RAW_ERROR_LEAK (1)', reason)

    def test_ci_lint_runs_safe_workflow_checks_and_warns_when_tool_missing(self) -> None:
        import shutil

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / 'scripts').mkdir()
            (repo / 'scripts' / 'check_ok.py').write_text(
                'import sys\nsys.exit(0)\n', encoding='utf-8'
            )
            (repo / 'scripts' / 'check_fail.py').write_text(
                'import sys\nprint("lint err")\nsys.exit(1)\n', encoding='utf-8'
            )
            wf_dir = repo / '.github' / 'workflows'
            wf_dir.mkdir(parents=True)
            (wf_dir / 'ci.yml').write_text(
                'permissions:\n  contents: read\njobs:\n'
                '  test:\n'
                '    steps:\n'
                '      - run: pip install ruff\n'
                '      - run: python scripts/check_ok.py --ci\n'
                '      - run: mypy scripts\n',
                encoding='utf-8',
            )
            orig_which = shutil.which
            with patch.object(
                shutil,
                'which',
                side_effect=lambda cmd: None if cmd == 'mypy' else orig_which(cmd),
            ):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = deliver_gate.main(['check', str(repo), '--format', 'json'])
            self.assertEqual(rc, 0, buf.getvalue())
            rep = json.loads(buf.getvalue())
            self.assertIn('ci_lint', rep['checked'])
            self.assertEqual(len(rep['ci_lint']), 1)
            self.assertTrue(rep['ci_lint'][0]['passed'])
            self.assertTrue(any('ci-lint skipped: mypy scripts' in w for w in rep['warnings']))

            (wf_dir / 'ci.yml').write_text(
                'permissions:\n  contents: read\njobs:\n'
                '  test:\n    steps:\n      - run: python scripts/check_fail.py --ci\n',
                encoding='utf-8',
            )
            buf_fail = io.StringIO()
            with redirect_stdout(buf_fail):
                rc_fail = deliver_gate.main(['check', str(repo), '--format', 'json'])
            self.assertNotEqual(rc_fail, 0, buf_fail.getvalue())
            rep_fail = json.loads(buf_fail.getvalue())
            self.assertFalse(rep_fail['passed'])
            self.assertTrue(any('ci_lint:' in f for f in rep_fail['failures']))

            buf_skip = io.StringIO()
            with redirect_stdout(buf_skip):
                rc_skip = deliver_gate.main(
                    ['check', str(repo), '--no-ci-lint', '--format', 'json']
                )
            self.assertEqual(rc_skip, 0, buf_skip.getvalue())
            self.assertNotIn('ci_lint', json.loads(buf_skip.getvalue())['checked'])

    def test_single_file_rust_scopes_repo_index_to_parent_dir(self) -> None:
        import repo_index

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / ".git").mkdir()
            src_dir = repo / "desktop" / "src-tauri" / "src"
            src_dir.mkdir(parents=True)
            rs_file = src_dir / "lib.rs"
            rs_file.write_text("pub fn add(a: i32, b: i32) -> i32 { a + b }\n", encoding="utf-8")

            seen_roots: list[Path] = []
            orig_build = repo_index.build_repo_index

            def _spy_build(root: Path, *args: object, **kwargs: object):
                seen_roots.append(Path(root).resolve())
                return orig_build(root, *args, **kwargs)

            with patch.object(repo_index, "build_repo_index", side_effect=_spy_build):
                rep = deliver_gate.run_deliver_gate(rs_file, profile="lite")
            self.assertTrue(rep["passed"], rep)
            self.assertEqual(seen_roots, [src_dir.resolve()])
            self.assertIn("repo_index", rep.get("gate_timings_ms", {}))


if __name__ == "__main__":
    unittest.main()
