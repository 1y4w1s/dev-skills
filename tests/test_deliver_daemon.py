from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_daemon  # noqa: E402
import deliver_gate  # noqa: E402


class TestDeliverDaemon(unittest.TestCase):
    def test_daemon_caches_warm_check_and_invalidates_on_file_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "app.py"
            app.write_text("def ok(x: int) -> int:\n    return x + 1\n", encoding="utf-8")

            daemon = deliver_daemon.DeliverDaemon(port=0)
            port = daemon.start()
            try:
                r1 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertFalse(r1["cache_hit"])
                self.assertTrue(r1["passed"], r1)

                r2 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertTrue(r2["cache_hit"])
                self.assertLess(r2["daemon_ms"], 150.0)

                app.write_text(
                    "import pickle\ndef bad(b: bytes):\n    return pickle.loads(b)\n",
                    encoding="utf-8",
                )
                r3 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertFalse(r3["cache_hit"])
                self.assertFalse(r3["passed"])
            finally:
                daemon.stop()

    def test_deliver_gate_cli_check_uses_daemon_port(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.py").write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
            daemon = deliver_daemon.DeliverDaemon(port=0)
            port = daemon.start()
            try:
                rc1 = deliver_gate.main(["check", str(root), "--daemon-port", str(port)])
                self.assertEqual(rc1, 0)
                r2 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertTrue(r2["cache_hit"])
            finally:
                daemon.stop()

    def test_state_file_discovery_and_stop_hook_uses_daemon(self) -> None:
        import io
        import json
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.py").write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
            sf = root / "daemon.json"
            daemon = deliver_daemon.DeliverDaemon(port=0, state_file=sf, root=root)
            port = daemon.start()
            try:
                self.assertEqual(
                    deliver_daemon.resolve_running_daemon_port(root, state_file=sf), port
                )
                with patch.object(
                    deliver_daemon, "resolve_running_daemon_port", return_value=port
                ):
                    with patch.object(
                        sys,
                        "stdin",
                        io.StringIO(json.dumps({"cwd": str(root), "hook_event_name": "Stop"})),
                    ):
                        rc = deliver_gate.main(["hook"])
                    self.assertEqual(rc, 0)
            finally:
                daemon.stop()
                self.assertFalse(sf.exists())

    def test_init_daemon_port_config_used_by_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.py").write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
            daemon = deliver_daemon.DeliverDaemon(port=0)
            port = daemon.start()
            try:
                rc_init = deliver_gate.main(
                    [
                        "init",
                        str(root),
                        "--host",
                        "claude",
                        "--local",
                        "--no-baseline",
                        "--daemon-port",
                        str(port),
                    ]
                )
                self.assertEqual(rc_init, 0)
                rc_chk = deliver_gate.main(["check", str(root)])
                self.assertEqual(rc_chk, 0)
                r2 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertTrue(r2["cache_hit"])
            finally:
                daemon.stop()

    def test_daemon_callers_endpoint_uses_in_memory_repo_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "target.py").write_text(
                "def shared_helper(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
            )
            (root / "caller.py").write_text(
                "from target import shared_helper\n"
                "def run() -> int:\n"
                "    return shared_helper(41)\n",
                encoding="utf-8",
            )
            daemon = deliver_daemon.DeliverDaemon(port=0)
            port = daemon.start()
            try:
                c1 = deliver_daemon.query_daemon_callers(
                    port,
                    {"root": str(root), "symbol": "shared_helper", "touched_file": "target.py"},
                )
                self.assertFalse(c1["cache_hit"])
                self.assertIn("caller.py", c1["callers"])

                c2 = deliver_daemon.query_daemon_callers(
                    port,
                    {"root": str(root), "symbol": "shared_helper", "touched_file": "target.py"},
                )
                self.assertTrue(c2["cache_hit"])
                self.assertIn("caller.py", c2["callers"])
            finally:
                daemon.stop()

    def test_daemon_requires_token_enforces_root_and_cache_key_parity(self) -> None:
        import http.client
        import json

        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other_tmp:
            root = Path(tmp)
            other = Path(other_tmp)
            (root / "ok.py").write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
            daemon = deliver_daemon.DeliverDaemon(port=0, root=root)
            port = daemon.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2.0)
                conn.request("POST", "/check", body=b"{}", headers={"Content-Length": "2"})
                r_unauth = conn.getresponse()
                r_unauth.read()
                conn.close()
                self.assertEqual(r_unauth.status, 401)

                conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=2.0)
                body = json.dumps({"root": str(other)}).encode("utf-8")
                conn2.request(
                    "POST",
                    "/check",
                    body=body,
                    headers={"Content-Length": str(len(body)), "X-Dev-Skills-Token": daemon._token},
                )
                r_oob = conn2.getresponse()
                r_oob.read()
                conn2.close()
                self.assertEqual(r_oob.status, 403)

                r_fast = deliver_daemon.query_daemon(
                    port, {"root": str(root), "lang": "en", "tier": "fast"}
                )
                self.assertFalse(r_fast["cache_hit"])
                r_full = deliver_daemon.query_daemon(
                    port, {"root": str(root), "lang": "en", "tier": "full", "no_suppress": True}
                )
                self.assertFalse(r_full["cache_hit"])
            finally:
                daemon.stop()

    def test_check_falls_back_to_local_when_daemon_returns_401(self) -> None:
        import json
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "ok.py").write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
            custom_sf = Path(tmp) / "other.json"
            daemon = deliver_daemon.DeliverDaemon(port=0, root=root, state_file=custom_sf)
            port = daemon.start()
            try:
                p = subprocess.run(
                    [
                        sys.executable,
                        str(deliver_daemon.SCRIPTS_DIR / "deliver_gate.py"),
                        "check",
                        str(root),
                        "--daemon-port",
                        str(port),
                        "--profile",
                        "standard",
                        "--format",
                        "json",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=30,
                )
                self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
                data = json.loads(p.stdout)
                self.assertEqual(data.get("status"), "PASS", data)
                self.assertNotIn("error", data)
            finally:
                daemon.stop()

    def test_init_refresh_preserves_existing_baseline_findings(self) -> None:
        import json
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "app.py").write_text(
                'import requests\ndef fetch():\n    return requests.get("https://example.com")\n',
                encoding="utf-8",
            )
            dg = str(deliver_daemon.SCRIPTS_DIR / "deliver_gate.py")
            p1 = subprocess.run(
                [sys.executable, dg, "init", "--host", "claude", "--local", str(root)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr + p1.stdout)
            (root / "bad2.py").write_text(
                "import subprocess\ndef run_cmd(c: str):\n    subprocess.run(c, shell=True)\n",
                encoding="utf-8",
            )
            p2 = subprocess.run(
                [sys.executable, dg, "init", "--refresh", str(root)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr + p2.stdout)
            p3 = subprocess.run(
                [
                    sys.executable,
                    dg,
                    "check",
                    str(root),
                    "--full-repo",
                    "--profile",
                    "standard",
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr + p3.stdout)
            data = json.loads(p3.stdout)
            self.assertEqual(data.get("status"), "PASS", data)
            self.assertEqual(data.get("findings"), [])

    def test_corrupted_baseline_fails_closed_as_structured_json(self) -> None:
        import json
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "ok.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
            (root / ".dev-skills.json").write_text(
                '{"baseline": ".dev-skills-baseline.json"}', encoding="utf-8"
            )
            (root / ".dev-skills-baseline.json").write_text("{truncated", encoding="utf-8")
            p = subprocess.run(
                [
                    sys.executable,
                    str(deliver_daemon.SCRIPTS_DIR / "deliver_gate.py"),
                    "check",
                    str(root),
                    "--profile",
                    "standard",
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(p.returncode, 1)
            self.assertNotIn("Traceback", p.stderr)
            data = json.loads(p.stdout)
            self.assertEqual(data.get("status"), "FAIL")
            self.assertFalse(data.get("passed"))
            self.assertTrue(
                any("baseline" in str(x).lower() for x in data.get("failures", [])),
                data,
            )


if __name__ == "__main__":
    unittest.main()
