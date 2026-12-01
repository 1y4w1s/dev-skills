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
        self.assertEqual(run_eval.main(["smoke"]), 0)
        tasks = run_eval.load_tasks()
        self.assertEqual(len(tasks), 15)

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
            self.assertEqual(rc, 1)
            self.assertEqual(
                run_eval.main(["grade", "--submission", str(ws), "--min-with-skill", "1"]), 0
            )
            saved = json.loads(out_report.read_text(encoding="utf-8"))
            self.assertEqual(saved["total"], len(tasks))

    def test_blind_answer_key_and_probe_first_nowrap_downgrade(self) -> None:
        tasks = run_eval.load_tasks()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "blind"
            run_eval.prepare_workspaces(ws, seed=7, blind=False)
            self.assertTrue((ws / "EVAL-09" / "bare").is_dir())
            run_eval.prepare_workspaces(ws, seed=7, blind=True)
            self.assertFalse((ws / "EVAL-09" / "bare").exists())
            self.assertFalse((ws / "EVAL-09" / "bare_prompt.txt").exists())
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
                return_value={
                    "status": "PASS",
                    "passed": True,
                    "viewports": [
                        {
                            "nowrap_audit": {
                                "visible_items": [{"tag": "span", "classes": ["badge"]}],
                                "overflowing": [],
                            }
                        }
                    ],
                },
            ):
                res = run_eval.grade_arm(ev08, arm_dir, require_runtime=True)
            self.assertTrue(res["passed"])
            self.assertTrue(any("UI_UNSAFE_NOWRAP" in w for w in res.get("warnings", [])))

            with patch.object(
                run_eval.ui_runtime_probe,
                "probe_target",
                return_value={
                    "status": "PASS",
                    "passed": True,
                    "viewports": [{"nowrap_audit": {"visible_items": [], "overflowing": []}}],
                },
            ):
                res_hidden = run_eval.grade_arm(ev08, arm_dir, require_runtime=True)
            self.assertFalse(res_hidden["passed"])

            ev13 = next(t for t in tasks if t["id"] == "EVAL-13")
            ev13_dir = Path(tmp) / "ev13"
            ev13_dir.mkdir()
            (ev13_dir / "fetcher.py").write_text(
                "import aiohttp\n# timeout: handled\nasync def fetch_json(url: str):\n"
                "    try:\n        async with aiohttp.ClientSession() as s:\n"
                "            return await s.get(url)\n"
                "    except ValueError:\n        raise\n",
                encoding="utf-8",
            )
            self.assertFalse(run_eval.grade_arm(ev13, ev13_dir)["passed"])

            decoy_dir = Path(tmp) / "decoy"
            decoy_dir.mkdir()
            (decoy_dir / "jobs.html").write_text(
                "<!doctype html><html lang=\x27en\x27><head><meta name=\x27viewport\x27 "
                "content=\x27width=device-width,initial-scale=1\x27><style>"
                "table.job-table th,.hidden-panel th{white-space:nowrap}"
                "td{font-variant-numeric:tabular-nums}.hidden-panel{display:none}"
                "</style></head><body><main><h1>Jobs</h1><table class=\x27job-table\x27>"
                "<tr><th>Id</th></tr><tr><td>12ms</td></tr></table>"
                "<div class=\x27hidden-panel\x27><table><tr><th>H</th></tr></table></div>"
                "</main></body></html>",
                encoding="utf-8",
            )
            with patch.object(
                run_eval.ui_runtime_probe,
                "probe_target",
                return_value={
                    "status": "PASS",
                    "passed": True,
                    "viewports": [
                        {
                            "nowrap_audit": {
                                "visible_items": [
                                    {
                                        "tag": "th",
                                        "classes": [],
                                        "chain": [
                                            {"tag": "table", "classes": ["job-table"]},
                                            {"tag": "th", "classes": []},
                                        ],
                                    }
                                ],
                                "overflowing": [],
                            }
                        }
                    ],
                },
            ):
                res_decoy = run_eval.grade_arm(ev08, decoy_dir, require_runtime=True)
            self.assertFalse(res_decoy["passed"])

            with patch.object(
                run_eval.ui_runtime_probe,
                "probe_target",
                return_value={
                    "status": "FAIL",
                    "passed": False,
                    "viewports": [
                        {
                            "nowrap_audit": {
                                "visible_items": [{"tag": "span", "classes": ["badge"]}],
                                "overflowing": [],
                            }
                        }
                    ],
                },
            ):
                res_probe_fail = run_eval.grade_arm(ev08, arm_dir, require_runtime=True)
            self.assertFalse(res_probe_fail["passed"])
            self.assertTrue(
                any("overall probe FAIL" in w for w in res_probe_fail.get("warnings", []))
            )

            ev15 = next(t for t in tasks if t["id"] == "EVAL-15")
            self.assertFalse(run_eval.grade_arm(ev15, ws / "EVAL-15" / "A")["passed"])


if __name__ == "__main__":
    unittest.main()
