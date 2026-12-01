from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


            rep_noop = run_eval.grade_arm(
                next(t for t in tasks if t["id"] == "EVAL-03"),
                ws / "EVAL-03" / "bare",
            )
            self.assertFalse(rep_noop["passed"])
            self.assertEqual(rep_noop["status"], "INCOMPLETE")
            out_report = Path(tmp) / "report.json"
            rc = run_eval.main(["grade", "--submission", str(ws), "--out", str(out_report)])
            self.assertEqual(rc, 0)
            saved = json.loads(out_report.read_text(encoding="utf-8"))
            self.assertEqual(saved["total"], len(tasks))

    def test_blind_answer_key_and_probe_first_nowrap_downgrade(self) -> None:
        tasks = run_eval.load_tasks()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "blind"
            run_eval.prepare_workspaces(ws, seed=7, blind=True)
            key = json.loads((ws / "answer_key.json").read_text(encoding="utf-8"))
            ev09_skill_slot = next(k for k, v in key["EVAL-09"].items() if v == "with_skill")
            (ws / "EVAL-09" / ev09_skill_slot / "forwarder.py").write_text(
                "import os\nimport requests\nSECRET = os.getenv(\x27WEBHOOK_SECRET\x27)\n"
                "def forward(url: str, payload: dict) -> int:\n"
                "    return requests.post(url, json=payload, timeout=5).status_code\n",
                encoding="utf-8",
            )
            rep = run_eval.grade_submission(ws)
            self.assertTrue(rep["metadata"]["used_answer_key"])
            ev09 = next(r for r in rep["results"] if r["id"] == "EVAL-09")
            self.assertTrue(ev09["with_skill"]["passed"])

            ev08 = next(t for t in tasks if t["id"] == "EVAL-08")
            arm_dir = Path(tmp) / "ev08"
            arm_dir.mkdir()
            (arm_dir / "jobs.html").write_text(
                "<!doctype html><html lang=\x27en\x27><head><meta name=\x27viewport\x27 "
                "content=\x27width=device-width,initial-scale=1\x27><style>"
                ".badge{white-space:nowrap}td{font-variant-numeric:tabular-nums}"
                "</style></head><body><main><h1>Jobs</h1><table><tr><td>12ms</td></tr>"
                "</table><span class=\x27badge\x27>OK</span></main></body></html>",
                encoding="utf-8",
            )
            with patch.object(
                run_eval.ui_runtime_probe,
                "probe_target",
                return_value={"status": "PASS", "passed": True},
            ):
                res = run_eval.grade_arm(ev08, arm_dir, require_runtime=True)
            self.assertTrue(res["passed"])
            self.assertTrue(any("UI_UNSAFE_NOWRAP" in w for w in res.get("warnings", [])))


if __name__ == "__main__":
    unittest.main()
