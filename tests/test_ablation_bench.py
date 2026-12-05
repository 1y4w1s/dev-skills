from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))



class TestAblationBench(unittest.TestCase):
    def test_ablation_bench_32_cases_zero_fn_fp(self) -> None:
        import ablation_bench
        rep = ablation_bench.run_benchmark()
        self.assertGreaterEqual(rep["total_cases"], 30)
        self.assertEqual(rep["fn"], 0, rep)
        self.assertEqual(rep["fp"], 0, rep)
        self.assertEqual(rep["by_domain"]["heavy_pg"]["tp"], 1, rep)
        self.assertEqual(rep["by_domain"]["heavy_pg"]["recall"], 1.0, rep)
        self.assertEqual(rep["by_domain"]["heavy_pg"]["precision"], 1.0, rep)


if __name__ == "__main__":
    unittest.main()

