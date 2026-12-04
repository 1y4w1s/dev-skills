from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_gate  # noqa: E402
import heavy_sandbox  # noqa: E402


class TestHeavySandbox(unittest.TestCase):
    def test_diff_mutation_probe_kills_and_catches_survivor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "tests").mkdir()
            mod = base / "calc.py"
            mod.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
            tst = base / "tests" / "test_calc.py"
            tst.write_text(
                "import calc\ndef test_add():\n    assert calc.add(2, 3) == 5\n",
                encoding="utf-8",
            )
            rep_ok = heavy_sandbox.run_diff_mutation_probe(base, [mod], max_mutants=2)
            self.assertEqual(rep_ok["status"], "PASS", rep_ok)
            self.assertEqual(rep_ok["killed"], 1)
            tst.write_text("import calc\ndef test_add():\n    calc.add(2, 3)\n", encoding="utf-8")
            rep_bad = heavy_sandbox.run_diff_mutation_probe(base, [mod], max_mutants=2)
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertEqual(rep_bad["survived"], 1)

    def test_pg_migration_replay_sqlite_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mig = base / "migrations"
            mig.mkdir()
            (mig / "001_init.sql").write_text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);\n",
                encoding="utf-8",
            )
            rep_ok = heavy_sandbox.run_pg_migration_replay(base)
            self.assertEqual(rep_ok["status"], "PASS")
            (mig / "002_bad.sql").write_text("CREAT TABL broken;", encoding="utf-8")
            rep_bad = heavy_sandbox.run_pg_migration_replay(base)
            self.assertEqual(rep_bad["status"], "FAIL")

    def test_readyz_fault_probe_flags_static_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "health.py").write_text(
                "@app.get('/readyz')\ndef readyz():\n    return {'status': 'ok'}\n",
                encoding="utf-8",
            )
            rep_bad = heavy_sandbox.run_readyz_fault_probe(base)
            self.assertEqual(rep_bad["status"], "FAIL")
            (base / "health.py").write_text(
                "@app.get('/readyz')\n"
                "def readyz(db):\n    db.execute('SELECT 1')\n    return {'status': 'ok'}\n",
                encoding="utf-8",
            )
            rep_ok = heavy_sandbox.run_readyz_fault_probe(base)
            self.assertEqual(rep_ok["status"], "PASS")


    def test_deliver_gate_tier_heavy_runs_heavy_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
            rep = deliver_gate.run_deliver_gate(base, tier="heavy")
            self.assertIn("heavy_sandbox", rep["checked"])

if __name__ == "__main__":
    unittest.main()

