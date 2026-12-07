from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import be_gate  # noqa: E402
import db_gate  # noqa: E402
import verified_autofix  # noqa: E402


class TestVerifiedAutofix(unittest.TestCase):
    def test_applies_and_verifies_http_timeout_and_concurrent_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_f = root / "client.py"
            py_f.write_text(
                "import requests\n"
                "def fetch_ok(url: str) -> int:\n"
                "    return requests.get(url).status_code\n",
                encoding="utf-8",
            )
            sql_f = root / "idx.sql"
            sql_f.write_text(
                "CREATE INDEX idx_orders_user ON orders (user_id);\n",
                encoding="utf-8",
            )
            html_f = root / "link.html"
            html_f.write_text(
                '<a href="https://example.com" target="_blank">open</a>\n',
                encoding="utf-8",
            )

            res = verified_autofix.apply_verified_fixes(root)
            self.assertEqual(res["fixed_count"], 3, res)
            self.assertEqual(res["rolled_back"], [])

            self.assertEqual(be_gate.check_path_report(py_f, lang="en").findings, [])
            self.assertEqual(db_gate.check_path_report(sql_f, lang="en").findings, [])
            self.assertIn('rel="noopener noreferrer"', html_f.read_text(encoding="utf-8"))

    def test_dry_run_and_transaction_block_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_f = root / "client.py"
            orig_py = (
                "import requests\n"
                "def fetch_ok(url: str) -> int:\n"
                "    return requests.get(url).status_code\n"
            )
            py_f.write_text(orig_py, encoding="utf-8")
            sql_tx = root / "tx.sql"
            orig_tx = "BEGIN;\nCREATE INDEX idx_a ON orders (a);\nCOMMIT;\n"
            sql_tx.write_text(orig_tx, encoding="utf-8")

            res = verified_autofix.apply_verified_fixes(root, dry_run=True)
            self.assertEqual(res["fixed_files"], ["client.py"])
            self.assertEqual(py_f.read_text(encoding="utf-8"), orig_py)
            self.assertEqual(sql_tx.read_text(encoding="utf-8"), orig_tx)

    def test_rolls_back_when_post_fix_test_cmd_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_f = root / "client.py"
            orig_py = (
                "import requests\n"
                "def fetch_ok(url: str) -> int:\n"
                "    return requests.get(url).status_code\n"
            )
            py_f.write_text(orig_py, encoding="utf-8")
            res = verified_autofix.apply_verified_fixes(
                root, test_cmd=[sys.executable, "-c", "raise SystemExit(1)"]
            )
            self.assertFalse(res["test_verified"])
            self.assertEqual(res["fixed_count"], 0)
            self.assertEqual(py_f.read_text(encoding="utf-8"), orig_py)
            self.assertTrue(res["rolled_back"])


if __name__ == "__main__":
    unittest.main()
