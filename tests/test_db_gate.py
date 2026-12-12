from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import db_gate  # noqa: E402


class TestDbGate(unittest.TestCase):
    def test_detects_all_seven_sql_rules(self) -> None:
        bad_sql = chr(10).join(
            [
                "CREATE TABLE payments (id BIGINT PRIMARY KEY, total_amount FLOAT)" + chr(59),
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL" + chr(59),
                "CREATE INDEX idx_users_role ON users (role)" + chr(59),
                "DROP TABLE legacy_audit" + chr(59),
                "DELETE FROM sessions" + chr(59),
                "SELECT * FROM users" + chr(59),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.sql"
            p.write_text(bad_sql, encoding="utf-8")
            rep = db_gate.check_path_report(p, lang="en")
            self.assertEqual(rep.status, "FAIL")
            expected = set(db_gate.DB_RULE_IDS) - {
                "DB_DECODE_ERROR",
                "DB_UNSAFE_RLS_OR_DROP_ALL",
                "DB_GLOBAL_IDEMPOTENCY_KEY",
                "DB_MIGRATION_PARAM_QUERY",
                "DB_NULLABLE_UNIQUE",
            }
            self.assertEqual({f.rule_id for f in rep.findings}, expected)

    def test_clean_migration_and_sqlite_exemptions(self) -> None:
        sq = chr(39)
        good_pg = chr(10).join(
            [
                "-- safe migration",
                "SET LOCAL lock_timeout = " + sq + "2s" + sq + chr(59),
                "CREATE TABLE orders (id BIGINT PRIMARY KEY, total_cents BIGINT)" + chr(59),
                "CREATE INDEX idx_orders_id ON orders (id)" + chr(59),
                "ALTER TABLE orders ADD COLUMN status TEXT NOT NULL DEFAULT "
                + sq
                + "open"
                + sq
                + chr(59),
                "CREATE INDEX CONCURRENTLY idx_orders_status ON orders (status)" + chr(59),
                "SELECT id, status FROM orders WHERE EXISTS (SELECT * FROM users)" + chr(59),
            ]
        )
        good_sqlite = chr(10).join(
            [
                "PRAGMA journal_mode = WAL" + chr(59),
                "ALTER TABLE items ADD COLUMN tag TEXT DEFAULT " + sq + "x" + sq + chr(59),
                "CREATE INDEX idx_items_tag ON items (tag)" + chr(59),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "001_pg.sql").write_text(good_pg, encoding="utf-8")
            (root / "002_sqlite.sql").write_text(good_sqlite, encoding="utf-8")
            rep = db_gate.check_path_report(root, lang="zh-CN")
            self.assertEqual(rep.status, "PASS", rep)

    def test_write_baseline_fail_closed_and_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            txt = base / "empty.txt"
            txt.write_text("hi", encoding="utf-8")
            self.assertEqual(
                db_gate.main(["check", str(txt), "--write-baseline", str(base / "bl.json")]),
                1,
            )
            gbk = base / "bad_enc.sql"
            gbk.write_bytes("SELECT 1".encode("utf-16"))
            rep = db_gate.check_path_report(gbk, lang="en")
            self.assertEqual(rep.status, "UNKNOWN")
            self.assertEqual(rep.unknowns[0].code, "DB_DECODE_ERROR")
        self.assertEqual(db_gate.main(["self-test"]), 0)

    def test_pg_version_aware_rewrite_and_lock_modeling(self) -> None:
        lock_non_conc = db_gate.classify_ddl_lock("CREATE INDEX idx_a ON t (a)")
        self.assertEqual(lock_non_conc["lock_mode"], "SHARE")
        self.assertTrue(lock_non_conc["blocks_writes"])
        self.assertFalse(lock_non_conc["blocks_reads"])

        lock_conc = db_gate.classify_ddl_lock("CREATE INDEX CONCURRENTLY idx_a ON t (a)")
        self.assertEqual(lock_conc["lock_mode"], "SHARE UPDATE EXCLUSIVE")
        self.assertFalse(lock_conc["blocks_writes"])

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            const_sql = base / "const_default.sql"
            const_sql.write_text(
                "SET LOCAL lock_timeout = '2s';\n"
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'member';\n",
                encoding="utf-8",
            )
            rep_pg15 = db_gate.check_path_report(const_sql, lang="en", pg_version=15)
            self.assertEqual(rep_pg15.warnings, [])
            rep_pg10 = db_gate.check_path_report(const_sql, lang="en", pg_version=10)
            self.assertEqual(len(rep_pg10.warnings), 1)
            self.assertEqual(rep_pg10.warnings[0].rule_id, "DB_DDL_TABLE_REWRITE")

            vol_sql = base / "volatile_default.sql"
            vol_sql.write_text(
                "SET LOCAL lock_timeout = '2s';\n"
                "ALTER TABLE users ADD COLUMN tok UUID NOT NULL DEFAULT gen_random_uuid();\n",
                encoding="utf-8",
            )
            rep_vol = db_gate.check_path_report(vol_sql, lang="en", pg_version=15)
            self.assertEqual(len(rep_vol.warnings), 1)
            self.assertEqual(rep_vol.warnings[0].rule_id, "DB_DDL_TABLE_REWRITE")

    def test_money_col_word_boundary_no_substring_fp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "003_boundary.sql"
            p.write_text(
                "CREATE TABLE s (feedback FLOAT, coffee_ratio REAL, costume_id DOUBLE)"
                + chr(59)
                + chr(10),
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(p, lang="en").status, "PASS")

    def test_unsafe_rls_and_non_test_drop_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad_sql = base / "004_rls.sql"
            bad_sql.write_text(
                "CREATE TABLE users (id BIGINT PRIMARY KEY, email TEXT)" + chr(59) + "\n"
                "ALTER TABLE posts ENABLE ROW LEVEL SECURITY" + chr(59) + "\n"
                "CREATE POLICY allow_all ON posts USING (true)" + chr(59) + "\n",
                encoding="utf-8",
            )
            rep_sql = db_gate.check_path_report(bad_sql, lang="en")
            self.assertEqual(rep_sql.status, "FAIL")
            rls_findings = [f for f in rep_sql.findings if f.rule_id == "DB_UNSAFE_RLS_OR_DROP_ALL"]
            self.assertEqual(len(rls_findings), 2)

            app_py = base / "app.py"
            app_py.write_text("Base.metadata.drop_all(engine)\n", encoding="utf-8")
            rep_py = db_gate.check_path_report(app_py, lang="en")
            self.assertEqual(rep_py.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_py.findings], ["DB_UNSAFE_RLS_OR_DROP_ALL"])

            tests_dir = base / "tests"
            tests_dir.mkdir()
            conftest = tests_dir / "conftest.py"
            conftest.write_text("Base.metadata.drop_all(engine)\n", encoding="utf-8")
            self.assertEqual(db_gate.check_path_report(conftest, lang="en").status, "PASS")

    def test_mysql_and_sqlite_create_index_without_concurrently_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            mysql_dir = base / "migration" / "mysql"
            sqlite_dir = base / "migration" / "sqlite"
            mysql_dir.mkdir(parents=True)
            sqlite_dir.mkdir(parents=True)
            (mysql_dir / "01_idx.sql").write_text(
                "CREATE INDEX idx_memo_creator ON memo (creator_id);\n", encoding="utf-8"
            )
            (sqlite_dir / "01_idx.sql").write_text(
                "CREATE INDEX idx_memo_creator ON memo (creator_id);\n", encoding="utf-8"
            )
            self.assertEqual(db_gate.check_path_report(base, lang="en").status, "PASS")

    def test_migration_param_query_catches_mixed_ddl_and_allows_pg_cast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "001_orders.sql"
            bad.write_text(
                "CREATE TABLE orders (id BIGINT PRIMARY KEY, user_id BIGINT NOT NULL);\n"
                "SELECT id FROM orders WHERE user_id = :user_id;\n",
                encoding="utf-8",
            )
            rep_bad = db_gate.check_path_report(bad, lang="en")
            self.assertEqual(rep_bad.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_bad.findings], ["DB_MIGRATION_PARAM_QUERY"])

            clean = Path(tmp) / "002_orders.sql"
            clean.write_text(
                "CREATE TABLE orders (id BIGINT PRIMARY KEY, "
                "created_at TIMESTAMPTZ DEFAULT now()::timestamptz);\n"
                "SELECT id, '2026-01-01T12:00:00' FROM orders;\n",
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(clean, lang="en").status, "PASS")

    def test_rls_on_newly_created_table_exempt_from_lock_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            new_rls = Path(tmp) / "003_rls_new.sql"
            new_rls.write_text(
                "CREATE TABLE accounts (id BIGINT PRIMARY KEY, owner_id BIGINT NOT NULL);\n"
                "ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;\n",
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(new_rls, lang="en").status, "PASS")

            old_rls = Path(tmp) / "004_rls_existing.sql"
            old_rls.write_text(
                "ALTER TABLE existing_accounts ENABLE ROW LEVEL SECURITY;\n",
                encoding="utf-8",
            )
            rep_old = db_gate.check_path_report(old_rls, lang="en")
            self.assertEqual(rep_old.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_old.findings], ["DB_DDL_MISSING_LOCK_TIMEOUT"])

    def test_postgres_view_requires_security_invoker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            non_rls_view = base / "001_non_rls_view.sql"
            non_rls_view.write_text(
                "CREATE OR REPLACE VIEW public.order_totals AS "
                "SELECT id, total_cents FROM orders;\n",
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(non_rls_view, lang="en").status, "PASS")

            bad_rls_view = base / "002_bad_rls_view.sql"
            bad_rls_view.write_text(
                "CREATE TABLE docs (id BIGINT PRIMARY KEY, owner_id BIGINT NOT NULL);\n"
                "ALTER TABLE docs ENABLE ROW LEVEL SECURITY;\n"
                "CREATE OR REPLACE VIEW public.my_docs AS SELECT id FROM docs;\n",
                encoding="utf-8",
            )
            rep_bad = db_gate.check_path_report(bad_rls_view, lang="en")
            self.assertEqual(rep_bad.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_bad.findings], ["DB_UNSAFE_RLS_OR_DROP_ALL"])

            good_with_view = base / "003_good_with_view.sql"
            good_with_view.write_text(
                "CREATE TABLE docs (id BIGINT PRIMARY KEY, owner_id BIGINT NOT NULL);\n"
                "ALTER TABLE docs ENABLE ROW LEVEL SECURITY;\n"
                "CREATE OR REPLACE VIEW public.my_docs "
                "WITH (security_invoker = true) AS SELECT id FROM docs;\n",
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(good_with_view, lang="en").status, "PASS")

            good_alter_view = base / "004_good_alter_view.sql"
            good_alter_view.write_text(
                "CREATE TABLE docs (id BIGINT PRIMARY KEY, owner_id BIGINT NOT NULL);\n"
                "ALTER TABLE docs ENABLE ROW LEVEL SECURITY;\n"
                "CREATE VIEW public.my_docs AS SELECT id FROM docs;\n"
                "ALTER VIEW public.my_docs SET (security_invoker = true);\n",
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(good_alter_view, lang="en").status, "PASS")

    def test_postgres_nullable_unique_constraint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad_inline = base / "001_bad_inline.sql"
            bad_inline.write_text(
                "CREATE TABLE invites (id BIGINT PRIMARY KEY, token TEXT UNIQUE);\n",
                encoding="utf-8",
            )
            rep_inline = db_gate.check_path_report(bad_inline, lang="en")
            self.assertEqual(rep_inline.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_inline.findings], ["DB_NULLABLE_UNIQUE"])

            bad_comp = base / "002_bad_composite.sql"
            bad_comp.write_text(
                "CREATE TABLE memberships (\n"
                "  id BIGINT PRIMARY KEY,\n"
                "  tenant_id BIGINT NOT NULL,\n"
                "  external_id TEXT,\n"
                "  UNIQUE (tenant_id, external_id)\n"
                ");\n",
                encoding="utf-8",
            )
            rep_comp = db_gate.check_path_report(bad_comp, lang="en")
            self.assertEqual(rep_comp.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_comp.findings], ["DB_NULLABLE_UNIQUE"])

            good_pg15 = base / "003_good_pg15.sql"
            good_pg15.write_text(
                "CREATE TABLE invites (\n"
                "  id BIGINT PRIMARY KEY,\n"
                "  token TEXT UNIQUE NULLS NOT DISTINCT,\n"
                "  code TEXT NOT NULL UNIQUE,\n"
                "  external_id TEXT,\n"
                "  UNIQUE NULLS NOT DISTINCT (code, external_id)\n"
                ");\n"
                "CREATE UNIQUE INDEX idx_invites_ext "
                "ON invites (external_id) WHERE external_id IS NOT NULL;\n",
                encoding="utf-8",
            )
            self.assertEqual(db_gate.check_path_report(good_pg15, lang="en").status, "PASS")


if __name__ == "__main__":
    unittest.main()
