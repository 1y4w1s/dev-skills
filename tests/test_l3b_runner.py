from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_gate  # noqa: E402
import l3b_runner  # noqa: E402


class TestL3bRunner(unittest.TestCase):
    def test_pro_engine_adapters_pass_fail_and_missing_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("x = 1" + chr(10), encoding="utf-8")
            (base / "Dockerfile").write_text("FROM python:3.12-slim" + chr(10), encoding="utf-8")
            (base / "tsconfig.json").write_text("{}", encoding="utf-8")
            (base / "go.mod").write_text("module x" + chr(10), encoding="utf-8")
            (base / "Cargo.toml").write_text("[package]" + chr(10), encoding="utf-8")
            miss = l3b_runner.run_l3b(base, require_runtime=True, which_fn=lambda _b: None)
            self.assertEqual(miss["status"], "SKIPPED_MISSING_RUNTIME")
            self.assertFalse(miss["passed"])
            part_default = l3b_runner.run_l3b(base, require_runtime=False, which_fn=lambda _b: None)
            self.assertEqual(part_default["status"], "SKIPPED_MISSING_RUNTIME")
            self.assertFalse(part_default["passed"])
            part_allowed = l3b_runner.run_l3b(
                base, require_runtime=False, allow_skipped=True, which_fn=lambda _b: None
            )
            self.assertEqual(part_allowed["status"], "PARTIAL_PASS")
            self.assertTrue(part_allowed["passed"])
            ok = l3b_runner.run_l3b(
                base,
                which_fn=lambda b: b,
                runner_fn=lambda cmd, _cwd: subprocess.CompletedProcess(cmd, 0, "ok", ""),
            )
            self.assertEqual(ok["status"], "PASS")
            fail = l3b_runner.run_l3b(
                base,
                which_fn=lambda b: b,
                runner_fn=lambda cmd, _cwd: subprocess.CompletedProcess(cmd, 1, "", "DL3006"),
            )
            self.assertEqual(fail["status"], "FAIL")

    def test_sqlite_migration_upgrade_replay_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001_init.sql").write_text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);" + chr(10),
                encoding="utf-8",
            )
            (mig / "002_add_role.sql").write_text(
                "ALTER TABLE users ADD COLUMN role TEXT DEFAULT "
                + chr(39)
                + "user"
                + chr(39)
                + ";"
                + chr(10),
                encoding="utf-8",
            )
            res_ok = l3b_runner.probe_sqlite_migrations(base)
            self.assertEqual(res_ok.status, "PASS")
            (mig / "003_broken.sql").write_text(
                "ALTER TABLE missing_tbl ADD COLUMN x INT;" + chr(10),
                encoding="utf-8",
            )
            res_bad = l3b_runner.probe_sqlite_migrations(base)
            self.assertEqual(res_bad.status, "FAIL")
            rep_full = deliver_gate.run_deliver_gate(base, tier="full")
            self.assertFalse(rep_full["passed"])

    def test_readyz_http_fault_injection_probe(self) -> None:
        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                code = 503 if self.path == "/readyz-down" else 200
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps({"status": code}).encode("utf-8"))

            def log_message(self, *_args: object) -> None:
                return None

        srv = HTTPServer(("127.0.0.1", 0), _Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            port = srv.server_address[1]
            p_ok = l3b_runner.probe_http_endpoint(f"http://127.0.0.1:{port}/readyz", 200)
            self.assertEqual(p_ok.status, "PASS")
            p_503 = l3b_runner.probe_http_endpoint(f"http://127.0.0.1:{port}/readyz-down", 503)
            self.assertEqual(p_503.status, "PASS")
            p_fake = l3b_runner.probe_http_endpoint(f"http://127.0.0.1:{port}/readyz", 503)
            self.assertEqual(p_fake.status, "FAIL")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mutation_and_postgres_migration_adapters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("x = 1" + chr(10), encoding="utf-8")
            (base / "index.ts").write_text("export const x = 1;" + chr(10), encoding="utf-8")
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001_pg.sql").write_text(
                "CREATE TABLE t (id SERIAL PRIMARY KEY, payload JSONB);" + chr(10),
                encoding="utf-8",
            )
            miss_pg = l3b_runner.probe_postgres_migrations(base, pg_url="")
            self.assertEqual(miss_pg.status, "SKIPPED_MISSING_RUNTIME")
            miss_psql = l3b_runner.probe_postgres_migrations(
                base, pg_url="postgres://localhost/db", which_fn=lambda _b: None
            )
            self.assertEqual(miss_psql.status, "SKIPPED_MISSING_RUNTIME")
            ok_pg = l3b_runner.probe_postgres_migrations(
                base,
                pg_url="postgres://localhost/db",
                which_fn=lambda b: b,
                runner_fn=lambda cmd, _cwd: subprocess.CompletedProcess(cmd, 0, "CREATE TABLE", ""),
            )
            self.assertEqual(ok_pg.status, "PASS")
            bad_pg = l3b_runner.probe_postgres_migrations(
                base,
                pg_url="postgres://localhost/db",
                which_fn=lambda b: b,
                runner_fn=lambda cmd, _cwd: subprocess.CompletedProcess(cmd, 1, "", "syntax error"),
            )
            self.assertEqual(bad_pg.status, "FAIL")

            mut_miss = l3b_runner.run_l3b(
                base, mutation=True, require_runtime=True, which_fn=lambda _b: None
            )
            self.assertEqual(mut_miss["status"], "SKIPPED_MISSING_RUNTIME")
            engines = {r["engine"] for r in mut_miss["results"]}
            self.assertIn("mutmut", engines)
            self.assertIn("stryker", engines)
            self.assertIn("postgres_migration_replay", engines)

            mut_ok = l3b_runner.run_l3b(
                base,
                mutation=True,
                pg_url="postgres://localhost/db",
                which_fn=lambda b: b,
                runner_fn=lambda cmd, _cwd: subprocess.CompletedProcess(cmd, 0, "ok", ""),
            )
            self.assertEqual(mut_ok["status"], "PASS")


    def test_non_empty_upgrade_migration_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001_init.sql").write_text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT);\n",
                encoding="utf-8",
            )
            (mig / "002_bad_notnull.sql").write_text(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL;\n",
                encoding="utf-8",
            )
            bad = l3b_runner.probe_sqlite_migrations(base)
            self.assertEqual(bad.status, "FAIL")
            self.assertIn("default value", bad.detail.lower())

            (mig / "002_bad_notnull.sql").write_text(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'member';\n",
                encoding="utf-8",
            )
            ok = l3b_runner.probe_sqlite_migrations(base)
            self.assertEqual(ok.status, "PASS")
            self.assertIn("seeded upgrade row", ok.detail)

    def test_missing_rules_file_returns_skipped_missing_runtime(self) -> None:
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("x = 1\n", encoding="utf-8")
            orig_is_file = Path.is_file

            def _fake_is_file(self_p: Path) -> bool:
                if self_p.name == "semgrep.yml":
                    return False
                return orig_is_file(self_p)

            with patch.object(Path, "is_file", _fake_is_file):
                rep = l3b_runner.run_l3b(base, require_runtime=True, which_fn=lambda b: b)
            self.assertEqual(rep["status"], "SKIPPED_MISSING_RUNTIME", rep)
            self.assertFalse(rep["passed"])

if __name__ == "__main__":
    unittest.main()
