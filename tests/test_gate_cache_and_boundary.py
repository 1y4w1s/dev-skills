from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import be_gate  # noqa: E402
import deliver_guards  # noqa: E402
import gate_common  # noqa: E402
import sec_gate  # noqa: E402
import test_gate  # noqa: E402
import ui_gate  # noqa: E402


class TestGateResultCacheAndBoundary(unittest.TestCase):
    def test_be_gate_cache_hit_and_cross_file_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_py = base / "repo.py"
            svc_py = base / "svc.py"
            repo_py.write_text(
                "def fetch_item(item_id: int) -> int:\n"
                "    return item_id + 1\n",
                encoding="utf-8",
            )
            svc_py.write_text(
                "from repo import fetch_item\n"
                "def run(items: list[int]) -> list[int]:\n"
                "    out = []\n"
                "    for x in items:\n"
                "        out.append(fetch_item(x))\n"
                "    return out\n",
                encoding="utf-8",
            )

            # Cold scan: fetch_item is pure -> PASS
            rep1 = be_gate.check_path_report(base, lang="en")
            self.assertEqual(rep1.status, "PASS", rep1.findings)

            # Warm scan: should hit cache and skip _scan_backend_worker
            with mock.patch.object(
                be_gate, "_scan_backend_worker", wraps=be_gate._scan_backend_worker
            ) as spy:
                rep2 = be_gate.check_path_report(base, lang="en")
                self.assertEqual(rep2.status, "PASS", rep2.findings)
                self.assertEqual(spy.call_count, 0)

            # Cross-file helper change: repo.py becomes an I/O helper without touching svc.py!
            repo_py.write_text(
                "import requests\n"
                "def fetch_item(item_id: int):\n"
                "    return requests.get(f'https://example.com/{item_id}', timeout=5)\n",
                encoding="utf-8",
            )
            st = repo_py.stat()
            os.utime(repo_py, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

            rep3 = be_gate.check_path_report(base, lang="en")
            rules3 = {f.rule_id for f in rep3.findings}
            self.assertIn("BE_N_PLUS_ONE_LOOP_IO", rules3, rep3.findings)

    def test_sec_gate_cache_hit_and_cross_file_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            auth_py = base / "auth.py"
            api_py = base / "api.py"
            auth_py.write_text(
                "def ensure_owner(user, owner_id):\n"
                "    if user.id != owner_id:\n"
                "        raise PermissionError('forbidden')\n",
                encoding="utf-8",
            )
            api_py.write_text(
                "from fastapi import APIRouter\n"
                "from auth import ensure_owner\n"
                "router = APIRouter()\n"
                "@router.delete('/orders/{order_id}')\n"
                "def delete_order(order_id: int, user, db):\n"
                "    ensure_owner(user, order_id)\n"
                "    db.execute('DELETE FROM orders WHERE id = ?', (order_id,))\n",
                encoding="utf-8",
            )

            # Cold scan: ensure_owner is recognized as cross-file authz helper
            rep1 = sec_gate.check_path_report(base, lang="en")
            self.assertEqual(rep1.status, "PASS", rep1.findings)

            # Warm scan: should hit cache and skip _scan_python
            with mock.patch.object(sec_gate, "_scan_python", wraps=sec_gate._scan_python) as spy:
                rep2 = sec_gate.check_path_report(base, lang="en")
                self.assertEqual(rep2.status, "PASS", rep2.findings)
                self.assertEqual(spy.call_count, 0)

            # Single-file edit: add unsafe eval -> cache must miss and flag
            api_py.write_text(
                "def bad(x: str):\n"
                "    return eval(x)\n",
                encoding="utf-8",
            )
            st = api_py.stat()
            os.utime(api_py, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

            rep3 = sec_gate.check_path_report(base, lang="en")
            rules3 = {f.rule_id for f in rep3.findings}
            self.assertIn("SEC_APP_UNSAFE_DESER_OR_EVAL", rules3, rep3.findings)

            # DEV_SKILLS_NO_CACHE=1 must bypass cache cleanly
            with (
                mock.patch.dict(os.environ, {"DEV_SKILLS_NO_CACHE": "1"}),
                mock.patch.object(sec_gate, "_scan_python", wraps=sec_gate._scan_python) as spy,
            ):
                rep4 = sec_gate.check_path_report(base, lang="en")
                self.assertIn(
                    "SEC_APP_UNSAFE_DESER_OR_EVAL",
                    {f.rule_id for f in rep4.findings},
                )
                self.assertGreaterEqual(spy.call_count, 2)

    def test_sec_gate_dockerfile_not_stale_when_dockerignore_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            df = base / "Dockerfile"
            digest = "a" * 64
            df.write_text(
                f"FROM python:3.12-slim@sha256:{digest}\nCOPY . /app\n",
                encoding="utf-8",
            )
            rep1 = sec_gate.check_path_report(base, lang="en")
            self.assertIn(
                "SEC_DOCKER_COPY_NO_IGNORE",
                {f.rule_id for f in rep1.findings},
                rep1.findings,
            )
            (base / ".dockerignore").write_text(".git\n.env\n", encoding="utf-8")
            rep2 = sec_gate.check_path_report(base, lang="en")
            self.assertNotIn(
                "SEC_DOCKER_COPY_NO_IGNORE",
                {f.rule_id for f in rep2.findings},
                rep2.findings,
            )

    def test_gate_result_cache_preserves_trace_steps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            f_path = base / "a.py"
            f_path.write_text("x = 1\n", encoding="utf-8")
            cache = gate_common.GateResultCache("test_gate", base, "fp123", enabled=True)
            step = gate_common.TraceStep("sink", "a.py", 1, "eval", "direct")
            finding = sec_gate.Finding("R1", "error", "a.py", 1, "msg", "det", (step,))
            cache.put("a.py", f_path, "ctx1", [finding], [])
            cache.save()

            cache2 = gate_common.GateResultCache("test_gate", base, "fp123", enabled=True)
            hit = cache2.get("a.py", f_path, "ctx1", sec_gate.Finding, sec_gate.UnknownItem)
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(len(hit[0]), 1)
            self.assertEqual(hit[0][0].trace, (step,))

    def test_stable_context_digest_handles_posix_surrogate_paths(self) -> None:
        dig = gate_common.stable_context_digest(["en", "caf\udce9"])
        self.assertEqual(len(dig), 16)

    def test_ui_gate_and_test_gate_cache_hit_and_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            css = base / "app.css"
            css.write_text(".box { transition: all 0.2s; }\n", encoding="utf-8")
            rep1 = ui_gate.check_path_report(base, lang="en")
            self.assertEqual(rep1.status, "FAIL", rep1.findings)
            with mock.patch.object(
                ui_gate, "_check_file_full", wraps=ui_gate._check_file_full
            ) as spy:
                rep2 = ui_gate.check_path_report(base, lang="en")
                self.assertEqual(rep2.findings, rep1.findings)
                self.assertEqual(spy.call_count, 0)

            test_py = base / "test_demo.py"
            test_py.write_text("def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8")
            trep1 = test_gate.check_path_report(base, lang="en")
            self.assertEqual(trep1.status, "PASS", trep1.findings)
            with mock.patch.object(
                test_gate, "_scan_py_test", wraps=test_gate._scan_py_test
            ) as tspy:
                trep2 = test_gate.check_path_report(base, lang="en")
                self.assertEqual(trep2.status, "PASS")
                self.assertEqual(tspy.call_count, 0)

            test_py.write_text("def test_bad():\n    assert True\n", encoding="utf-8")
            st = test_py.stat()
            os.utime(test_py, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            trep3 = test_gate.check_path_report(base, lang="en")
            self.assertEqual(trep3.status, "FAIL", trep3.findings)

    def test_vibecheck_rule_aliases_cover_all_overlapping_rules(self) -> None:
        expected_keys = {
            "VC_ENV_NOT_IGNORED",
            "VC_CREDENTIAL_FILE_NOT_IGNORED",
            "VC_CLIENT_SECRET_EXPOSURE",
            "VC_UNSAFE_YAML_LOAD",
            "VC_WILDCARD_CORS_CREDENTIALS",
            "VC_GHA_BROAD_PERMISSIONS",
            "VC_UNSAFE_RLS",
            "VC_DB_PROD_TRAP",
            "VC_ERROR_LEAK",
            "VC_DEPLOY_BLINDSPOT",
        }
        actual_keys = set(deliver_guards._VIBECHECK_RULE_ALIASES.keys())
        self.assertTrue(
            expected_keys.issubset(actual_keys),
            f"Missing aliases: {expected_keys - actual_keys}",
        )
        self.assertIn(
            "SEC_APP_UNSAFE_DESER_OR_EVAL",
            deliver_guards._VIBECHECK_RULE_ALIASES["VC_UNSAFE_YAML_LOAD"],
        )
        self.assertIn(
            "SEC_APP_CRYPTO_JWT_CORS",
            deliver_guards._VIBECHECK_RULE_ALIASES["VC_WILDCARD_CORS_CREDENTIALS"],
        )
        self.assertIn(
            "SEC_GHA_BROAD_PERMISSIONS",
            deliver_guards._VIBECHECK_RULE_ALIASES["VC_GHA_BROAD_PERMISSIONS"],
        )


if __name__ == "__main__":
    unittest.main()
