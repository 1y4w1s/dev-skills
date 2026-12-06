from __future__ import annotations

import sqlite3
import sys
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import runtime_sql_probe  # noqa: E402


class TestRuntimeSqlProbe(unittest.TestCase):
    def _seed_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        conn.executemany(
            "INSERT INTO users (id, name) VALUES (?, ?)",
            [(i, f"u{i}") for i in range(1, 21)],
        )
        conn.commit()
        return conn

    def test_detects_n_plus_one_vs_batched_query(self) -> None:
        conn = self._seed_db()
        try:
            def load_n_plus_one(c: sqlite3.Connection, ids: Sequence[int]) -> list[Any]:
                out = []
                for uid in ids:
                    row = c.execute("SELECT id, name FROM users WHERE id = ?", (uid,)).fetchone()
                    out.append(row)
                return out

            def load_batched(c: sqlite3.Connection, ids: Sequence[int]) -> list[Any]:
                ph = ",".join("?" for _ in ids)
                sql = f"SELECT id, name FROM users WHERE id IN ({ph})"
                return c.execute(sql, tuple(ids)).fetchall()

            bad = runtime_sql_probe.detect_n_plus_one_sqlite(
                conn, load_n_plus_one, [1], list(range(1, 11))
            )
            self.assertTrue(bad["n_plus_one"], bad)
            self.assertEqual(bad["q_one"], 1)
            self.assertEqual(bad["q_many"], 10)

            good = runtime_sql_probe.detect_n_plus_one_sqlite(
                conn, load_batched, [1], list(range(1, 11))
            )
            self.assertFalse(good["n_plus_one"], good)
            self.assertEqual(good["q_one"], 1)
            self.assertEqual(good["q_many"], 1)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
