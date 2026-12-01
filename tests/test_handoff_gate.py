from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import handoff_gate  # noqa: E402


class TestHandoffGate(unittest.TestCase):
    def test_cap_bnd_coverage_open_blocker_and_staleness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prd = base / "prd.md"
            arch = base / "arch.md"
            impl = base / "api.py"
            manifest = base / "handoff.json"

            prd.write_text("# PRD\n- CAP-01 Login\n- OQ-01: RESOLVED\n", encoding="utf-8")
            arch.write_text("# Arch\n- CAP-01 -> Auth\n- BND-01 Stripe\n", encoding="utf-8")
            impl.write_text("# Implements BND-01 Stripe\n", encoding="utf-8")

            self.assertEqual(
                handoff_gate.main(
                    ["stamp", "--prd", str(prd), "--arch", str(arch), "--manifest", str(manifest)]
                ),
                0,
            )
            rep_ok = handoff_gate.check_handoff(prd, arch, [impl], manifest)
            self.assertEqual(rep_ok["status"], "PASS")

            prd.write_text(
                "# PRD\n- CAP-01 Login\n- CAP-02 Refund\n- OQ-02: BLOCKING fee split\n",
                encoding="utf-8",
            )
            rep_bad = handoff_gate.check_handoff(prd, arch, [impl], manifest)
            codes = {f["rule_id"] for f in rep_bad["findings"]}
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertEqual(
                codes,
                {"HANDOFF_UNMAPPED_CAP", "HANDOFF_OPEN_BLOCKER", "HANDOFF_UPSTREAM_STALE"},
            )
        self.assertEqual(handoff_gate.main(["self-test"]), 0)


    def test_structured_oq_table_detects_unapproved_and_ignores_resolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prd = base / "prd.md"
            arch = base / "arch.md"
            prd.write_text(
                "# PRD\n- CAP-01 Login\n"
                "| ID | Question | Status | Owner |\n"
                "|---|---|---|---|\n"
                "| OQ-01 | Timeout SLA | unapproved | PM |\n"
                "| OQ-02 | Retry | resolved | PM |\n",
                encoding="utf-8",
            )
            arch.write_text("# Arch\n- CAP-01 -> Auth\n", encoding="utf-8")
            rep = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep["status"], "FAIL")
            self.assertEqual(len(rep["findings"]), 1)
            self.assertEqual(rep["findings"][0]["rule_id"], "HANDOFF_OPEN_BLOCKER")
            self.assertIn("OQ-01", rep["findings"][0]["detail"])


if __name__ == "__main__":
    unittest.main()
