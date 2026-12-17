from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import contract_gate  # noqa: E402


class TestContractGate(unittest.TestCase):
    def test_self_test_passes(self) -> None:
        self.assertEqual(contract_gate.run_self_test(), 0)

    def test_env_and_api_path_mismatch_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / ".env.example").write_text("PORT=8000\n", encoding="utf-8")
            (base / "api.py").write_text(
                "import os\n"
                "KEY = os.getenv('STRIPE_SECRET')\n"
                "@app.get('/api/orders/{order_id}')\n"
                "def get_order(order_id: int):\n"
                "    return {}\n",
                encoding="utf-8",
            )
            (base / "ui.ts").write_text(
                "export const load = () => fetch('/api/invoices/42');\n",
                encoding="utf-8",
            )
            rep = contract_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            self.assertEqual(
                {f.rule_id for f in rep.findings},
                {"CONTRACT_ENV_UNDECLARED", "CONTRACT_API_PATH_MISMATCH"},
            )

    def test_wrangler_and_matching_route_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / ".env.template").write_text("PORT=8000\n", encoding="utf-8")
            (base / "wrangler.toml").write_text("[vars]\nPUBLIC_URL = 'x'\n", encoding="utf-8")
            (base / "api.py").write_text(
                "import os\n"
                "URL = os.environ['PUBLIC_URL']\n"
                "@app.get('/api/orders/{order_id}')\n"
                "def get_order(order_id: int):\n"
                "    return {}\n",
                encoding="utf-8",
            )
            (base / "ui.ts").write_text(
                "export const load = () => fetch('/api/orders/:id?full=1');\n",
                encoding="utf-8",
            )
            rep = contract_gate.check_path_report(base, lang="zh-CN")
            self.assertEqual(rep.status, "PASS", rep.findings)


    def test_api_router_prefix_and_template_literal_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "routes.py").write_text(
                "router = APIRouter(prefix='/api/v1')\n"
                "@router.get('/items/{item_id}')\n"
                "def get_item(item_id: int):\n"
                "    return {}\n",
                encoding="utf-8",
            )
            (base / "client.ts").write_text(
                "export const load = (id: string) => fetch(`/api/v1/items/${id}`);\n",
                encoding="utf-8",
            )
            rep = contract_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "PASS", rep.findings)


    def test_arch_boundary_violation_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / ".dev-skills-arch.json").write_text(
                json.dumps({"forbid_imports": [{"from": "domain/", "to": "infra/"}]}),
                encoding="utf-8",
            )
            (base / "domain").mkdir()
            (base / "domain" / "svc.py").write_text("from infra.db import repo\n", encoding="utf-8")
            (base / "domain/view.ts").write_text(
                "import x from '../infra/client';\n", encoding="utf-8"
            )
            rep = contract_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            self.assertEqual(len(rep.findings), 2)
            self.assertEqual(
                [f.rule_id for f in rep.findings],
                ["CONTRACT_ARCH_BOUNDARY_VIOLATION"] * 2,
            )

    def test_skips_test_and_fixture_files_unless_include_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "virtual-list-boundary.test.mjs").write_text(
                "const x = process.env.ONLY_TEST_ENV;\n", encoding="utf-8"
            )
            (base / "sub").mkdir()
            (base / "sub" / "helper.spec.ts").write_text(
                "const y = process.env.TEST_HELPER_ENV;\n", encoding="utf-8"
            )
            (base / "__tests__").mkdir()
            (base / "__tests__" / "helper.ts").write_text(
                "const z = process.env.TEST_HELPER_ENV;\n", encoding="utf-8"
            )
            (base / ".env.example").write_text("PORT=3000\n", encoding="utf-8")
            (base / "prod.ts").write_text("const p = process.env.PORT;\n", encoding="utf-8")
            rep_default = contract_gate.check_path_report(base, lang="en")
            self.assertEqual(rep_default.status, "PASS")
            self.assertEqual(rep_default.scanned_files, 1)

            rep_inc = contract_gate.check_path_report(base, lang="en", include_tests=True)
            self.assertEqual(rep_inc.status, "FAIL")
            self.assertEqual(rep_inc.scanned_files, 3)

    def test_openapi_ts_schema_field_drift_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "openapi.json").write_text(
                json.dumps(
                    {
                        "components": {
                            "schemas": {
                                "Order": {
                                    "required": ["id", "total"],
                                    "properties": {
                                        "id": {"type": "string"},
                                        "total": {"type": "number"},
                                    },
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            (base / "types.ts").write_text(
                "export interface Order {\n  id: number;\n}\n",
                encoding="utf-8",
            )
            rep = contract_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            self.assertTrue(
                all(f.rule_id == "CONTRACT_SCHEMA_FIELD_DRIFT" for f in rep.findings),
                rep.findings,
            )
            self.assertEqual(len(rep.findings), 2)

    def test_unreadable_env_example_degrades_gracefully(self) -> None:
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
            (base / "app.py").write_text("import os\nx = os.getenv('OTHER')\n", encoding="utf-8")
            orig_read = Path.read_text

            def _deny_env(self: Path, *args: object, **kwargs: object) -> str:
                if self.name == ".env.example":
                    raise PermissionError("denied")
                return orig_read(self, *args, **kwargs)

            with patch.object(Path, "read_text", _deny_env):
                rep = contract_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(rep.findings, [])


if __name__ == "__main__":
    unittest.main()
