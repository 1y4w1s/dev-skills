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

    def test_js_ts_cross_file_authz_and_io_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "auth.ts").write_text(
                "export function ensureOwner(actorId: string, ownerId: string) {\n"
                "  if (actorId !== ownerId) throw new Error('403 Forbidden');\n}\n",
                encoding="utf-8",
            )
            (base / "repo.ts").write_text(
                "export async function loadRow(db: any, id: string) {\n"
                "  return await db.query('SELECT 1', [id]);\n}\n",
                encoding="utf-8",
            )
            (base / "svc.ts").write_text(
                "import { ensureOwner } from './auth';\n"
                "import { loadRow } from './repo';\n"
                "export async function run(db: any, actorId: string, id: string) {\n"
                "  ensureOwner(actorId, id);\n"
                "  return await loadRow(db, id);\n}\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(base, use_cache=False)
            self.assertIn("auth.ensureOwner", idx.authz_helpers_fqn)
            self.assertIn("svc.run", idx.authz_helpers_fqn)
            self.assertIn("repo.loadRow", idx.io_helpers_fqn)
            self.assertIn("svc.run", idx.io_helpers_fqn)

    def test_relative_import_fqn_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "pkg"
            pkg.mkdir()
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "checks.py").write_text(
                "def verify_owner(actor_id: str) -> None:\n"
                "    if not actor_id:\n"
                "        raise PermissionError('denied')\n",
                encoding="utf-8",
            )
            (pkg / "routes.py").write_text(
                "from .checks import verify_owner\n"
                "def handler(actor_id: str) -> None:\n"
                "    verify_owner(actor_id)\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(Path(tmp), use_cache=False)
            self.assertIn("pkg.checks.verify_owner", idx.authz_helpers_fqn)
            self.assertIn("pkg.routes.handler", idx.authz_helpers_fqn)

    def test_existence_check_404_not_classified_as_authz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "checks.py").write_text(
                "def check_user_exists(user_id: int) -> None:\n"
                "    if user_id <= 0:\n"
                "        raise HTTPException(status_code=404, detail='User not found')\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(base, use_cache=False)
            self.assertNotIn("checks.check_user_exists", idx.authz_helpers_fqn)

    def test_prune_stale_cache_files_removes_only_expired(self) -> None:
        import os
        import time
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp)
            old_fp = cdir / "dev_skills_idx_old123.json"
            new_fp = cdir / "dev_skills_idx_new456.json"
            other_fp = cdir / "unrelated.json"
            old_fp.write_text("{}", encoding="utf-8")
            new_fp.write_text("{}", encoding="utf-8")
            other_fp.write_text("{}", encoding="utf-8")
            past = time.time() - 120.0
            os.utime(old_fp, (past, past))
            os.utime(other_fp, (past, past))
            removed = repo_index.prune_stale_cache_files(cdir, ttl_seconds=60.0)
            self.assertEqual(removed, 1)
            self.assertFalse(old_fp.exists())
            self.assertTrue(new_fp.exists())
            self.assertTrue(other_fp.exists())

    def test_go_and_rust_indexing_and_propagation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "auth.go").write_text(
                "package main\n"
                "import \"net/http\"\n"
                "type Handler struct{}\n"
                "func verifyOwner(actor_id string) int {\n"
                "    if actor_id == \"\" { return http.StatusForbidden }\n"
                "    return 200\n"
                "}\n"
                "func handleReq(actor_id string) int {\n"
                "    return verifyOwner(actor_id)\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "store.rs").write_text(
                "pub struct Repo;\n"
                "pub async fn fetch_row(pool: &Pool) {\n"
                "    sqlx::query(\"SELECT 1\").fetch_one(pool).await;\n"
                "}\n"
                "pub async fn run_service(pool: &Pool) {\n"
                "    fetch_row(pool).await;\n"
                "}\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(base, use_cache=False)
            self.assertIn("Handler", idx.all_symbols)
            self.assertIn("Repo", idx.all_symbols)
            self.assertIn("auth.verifyOwner", idx.authz_helpers_fqn)
            self.assertIn("auth.handleReq", idx.authz_helpers_fqn)
            self.assertIn("store.fetch_row", idx.io_helpers_fqn)
            self.assertIn("store.run_service", idx.io_helpers_fqn)

    def test_java_indexing_and_propagation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "AuthGuard.java").write_text(
                "public class AuthGuard {\n"
                "    public void verifyOwner(String actor_id) {\n"
                "        if (actor_id == null) { throw new AccessDeniedException(\"no\"); }\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "OrderRepo.java").write_text(
                "public class OrderRepo {\n"
                "    public void loadOrder(long id) { jdbcTemplate.queryForObject(\"S\", id); }\n"
                "    public void runBatch(long id) { loadOrder(id); }\n"
                "}\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(base, use_cache=False)
            self.assertIn("AuthGuard", idx.all_symbols)
            self.assertIn("AuthGuard.verifyOwner", idx.authz_helpers_fqn)
            self.assertIn("OrderRepo.loadOrder", idx.io_helpers_fqn)
            self.assertIn("OrderRepo.runBatch", idx.io_helpers_fqn)

    def test_polyglot_io_helpers_are_isolated_by_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "web.ts").write_text(
                "export function query(db: any, id: string) { return db.query('S', [id]); }\n",
                encoding="utf-8",
            )
            (base / "store.go").write_text(
                "package main\nfunc helper(x int) int { return x + 1 }\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(base, use_cache=False)
            self.assertIn("query", idx.io_helpers_for_lang("js_ts"))
            self.assertNotIn("query", idx.io_helpers_for_lang("go"))
            self.assertNotIn("query", idx.io_helpers_for_lang("python"))

    def test_same_module_name_across_languages_does_not_collide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "src"
            base.mkdir()
            (base / "util.py").write_text(
                "def fetch_all(cur):\n    return cur.execute('SELECT 1')\n",
                encoding="utf-8",
            )
            (base / "util.ts").write_text(
                "export function sendMail(x: string) { return fetch(x); }\n",
                encoding="utf-8",
            )
            idx = repo_index.build_repo_index(Path(tmp), use_cache=False)
            self.assertIn("src.util.fetch_all", idx.io_helpers_for_lang("python"))
            self.assertNotIn("src.util.fetch_all", idx.io_helpers_for_lang("js_ts"))
            self.assertIn("src.util.sendMail", idx.io_helpers_for_lang("js_ts"))
            self.assertNotIn("src.util.sendMail", idx.io_helpers_for_lang("python"))


if __name__ == "__main__":
    unittest.main()
