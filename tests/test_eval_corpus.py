from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import eval_corpus  # noqa: E402


class TestEvalCorpus(unittest.TestCase):
    def test_clopper_pearson_upper_bound_requires_n600_for_half_percent(self) -> None:
        self.assertGreater(eval_corpus.clopper_pearson_upper_95(47, 0), 0.06)
        self.assertLess(eval_corpus.clopper_pearson_upper_95(600, 0), 0.005)

    def test_time_sliced_cve_eval_and_demote_guardrail(self) -> None:
        rep = eval_corpus.run_cve_eval()
        self.assertGreaterEqual(rep["total"], 8)
        self.assertEqual(rep["fn"], 0, rep["results"])
        self.assertEqual(rep["fixed_fp"], 0, rep["results"])
        self.assertGreater(rep["splits"]["eval"]["total"], 0)
        self.assertGreater(rep["splits"]["regression"]["total"], 0)

        guard_block = eval_corpus.check_demote_guardrail(
            {"SEC_APP_INJECTION_SQL_OR_CMD"}, cve_report=rep
        )
        self.assertFalse(guard_block["allowed"])
        self.assertTrue(guard_block["blocked_by"])

        guard_ok = eval_corpus.check_demote_guardrail({"NON_EXISTENT_RULE"}, cve_report=rep)
        self.assertTrue(guard_ok["allowed"])

    def test_bidirectional_metamorphic_preserves_tp_and_zero_reverse_fp(self) -> None:
        rep = eval_corpus.run_bidirectional_metamorphic()
        self.assertTrue(rep["passed"], rep)
        self.assertGreaterEqual(rep["pos_checks"], 6)
        self.assertGreaterEqual(rep["neg_checks"], 6)

    def test_wild_negative_corpus_600_achieves_zero_fp_under_half_percent_bound(self) -> None:
        rep = eval_corpus.run_wild_negative_eval(count=600)
        self.assertEqual(rep["n"], 600)
        self.assertEqual(rep["fp"], 0, rep["false_positives"])
        self.assertTrue(rep["passes_half_percent_bound"], rep)


if __name__ == "__main__":
    unittest.main()
