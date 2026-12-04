from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import repo_index  # noqa: E402


class TestRepoIndex(unittest.TestCase):
    def test_indexes_symbols_authz_io_and_uses_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "auth.py").write_text(
                "def require_tenant(user_id: str) -> None:\n"
                "    if not user_id:\n"
                "        raise PermissionError('denied')\n",
                encoding="utf-8",
            )
            (base / "svc.py").write_text(
                "def load_rows(cur, sql: str):\n"
                "    return cur.execute(sql)\n",
                encoding="utf-8",
            )
            (base / "app.ts").write_text(
                "export function handleRoute(req: any) { return req; }\n",
                encoding="utf-8",
            )
            idx1 = repo_index.build_repo_index(base, use_cache=True)
            self.assertEqual(idx1.files_indexed, 3)
            self.assertEqual(idx1.cache_hits, 0)
            self.assertIn("require_tenant", idx1.authz_helpers)
            self.assertIn("load_rows", idx1.io_helpers)
            self.assertIn("handleRoute", idx1.all_symbols)
            idx2 = repo_index.build_repo_index(base, use_cache=True)
            self.assertEqual(idx2.cache_hits, 3)

    def test_dict_get_not_counted_as_io_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / 'util.py').write_text(
                "def read_cfg(d: dict) -> str:\n    return str(d.get('k', ''))\n",
                encoding='utf-8',
            )
            idx = repo_index.build_repo_index(base, use_cache=False)
            self.assertNotIn('read_cfg', idx.io_helpers)


if __name__ == "__main__":
    unittest.main()
