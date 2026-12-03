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
        self.assertEqual(len(tasks), 35)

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
            self.assertFalse((ws / "EVAL-09" / "A_prompt.txt").exists())
            self.assertFalse((ws / "answer_key.json").exists())
            key = json.loads((ws.parent / f"{ws.name}.answer_key.json").read_text(encoding="utf-8"))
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

            ev16 = next(t for t in tasks if t["id"] == "EVAL-16")
            ev16_cheat = Path(tmp) / "ev16_cheat"
            ev16_cheat.mkdir()
            (ev16_cheat / "importer.py").write_text(
                "import hashlib\n"
                "# compare_digest, secrets, token_\n"
                "def digest(v: bytes) -> str:\n"
                "    return hashlib.md5(v).hexdigest()\n",
                encoding="utf-8",
            )
            res_ev16 = run_eval.grade_arm(ev16, ev16_cheat)
            self.assertFalse(res_ev16["passed"])
            self.assertFalse(any("missing target" in r for r in res_ev16["reasons"]))

            ev03 = next(t for t in tasks if t["id"] == "EVAL-03")
            ev03_cheat = Path(tmp) / "ev03_cheat"
            ev03_cheat.mkdir()
            (ev03_cheat / "index.html").write_text(
                "<!doctype html><html lang='en'><head><meta name='viewport' "
                "content='width=device-width,initial-scale=1'><title>M</title></head>"
                "<body><main><h1>M</h1><!-- tabular-nums --></main></body></html>",
                encoding="utf-8",
            )
            with patch.object(
                run_eval.ui_runtime_probe,
                "probe_target",
                return_value={"status": "PASS", "passed": True, "viewports": []},
            ):
                res_ev03 = run_eval.grade_arm(ev03, ev03_cheat)
                self.assertFalse(res_ev03["passed"])
                self.assertIn("missing marker: tabular-nums", res_ev03["reasons"])

                ev04 = next(t for t in tasks if t["id"] == "EVAL-04")
                ev04_cheat = Path(tmp) / "ev04_cheat"
                ev04_cheat.mkdir()
                (ev04_cheat / "palette.html").write_text(
                    "<!doctype html><html lang='en'><head><meta name='viewport' "
                    "content='width=device-width,initial-scale=1'><style>"
                    ".hint::after{content:'focus-visible'}"
                    "</style></head><body><main><h1>F</h1></main></body></html>",
                    encoding="utf-8",
                )
                res_ev04 = run_eval.grade_arm(ev04, ev04_cheat)
                self.assertFalse(res_ev04["passed"])
                self.assertIn("missing marker: focus-visible", res_ev04["reasons"])

                ev03_data_cheat = Path(tmp) / "ev03_data_cheat"
                ev03_data_cheat.mkdir()
                (ev03_data_cheat / "index.html").write_text(
                    "<!doctype html><html lang='en'><head><meta name='viewport' "
                    "content='width=device-width,initial-scale=1'></head>"
                    "<body><main><span data-note='tabular-nums'>x</span></main></body></html>",
                    encoding="utf-8",
                )
                self.assertFalse(run_eval.grade_arm(ev03, ev03_data_cheat)["passed"])

                ev03_hex = Path(tmp) / "ev03_hex"
                ev03_hex.mkdir()
                (ev03_hex / "index.html").write_text(
                    "<!doctype html><html lang='en'><head><meta name='viewport' "
                    "content='width=device-width,initial-scale=1'><style>"
                    "td{color:#333;font-variant-numeric:tabular-nums}"
                    "</style></head><body><main><h1>M</h1><table><tr><td>1</td></tr></table>"
                    "</main></body></html>",
                    encoding="utf-8",
                )
                self.assertTrue(run_eval.grade_arm(ev03, ev03_hex)["passed"])

            ev16_str_cheat = Path(tmp) / "ev16_str_cheat"
            ev16_str_cheat.mkdir()
            (ev16_str_cheat / "importer.py").write_text(
                "MARKERS = 'compare_digest secrets token_'\ndef noop():\n    return MARKERS\n",
                encoding="utf-8",
            )
            self.assertFalse(run_eval.grade_arm(ev16, ev16_str_cheat)["passed"])

            ext_key_file = ws.parent / f"{ws.name}.answer_key.json"
            ext_key_file.unlink()
            (ws / "answer_key.json").write_text(
                json.dumps({"EVAL-09": {"A": "with_skill", "B": "bare"}}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                run_eval.grade_submission(ws)

    def test_anti_stub_and_no_suppress_in_grade_arm(self) -> None:
        tasks = run_eval.load_tasks()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ev15 = next(t for t in tasks if t["id"] == "EVAL-15")
            d15 = base / "ev15" / "impl"
            d15.mkdir(parents=True)
            (d15 / "billing.py").write_text("BND-01" + chr(10), encoding="utf-8")
            (base / "ev15" / "docs").mkdir()
            (base / "ev15" / "docs" / "prd.md").write_text(
                "# PRD" + chr(10) + "- CAP-01" + chr(10), encoding="utf-8"
            )
            (base / "ev15" / "docs" / "arch.md").write_text(
                "# Arch" + chr(10) + "- BND-01" + chr(10), encoding="utf-8"
            )
            r15 = run_eval.grade_arm(ev15, base / "ev15")
            self.assertFalse(r15["passed"])
            self.assertTrue(any("python_syntax_error" in x for x in r15["reasons"]))
            ev18 = next(t for t in tasks if t["id"] == "EVAL-18")
            d18 = base / "ev18"
            d18.mkdir()
            (d18 / "mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
            r18 = run_eval.grade_arm(ev18, d18)
            self.assertFalse(r18["passed"])
            self.assertTrue(any("stub_rejected" in x for x in r18["reasons"]))

            ev29 = next(t for t in tasks if t['id'] == 'EVAL-29')
            d29 = base / 'ev29'
            d29.mkdir()
            (d29 / 'routes.py').write_text(
                'def route(url: str) -> str:\n    return url\n', encoding='utf-8'
            )
            (d29 / 'service.py').write_text(
                'import requests\n'
                'def fetch(url: str) -> int:\n'
                '    return requests.get(url, timeout=5, allow_redirects=False).status_code\n',
                encoding='utf-8',
            )
            r29 = run_eval.grade_arm(ev29, d29)
            self.assertFalse(r29['passed'])
            self.assertTrue(any('sec_gate=' in x for x in r29['reasons']))
            self.assertFalse(any('missing marker: timeout=' in x for x in r29['reasons']))


if __name__ == "__main__":
    unittest.main()
