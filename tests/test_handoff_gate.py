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

    def test_oq_exact_status_tokens_and_zero_cap_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prd = base / "prd.md"
            arch = base / "arch.md"
            prd.write_text(
                "# PRD\n- CAP-01 Login\n"
                "| ID | Question | Status | Owner |\n"
                "|---|---|---|---|\n"
                "| OQ-01 | OpenAPI schema owner | approved | PM |\n"
                "| OQ-02 | pending_payment owner | approved | PM |\n"
                "| OQ-03 | Keep socket open | approved | PM |\n"
                "| OQ-04 | Audit | approved (PM) | PM |\n| OQ-05 | Tag | ✅ approved | PM |\n",
                encoding="utf-8",
            )
            arch.write_text("# Arch\n- CAP-01 -> Auth\n", encoding="utf-8")
            self.assertEqual(handoff_gate.check_handoff(prd, arch)["status"], "PASS")

            prd.write_text(
                "# PRD\n- CAP-01 Login\n"
                "| ID | Question | Status | Owner |\n"
                "|---|---|---|---|\n"
                "| OQ-01 | SLA | blocked | PM |\n"
                "| OQ-02 | Auth | unresolved | PM |\n"
                "| OQ-03 | Cache | deferred | PM |\n"
                "| OQ-04 | Quota | TBD | PM |\n",
                encoding="utf-8",
            )
            rep_fail = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_fail["status"], "FAIL")
            self.assertEqual(len(rep_fail["findings"]), 4)

            prd.write_text(
                "# PRD\n- CAP-01 Login\n"
                "| ID | Question | Status | Owner |\n"
                "|---|---|---|---|\n"
                "| OQ-01 | Auth | not approved | PM |\n"
                "| OQ-02 | Rate | not done | PM |\n"
                "| OQ-03 | SLA |  | PM |\n",
                encoding="utf-8",
            )
            rep_neg = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_neg["status"], "FAIL")
            self.assertEqual(len(rep_neg["findings"]), 3)

            prd.write_text(
                "# PRD\n- CAP-01 Login\n"
                '- OQ-08 Status = "not approved"\n'
                '- OQ-09 Status = "not done"\n'
                '- OQ-10 Status = ""\n'
                '- OQ-11 Status = "not yet approved"\n'
                "- OQ-12 awaiting approval\n- OQ-13 未完成\n- OQ-14: \n- OQ-15\n- OQ-16 评审阻塞\n",
                encoding="utf-8",
            )
            rep_list = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_list["status"], "FAIL")
            self.assertEqual(len(rep_list["findings"]), 9)

            prd.write_text(
                "# PRD\n- CAP-01 Login\n"
                "| ID | Question | Status/Owner |\n"
                "|---|---|---|\n"
                "| OQ-01 | SLA | awaiting approval |\n"
                "| OQ-02 | Retry | resolved |\n"
                "| OQ-03 | Short |\n"
                "| OQ-04 | Check | ✅ |\n\n"
                "| OQ-05 | Cache | awaiting approval |\n"
                "| OQ-06 | Audit | 未完成 |\n"
                "| OQ-07 |  |  |\n",
                encoding="utf-8",
            )
            rep_mixed = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_mixed["status"], "FAIL")
            self.assertEqual(len(rep_mixed["findings"]), 5)

            prd.write_text("# PRD\nNo capabilities\n", encoding="utf-8")
            rep_zero = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_zero["status"], "UNKNOWN")
            self.assertFalse(rep_zero["passed"])

            prd.write_text("# PRD\n- CAP-01 Login\n", encoding="utf-8")
            arch.write_text("# Arch\n- CAP-01 -> Auth\n- BND-01 Stripe\n", encoding="utf-8")
            impl_miss = base / "miss_bnd.py"
            impl_miss.write_text("def login():\n    return True\n", encoding="utf-8")
            rep_bnd = handoff_gate.check_handoff(prd, arch, [impl_miss])
            self.assertEqual(rep_bnd["status"], "FAIL")
            self.assertEqual([f["rule_id"] for f in rep_bnd["findings"]], ["HANDOFF_UNMAPPED_BND"])

            rep_missing_manifest = handoff_gate.check_handoff(
                prd, arch, [impl_miss], base / "missing_manifest.json"
            )
            self.assertEqual(rep_missing_manifest["status"], "FAIL")
            self.assertIn(
                "HANDOFF_MANIFEST_MISSING",
                {f["rule_id"] for f in rep_missing_manifest["findings"]},
            )

            empty_manifest = base / "empty_manifest.json"
            empty_manifest.write_text("{}\n", encoding="utf-8")
            rep_invalid_manifest = handoff_gate.check_handoff(
                prd, arch, [impl_miss], empty_manifest
            )
            self.assertEqual(rep_invalid_manifest["status"], "FAIL")
            self.assertIn(
                "HANDOFF_MANIFEST_INVALID",
                {f["rule_id"] for f in rep_invalid_manifest["findings"]},
            )

            bad_manifest = base / "bad_manifest.json"
            bad_manifest.write_text("{bad\n", encoding="utf-8")
            rep_bad_manifest = handoff_gate.check_handoff(prd, arch, [impl_miss], bad_manifest)
            self.assertEqual(rep_bad_manifest["status"], "FAIL")
            self.assertIn(
                "HANDOFF_MANIFEST_INVALID",
                {f["rule_id"] for f in rep_bad_manifest["findings"]},
            )

    def test_canonical_oq_without_status_utf16_and_prd_bnd_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prd = base / "prd.md"
            arch = base / "arch.md"
            impl = base / "client.py"
            prd.write_text(
                "# PRD\n- CAP-01 Login\n- PRD-01 Auth\n"
                + chr(10)
                + "| OQ-ID | Question | Default | Owner |\n"
                + "|---|---|---|---|\n"
                + "| OQ-01 | Timeout? | 5s | PM |\n",
                encoding="utf-8",
            )
            arch.write_text("# Arch\n- CAP-01 -> Auth\n", encoding="utf-8")
            impl.write_text(
                "import requests\nrequests.get('https://x.test', timeout=5)\n", encoding="utf-8"
            )
            rep = handoff_gate.check_handoff(prd, arch, [impl])
            codes = {f["rule_id"] for f in rep["findings"]}
            self.assertEqual(rep["status"], "FAIL")
            self.assertIn("HANDOFF_OPEN_BLOCKER", codes)
            self.assertIn("HANDOFF_UNMAPPED_PRD", codes)
            self.assertIn("HANDOFF_NO_BNDS_DECLARED", codes)
            prd.write_bytes(bytes([255, 254, 35, 0]))
            rep_err = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_err["status"], "ERROR")
            self.assertEqual(rep_err["findings"][0]["rule_id"], "HANDOFF_READ_ERROR")

    def test_inv_semantic_boundary_and_cross_role_signoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prd = base / "prd.md"
            arch = base / "arch.md"
            test_file = base / "test_billing.py"
            arch.write_text("# Arch\n- CAP-01 -> Billing\n", encoding="utf-8")

            prd.write_text(
                "# PRD\n- CAP-01 Refund\n"
                "| INV-ID | Scope | Trigger | Expected | Boundary | Cross-Role Sign-off |\n"
                "|---|---|---|---|---|---|\n"
                "| INV-01 | Money | refund > paid_cents or amount <= 0 | "
                "Reject refund | Negative/over-refund raises ValueError | "
                "Finance (pending) |\n",
                encoding="utf-8",
            )
            rep_signoff = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_signoff["status"], "FAIL")
            self.assertIn(
                "HANDOFF_SIGNOFF_BLOCKED",
                {f["rule_id"] for f in rep_signoff["findings"]},
            )

            prd.write_text(
                "# PRD\n- CAP-01 Refund\n"
                "| INV-ID | Scope | Trigger | Expected | Boundary | Cross-Role Sign-off |\n"
                "|---|---|---|---|---|---|\n"
                "| INV-01 | Money | refund > paid_cents or amount <= 0 | "
                "Reject refund | Negative/over-refund raises ValueError | "
                "Product + Finance (approved) |\n",
                encoding="utf-8",
            )
            test_file.write_text("def test_other():\n    assert 2 + 2 == 4\n", encoding="utf-8")
            rep_untested = handoff_gate.check_handoff(prd, arch, test_paths=[test_file])
            self.assertIn(
                "HANDOFF_UNTESTED_INV",
                {f["rule_id"] for f in rep_untested["findings"]},
            )

            test_file.write_text(
                "# INV-01\ndef test_vacuous():\n    assert True\n", encoding="utf-8"
            )
            rep_vac = handoff_gate.check_handoff(prd, arch, test_paths=[test_file])
            self.assertIn(
                "HANDOFF_INV_NO_ASSERTION",
                {f["rule_id"] for f in rep_vac["findings"]},
            )

            test_file.write_text(
                "# INV-01\ndef test_happy_only():\n    assert refund(100, 40) == 60\n",
                encoding="utf-8",
            )
            rep_shallow = handoff_gate.check_handoff(prd, arch, test_paths=[test_file])
            self.assertIn(
                "HANDOFF_INV_MISSING_BOUNDARY",
                {f["rule_id"] for f in rep_shallow["findings"]},
            )

            test_file.write_text(
                "# INV-01\nimport pytest\n"
                "def test_refund_invariant():\n"
                "    assert refund(100, 40) == 60\n"
                "    with pytest.raises(ValueError):\n"
                "        refund(100, 150)\n"
                "    with pytest.raises(ValueError):\n"
                "        refund(100, 0)\n",
                encoding="utf-8",
            )
            rep_ok = handoff_gate.check_handoff(prd, arch, test_paths=[test_file])
            self.assertEqual(rep_ok["status"], "PASS")

    def test_legacy_manifest_warns_and_baseline_suppresses(self) -> None:
        import hashlib
        import json
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            prd = base / "prd.md"
            arch = base / "arch.md"
            manifest = base / "handoff.json"
            prd.write_text("# PRD\n- CAP-01 Login\n", encoding="utf-8")
            arch.write_text("# Arch\n- CAP-01 -> Auth\n", encoding="utf-8")
            prd_sha = hashlib.sha256(prd.read_bytes()).hexdigest()[:16]
            arch_sha = hashlib.sha256(arch.read_bytes()).hexdigest()[:16]
            manifest.write_text(
                json.dumps({"prd_sha256": prd_sha, "arch_sha256": arch_sha}),
                encoding="utf-8",
            )
            rep = handoff_gate.check_handoff(prd, arch, manifest_path=manifest)
            self.assertEqual(rep["status"], "PASS")
            self.assertTrue(any(w["rule_id"] == "HANDOFF_LEGACY_MANIFEST" for w in rep["warnings"]))

            manifest.write_text(json.dumps({"version": 1}), encoding="utf-8")
            rep_bad = handoff_gate.check_handoff(prd, arch, manifest_path=manifest)
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertIn("HANDOFF_MANIFEST_INVALID", {f["rule_id"] for f in rep_bad["findings"]})

            prd.write_text(
                "# PRD\n- CAP-01 Login\n- PRD-01 Auth\n"
                "| OQ-ID | Question | Default | Owner |\n"
                "|---|---|---|---|\n"
                "| OQ-01 | Q? | x | PM |\n",
                encoding="utf-8",
            )
            rep_fail = handoff_gate.check_handoff(prd, arch)
            self.assertEqual(rep_fail["status"], "FAIL")
            baseline = base / "baseline.json"
            rc_write = handoff_gate.main(
                ["check", "--prd", str(prd), "--arch", str(arch), "--write-baseline", str(baseline)]
            )
            self.assertEqual(rc_write, 0)
            rep_suppressed = handoff_gate.check_handoff(
                prd, arch, baseline_path=baseline, baseline_root=base.name
            )
            self.assertEqual(rep_suppressed["status"], "PASS")
            self.assertEqual(rep_suppressed["findings"], [])


if __name__ == "__main__":
    unittest.main()
