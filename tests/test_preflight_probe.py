from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import preflight_probe  # noqa: E402


class _StubHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/auth-fail":
            if self.headers.get("Authorization") == "Bearer ok":
                self.send_response(200)
                self.end_headers()
                return
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/login")
            self.end_headers()
            return
        if self.path == "/missing":
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


class TestPreflightProbe(unittest.TestCase):
    def test_2xx_302_404_401_and_headers(self) -> None:
        server = HTTPServer(("127.0.0.1", 0), _StubHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            self.assertEqual(preflight_probe.main(["--url", f"{base}/health"]), 0)
            self.assertEqual(preflight_probe.main(["--url", f"{base}/auth-fail"]), 2)
            self.assertEqual(
                preflight_probe.main(
                    ["--url", f"{base}/auth-fail", "-H", "Authorization: Bearer ok"]
                ),
                0,
            )
            self.assertEqual(preflight_probe.main(["--url", f"{base}/redirect"]), 2)
            self.assertEqual(
                preflight_probe.main(
                    ["--url", f"{base}/redirect", "--follow-to", "/login"]
                ),
                0,
            )
            self.assertEqual(preflight_probe.main(["--url", f"{base}/missing"]), 2)
            self.assertEqual(
                preflight_probe.main(
                    ["--url", f"{base}/missing", "--expect-status", "404"]
                ),
                0,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_timeout_validation_and_ipv6_parsing(self) -> None:
        with self.assertRaises(SystemExit) as cm1:
            preflight_probe.main(["--timeout", "-1"])
        self.assertEqual(cm1.exception.code, 2)
        with self.assertRaises(SystemExit) as cm2:
            preflight_probe.main(["--timeout", "nan"])
        self.assertEqual(cm2.exception.code, 2)
        self.assertEqual(preflight_probe._split_host_port("[::1]:3000"), ("::1", "3000"))

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            closed_port = sock.getsockname()[1]
        self.assertEqual(
            preflight_probe.main(["--port", f"127.0.0.1:{closed_port}", "--timeout", "0.5"]),
            2,
        )

    def test_subdir_cjk_dirty_and_strict_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
            sub = repo / "src"
            sub.mkdir()
            cjk_name = chr(27979) + chr(35797) + ".txt"
            (sub / cjk_name).write_text("other-session\n", encoding="utf-8")
            self.assertEqual(preflight_probe.main(["--root", str(sub), "--strict-dirty"]), 3)
            self.assertEqual(
                preflight_probe.main(
                    ["--root", str(sub), "--strict-dirty", "--allow-dirty", "src/*.txt"]
                ),
                0,
            )
            rep = preflight_probe.run_preflight(sub)
            self.assertTrue(rep["git_repo"])
            self.assertEqual(rep["dirty_count"], 1)
            self.assertIn(cjk_name, rep["dirty_files"][0])


if __name__ == "__main__":
    unittest.main()
