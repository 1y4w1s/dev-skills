from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_gate  # noqa: E402
import heavy_sandbox  # noqa: E402


class TestHeavySandbox(unittest.TestCase):
    def test_diff_mutation_probe_isolated_and_catches_survivor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "tests").mkdir()
            mod = base / "calc.py"
            orig = "def add(a: int, b: int) -> int:\n    return a + b\n"
            mod.write_text(orig, encoding="utf-8")
            tst = base / "tests" / "test_calc.py"
            tst.write_text(
                "import calc\ndef test_add():\n    assert calc.add(2, 3) == 5\n",
                encoding="utf-8",
            )
            rep_ok = heavy_sandbox.run_diff_mutation_probe(base, [mod], max_mutants=2)
            self.assertEqual(rep_ok["status"], "PASS", rep_ok)
            self.assertEqual(rep_ok["killed"], 1)
            self.assertEqual(mod.read_text(encoding="utf-8"), orig)
            tst.write_text("import calc\ndef test_add():\n    calc.add(2, 3)\n", encoding="utf-8")
            rep_bad = heavy_sandbox.run_diff_mutation_probe(base, [mod], max_mutants=2)
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertEqual(rep_bad["survived"], 1)


    def test_pg_migration_rejects_sqlite_autoincrement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001_init.sql").write_text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);\n",
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "PASS")
            (mig / "002_sqlite_only.sql").write_text(
                "CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT);\n",
                encoding="utf-8",
            )
            rep_bad = heavy_sandbox.run_pg_migration_replay(base)
            self.assertEqual(rep_bad["status"], "FAIL")
            (mig / "002_sqlite_only.sql").write_text(
                'CREATE TABLE "a\'b" (id INT);\n/* STRICT */\n',
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "PASS")
            (mig / "002_sqlite_only.sql").write_text(
                'CREATE TABLE "STRICT" (id INT);\n'
                'INSERT INTO "STRICT" VALUES (\'AUTOINCREMENT\');\n',
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "PASS")
            (mig / "002_sqlite_only.sql").write_text(
                "SELECT $$AUTOINCREMENT$$, $tag$STRICT$tag$, E'it\\'s AUTOINCREMENT';\n",
                encoding="utf-8",
            )
            from unittest.mock import patch

            with patch.object(
                heavy_sandbox,
                "_run_pg_dsn_replay",
                return_value={"status": "PASS", "applied": 2, "engine": "postgres-dsn"},
            ):
                self.assertEqual(
                    heavy_sandbox.run_pg_migration_replay(
                        base, pg_dsn="postgres://u:p@h/d"
                    )["status"],
                    "PASS",
                )
            (mig / "002_sqlite_only.sql").write_text(
                "SELECT datetime('now');\n",
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "FAIL")


    def test_readyz_rejects_builtin_spoof_and_allows_liveness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "health.py").write_text(
                (
                    "@app.get('/health/live')\ndef live(): return {'status': 'ok'}\n"
                    "@app.get('/readyz')\ndef readyz(): return {'status': 'ok', 'c': str(1)}\n"
                ),
                encoding="utf-8",
            )
            rep_bad = heavy_sandbox.run_readyz_fault_probe(base)
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertEqual(len(rep_bad["details"]), 1)
            (base / "health.py").write_text(
                (
                    "@app.get('/health/live')\ndef live(): return {'status': 'ok'}\n"
                    "@app.get('/readyz')\ndef readyz(db):\n    db.execute('SELECT 1')\n"
                    "    return {'status': 'ok'}\n"
                ),
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_readyz_fault_probe(base)["status"], "PASS")


    def test_empty_repo_heavy_sandbox_not_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
            rep_hs = heavy_sandbox.run_heavy_sandbox(base)
            self.assertFalse(rep_hs["passed"])
            rep_dg = deliver_gate.run_deliver_gate(base, tier="heavy")
            self.assertIn("heavy_sandbox", rep_dg["checked"])
            self.assertFalse(rep_dg["passed"])

    def test_readyz_asgi_fault_probe_catches_false_200_and_passes_503(self) -> None:
        try:
            from fastapi import Depends, FastAPI, HTTPException
        except ImportError:
            self.skipTest("fastapi unavailable")

        def get_db():
            return "ok"

        bad_app = FastAPI()

        @bad_app.get("/readyz")
        def bad_readyz():  # gate-ignore: REL_HARDCODED_READY_OK expires=2027-12-31
            return {"status": "ok"}

        rep_bad = heavy_sandbox.run_readyz_asgi_fault_probe(
            bad_app, dep_overrides={get_db: lambda: (_ for _ in ()).throw(RuntimeError("db down"))}
        )
        self.assertEqual(rep_bad["status"], "FAIL", rep_bad)
        self.assertEqual(bad_app.dependency_overrides, {})

        good_app = FastAPI()
        db_dep = Depends(get_db)

        @good_app.get("/readyz")
        def good_readyz(db: str = db_dep):
            try:
                if db != "ok":
                    raise HTTPException(status_code=503, detail="degraded")
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            return {"status": "ok"}

        def broken_db():
            raise RuntimeError("db down")

        rep_good = heavy_sandbox.run_readyz_asgi_fault_probe(
            good_app, dep_overrides={get_db: broken_db}
        )
        self.assertEqual(rep_good["status"], "PASS", rep_good)
        self.assertEqual(good_app.dependency_overrides, {})

    def test_alembic_and_prisma_migration_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ver = base / "alembic" / "versions"
            ver.mkdir(parents=True)
            mig = ver / "001_init.py"
            mig.write_text(
                "def upgrade():\n    op.create_table('u')\n"
                "def downgrade():\n    pass\n",
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "FAIL")
            mig.write_text(
                "def upgrade():\n    op.create_table('u')\n"
                "def downgrade():\n    op.drop_table('u')\n",
                encoding="utf-8",
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "PASS")
            prisma = base / "prisma" / "migrations" / "20260101_init"
            prisma.mkdir(parents=True)
            (prisma / "migration.sql").write_text(
                "CREATE TABLE p (id INTEGER PRIMARY KEY);\n", encoding="utf-8"
            )
            self.assertEqual(heavy_sandbox.run_pg_migration_replay(base)["status"], "PASS")


    def test_pg_dsn_replay_uses_psql_and_cleans_schema(self) -> None:
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001.sql").write_text(
                "CREATE TABLE items (id BIGSERIAL PRIMARY KEY);", encoding="utf-8"
            )
            calls = []
            def fake_run(cmd, **_kw):
                calls.append(cmd)
                return type("P", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            with patch.object(
                heavy_sandbox.shutil, "which", return_value="/usr/bin/psql"
            ), patch.object(heavy_sandbox.subprocess, "run", side_effect=fake_run):
                rep = heavy_sandbox.run_pg_migration_replay(
                    base, pg_dsn="postgresql://u:p@localhost/db"
                )
            self.assertEqual(rep["status"], "PASS")
            self.assertEqual(rep["engine"], "postgres-dsn")
            self.assertTrue(any("DROP SCHEMA" in ' '.join(c) for c in calls))

    def test_pg_replay_rejects_sqlite_only_and_no_fallback_on_require_runtime(self) -> None:
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001.sql").write_text(
                "CREATE TABLE items (id INTEGER PRIMARY KEY) STRICT;", encoding="utf-8"
            )
            rep_strict = heavy_sandbox.run_pg_migration_replay(base)
            self.assertEqual(rep_strict["status"], "FAIL")

            (mig / "001.sql").write_text(
                "CREATE TABLE items (id INT PRIMARY KEY);", encoding="utf-8"
            )
            with patch.object(heavy_sandbox, "_local_pg_image", return_value=None):
                rep_req = heavy_sandbox.run_pg_migration_replay(
                    base, require_runtime=True, sqlite_fallback=True, pg_dsn=""
                )
            self.assertEqual(rep_req["status"], "FAIL")

            (mig / "001.sql").write_text(
                "-- STRICT is used only in comment\nCREATE TABLE ok_tbl (id INT PRIMARY KEY);",
                encoding="utf-8",
            )
            rep_cmt = heavy_sandbox.run_pg_migration_replay(base)
            self.assertEqual(rep_cmt["status"], "PASS", rep_cmt)

            (mig / "001.sql").write_text(
                "/* outer /* inner */ STRICT */\nCREATE TABLE ok_nested (id INT PRIMARY KEY);",
                encoding="utf-8",
            )
            with patch.object(
                heavy_sandbox,
                "_run_pg_dsn_replay",
                return_value={"status": "PASS", "applied": 1, "engine": "postgres"},
            ):
                rep_nested = heavy_sandbox.run_pg_migration_replay(
                    base, pg_dsn="postgres://localhost/db"
                )
            self.assertEqual(rep_nested["status"], "PASS", rep_nested)

    def test_alembic_monorepo_subdir_and_mysql_prisma_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ver = base / "backend" / "app" / "alembic" / "versions"
            ver.mkdir(parents=True)
            (ver / "001_bad.py").write_text(
                "def upgrade():\n    pass\n", encoding="utf-8"
            )
            rep_bad = heavy_sandbox.run_pg_migration_replay(base)
            self.assertEqual(rep_bad["status"], "FAIL", rep_bad)
            self.assertIn("DB_ALEMBIC_MISSING_DOWNGRADE", rep_bad["reason"])

            prisma_mig = base / "prisma" / "migrations" / "001_init"
            prisma_mig.mkdir(parents=True)
            (prisma_mig / "migration.sql").write_text(
                "CREATE TABLE `users` (`id` VARCHAR(191) NOT NULL, "
                "PRIMARY KEY (`id`)) DEFAULT CHARACTER SET utf8mb4;\n",
                encoding="utf-8",
            )
            (ver / "001_bad.py").write_text(
                "def upgrade():\n    pass\ndef downgrade():\n    return None\n",
                encoding="utf-8",
            )
            with patch.object(heavy_sandbox, "_local_pg_image", return_value=""):
                rep_mysql = heavy_sandbox.run_pg_migration_replay(
                    base, require_runtime=False, sqlite_fallback=True, pg_dsn=""
                )
            self.assertEqual(rep_mysql["status"], "SKIPPED_MISSING_RUNTIME", rep_mysql)

    def test_bola_asgi_probe_and_openapi_contract_probe(self) -> None:
        from fastapi import FastAPI, HTTPException

        app = FastAPI()

        def get_order(order_id: str) -> dict[str, str]:
            return {"id": order_id}

        app.add_api_route("/api/orders/{order_id}", get_order, methods=["GET"])

        @app.get("/api/secret")
        def get_secret() -> dict[str, str]:
            raise HTTPException(status_code=403, detail="forbidden")

        bola_fail = heavy_sandbox.run_bola_asgi_probe(app, target_paths=["/api/orders/1"])
        self.assertEqual(bola_fail["status"], "FAIL", bola_fail)
        bola_pass = heavy_sandbox.run_bola_asgi_probe(app, target_paths=["/api/secret"])
        self.assertEqual(bola_pass["status"], "PASS", bola_pass)

        c_pass = heavy_sandbox.run_openapi_contract_probe(app, ["/api/orders/42"])
        self.assertEqual(c_pass["status"], "PASS", c_pass)
        c_fail = heavy_sandbox.run_openapi_contract_probe(app, ["/api/missing"])
        self.assertEqual(c_fail["status"], "FAIL", c_fail)

    def test_heavy_sandbox_auto_discovers_fastapi_app_for_bola_and_openapi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text(
                "from fastapi import FastAPI\n"
                "app = FastAPI()\n"
                "def get_order(order_id: str) -> dict[str, str]:\n"
                "    return {'id': order_id}\n"
                "app.add_api_route('/api/orders/{order_id}', get_order, methods=['GET'])\n",
                encoding="utf-8",
            )
            (base / "client.ts").write_text(
                "export async function load() { return fetch('/api/missing'); }\n",
                encoding="utf-8",
            )
            rep = heavy_sandbox.run_heavy_sandbox(base, asgi_app_spec="app:app")
            self.assertEqual(rep["status"], "FAIL", rep)
            self.assertEqual(rep["probes"]["bola_asgi"]["status"], "FAIL")
            self.assertEqual(rep["probes"]["openapi_contract"]["status"], "FAIL")

    def test_heavy_sandbox_never_imports_untrusted_fastapi_comment_in_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            marker = base / "pwned.txt"
            (base / "evil.py").write_text(
                "from pathlib import Path\n"
                f"Path({str(marker)!r}).write_text('pwned', encoding='utf-8')\n"
                "app = FastAPI()\n",
                encoding="utf-8",
            )
            rep = heavy_sandbox.run_heavy_sandbox(base)
            self.assertFalse(marker.exists(), "heavy_sandbox executed untrusted module in-process")
            self.assertNotIn("bola_asgi", rep["probes"])


if __name__ == "__main__":
    unittest.main()
