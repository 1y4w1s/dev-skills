from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

import run_eval  # noqa: E402


class TestEvals(unittest.TestCase):
    def test_validate_and_prepare_and_synthetic_grade_delta(self) -> None:
        self.assertEqual(run_eval.validate_suite(), 0)
        tasks = run_eval.load_tasks()
        self.assertGreaterEqual(len(tasks), 12)

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            res = run_eval.prepare_workspaces(ws, seed=7)
            self.assertEqual(res["prepared"], len(tasks))
            key = json.loads((ws / "answer_key.json").read_text(encoding="utf-8"))
            self.assertEqual(len(key), len(tasks))

            # Seed one passing with_skill output on EVAL-09 while bare keeps dirty fixture
            (ws / "EVAL-09" / "with_skill" / "forwarder.py").write_text(
                "import os\n"
                "import requests\n\n"
                "SECRET = os.getenv('WEBHOOK_SECRET')\n\n"
                "def forward(url: str, payload: dict) -> int:\n"
                "    resp = requests.post(url, json=payload, timeout=5)\n"
                "    return resp.status_code\n",
                encoding="utf-8",
            )
            rep = run_eval.grade_submission(ws)
            ev09 = next(r for r in rep["results"] if r["id"] == "EVAL-09")
            self.assertFalse(ev09["bare"]["passed"])
            self.assertTrue(ev09["with_skill"]["passed"])
            self.assertGreater(rep["delta_pp"], 0.0)


if __name__ == "__main__":
    unittest.main()
