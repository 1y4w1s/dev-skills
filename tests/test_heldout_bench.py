from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import heldout_bench  # noqa: E402


class TestHeldoutBench(unittest.TestCase):
    def test_heldout_benchmark_passes_all_24_cases(self) -> None:
        rep = heldout_bench.run_heldout()
        self.assertEqual(rep["total_cases"], 24)
        self.assertEqual(rep["fn"], 0, rep)
        self.assertEqual(rep["fp"], 0, rep)
        self.assertGreater(rep["recall"], rep["baseline_recall"] or 0.0)


if __name__ == "__main__":
    unittest.main()
