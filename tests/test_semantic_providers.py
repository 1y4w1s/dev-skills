from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gate_common  # noqa: E402
import semantic_providers  # noqa: E402


class TestSemanticProviders(unittest.TestCase):
    def test_policy_matrix_block_partial_skip_and_kill_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.go").write_text("package main\nfunc main() {}\n", encoding="utf-8")

            with patch.object(shutil, "which", return_value=None):
                rep_block = semantic_providers.run_semantic_providers(
                    root, {"semantic_providers": {"go_types": "block"}}
                )
                self.assertEqual(rep_block["status"], "FAIL")
                self.assertTrue(rep_block["failures"])

                rep_partial = semantic_providers.run_semantic_providers(
                    root, {"semantic_providers": {"go_types": "partial"}}
                )
                self.assertEqual(rep_partial["status"], "PARTIAL_PASS")
                self.assertEqual(
                    rep_partial["partial_engines"],
                    ["semantic:go_types:MISSING_RUNTIME"],
                )

                rep_skip = semantic_providers.run_semantic_providers(root, {})
                self.assertEqual(rep_skip["status"], "SKIPPED")

            with patch.dict(os.environ, {"DEV_SKILLS_NO_SEMANTIC": "1"}):
                rep_off = semantic_providers.run_semantic_providers(
                    root, {"semantic_providers": {"go_types": "block"}}, strict_semantic=True
                )
                self.assertEqual(rep_off["status"], "SKIPPED_DISABLED")

    def test_dedupe_finding_dicts_prefers_trace(self) -> None:
        raw = [
            {
                "gate": "sec_gate",
                "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                "file": "app.py",
                "line": 5,
                "detail": "SQL execute",
            },
            {
                "gate": "sec_gate",
                "rule_id": "SEC_APP_INJECTION_SQL_OR_CMD",
                "file": "app.py",
                "line": 5,
                "detail": "SQL execute",
                "trace": [{"role": "source", "file": "app.py", "line": 3, "symbol": "q"}],
            },
        ]
        deduped = gate_common.dedupe_finding_dicts(raw)
        self.assertEqual(len(deduped), 1)
        self.assertTrue(deduped[0].get("trace"))

    @unittest.skipUnless(shutil.which("go"), "go toolchain required")
    def test_go_types_provider_distinguishes_http_client_from_custom_struct(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "go.mod").write_text("module example.com/demo\n\ngo 1.21\n", encoding="utf-8")
            (root / "main.go").write_text(
                "package main\n"
                'import "net/http"\n'
                "type Client struct{ Name string }\n"
                "func main() {\n"
                '    _ = Client{Name: "custom"}\n'
                "    _ = &http.Client{}\n"
                "}\n",
                encoding="utf-8",
            )
            rep = semantic_providers.run_go_types_provider(root)
            self.assertEqual(rep["status"], "FAIL", rep)
            self.assertEqual(len(rep["findings"]), 1, rep["findings"])
            self.assertEqual(rep["findings"][0]["line"], 6)
            self.assertEqual(rep["findings"][0]["rule_id"], "BE_GO_HTTP_CLIENT_NO_TIMEOUT")

    def test_python_symtable_fallback_and_ts_missing_runtime_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "closure_sqli.py").write_text(
                "def outer(cur, uid: str):\n"
                "    sql_q = f'SELECT * FROM users WHERE id = {uid}'\n"
                "    def inner():\n"
                "        return cur.execute(sql_q)\n"
                "    return inner()\n",
                encoding="utf-8",
            )
            (root / "app.ts").write_text("export const x: number = 1;\n", encoding="utf-8")

            with patch.object(shutil, "which", return_value=None):
                rep = semantic_providers.run_all_semantic_providers(
                    root,
                    {
                        "semantic_providers": {
                            "py_semantic": "block",
                            "ts_compiler": "partial",
                        }
                    },
                )
            self.assertEqual(rep["status"], "FAIL", rep)
            self.assertEqual(len(rep["findings"]), 1, rep["findings"])
            roles = [st["role"] for st in rep["findings"][0]["trace"]]
            self.assertEqual(roles, ["source", "propagator", "sink"])
            self.assertEqual(rep["partial_engines"], ["semantic:ts_compiler:MISSING_RUNTIME"])

    def test_python_interprocedural_multi_hop_taint_across_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sink.py").write_text(
                "def run_query(cur, raw_q: str):\n"
                "    sql = 'SELECT * FROM items WHERE k = ' + raw_q\n"
                "    return cur.execute(sql)\n",
                encoding="utf-8",
            )
            (root / "service.py").write_text(
                "from sink import run_query\n"
                "def handle_item(cur, user_q: str):\n"
                "    cleaned = user_q.strip()\n"
                "    return run_query(cur, cleaned)\n",
                encoding="utf-8",
            )
            (root / "routes.py").write_text(
                "from service import handle_item\n"
                "@app.get('/items')\n"
                "def get_items(cur, q: str):\n"
                "    return handle_item(cur, q)\n",
                encoding="utf-8",
            )
            with patch.object(shutil, "which", return_value=None):
                rep = semantic_providers.run_py_semantic_provider(root)
            self.assertEqual(rep["status"], "FAIL", rep)
            self.assertTrue(
                any(
                    f["rule_id"] == "SEC_APP_INJECTION_SQL_OR_CMD"
                    and len(f.get("trace", [])) >= 3
                    for f in rep["findings"]
                ),
                rep["findings"],
            )


if __name__ == "__main__":
    unittest.main()
