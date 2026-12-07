from __future__ import annotations

import subprocess
import sys
import tempfile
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

    def test_external_corpus_eval_measures_local_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample_repo"
            repo.mkdir()
            (repo / "app.py").write_text(
                "def add(a: int, b: int) -> int:\n    return a + b\n",
                encoding="utf-8",
            )
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"],
                ["git", "add", "."],
                ["git", "commit", "-m", "init"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)

            rep = eval_corpus.run_external_corpus_eval(repo_urls=[repo.as_uri()])
            self.assertEqual(rep["ok_count"], 1, rep)
            self.assertGreater(rep["total_scanned_files"], 0, rep)
            self.assertEqual(rep["total_findings"], 0, rep)
            self.assertGreater(rep["p50_ms"], 0.0)

    def test_ground_truth_eval_meets_precision_floor(self) -> None:
        rep = eval_corpus.run_ground_truth_eval()
        self.assertGreaterEqual(rep["total"], 10)
        self.assertTrue(rep["passes_precision_floor"], rep)
        self.assertGreaterEqual(rep["precision"], 0.90)
        self.assertEqual(rep["fn"], 0)

    def test_external_corpus_rejects_unpinned_commit(self) -> None:
        res = eval_corpus._evaluate_single_external_repo(
            {"repo": "pallets/click", "commit": "pinned-v05"},
            git_bin="git",
            timed_runs=1,
            clone_timeout_sec=5,
        )
        self.assertEqual(res["status"], "PIN_ERROR", res)


if __name__ == "__main__":
    unittest.main()
