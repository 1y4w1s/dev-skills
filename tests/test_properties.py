from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import deliver_gate  # noqa: E402
import gate_common  # noqa: E402
import ui_gate  # noqa: E402

_DIRTY_SAMPLES = [
    ("bad.py", "import pickle\ndef load(b):\n    return pickle.loads(b)\n"),
    ("bad.sql", "DROP TABLE users;\n"),
    ("bad.ts", 'export const cls = "insp\\\\_\\\\_foot";\n'),
    ("bad.html", "<img src='a.png'>\n"),
]

_CLEAN_SAMPLES = [
    ("ok.py", "def add(a: int, b: int) -> int:\n    return a + b\n"),
    ("ok.ts", "export const cls = 'insp__foot';\n"),
    ("ok.html", '<img src="a.png" alt="ok">\n'),
]


class TestPropertyInvariants(unittest.TestCase):
    def test_property_exclude_equivalence(self) -> None:
        rng = random.Random(42)
        for trial in range(6):
            with tempfile.TemporaryDirectory() as td:
                base = Path(td)
                repo_clean = base / f"clean_{trial}"
                repo_cli = base / f"cli_{trial}"
                repo_cfg = base / f"cfg_{trial}"
                for repo in (repo_clean, repo_cli, repo_cfg):
                    repo.mkdir()
                    for fname, content in _CLEAN_SAMPLES:
                        (repo / fname).write_text(content, encoding="utf-8")
                dirty_pick = rng.sample(_DIRTY_SAMPLES, k=rng.randint(1, len(_DIRTY_SAMPLES)))
                for repo in (repo_cli, repo_cfg):
                    ex_dir = repo / "ignored_dir"
                    ex_dir.mkdir()
                    for fname, content in dirty_pick:
                        (ex_dir / fname).write_text(content, encoding="utf-8")
                (repo_cfg / ".dev-skills.json").write_text(
                    json.dumps({"exclude": ["ignored_dir"]}), encoding="utf-8"
                )
                r_clean = deliver_gate.run_deliver_gate(repo_clean, profile="lite")
                r_cli = deliver_gate.run_deliver_gate(
                    repo_cli, profile="lite", exclude_paths=["ignored_dir"]
                )
                r_cfg = deliver_gate.run_deliver_gate(repo_cfg, profile="lite")
                self.assertEqual(r_cli["findings"], r_clean["findings"])
                self.assertEqual(r_cfg["findings"], r_clean["findings"])
                self.assertEqual(r_cli["failures"], r_clean["failures"])
                self.assertEqual(r_cfg["failures"], r_clean["failures"])

    def test_property_scan_context_and_bilingual_parity(self) -> None:
        rng = random.Random(99)
        for trial in range(5):
            with tempfile.TemporaryDirectory() as td:
                repo = Path(td)
                for fname, content in rng.sample(_DIRTY_SAMPLES, k=2) + _CLEAN_SAMPLES:
                    (repo / f"t{trial}_{fname}").write_text(content, encoding="utf-8")
                r_en_ctx = deliver_gate.run_deliver_gate(repo, lang="en", profile="lite")
                with patch.dict(os.environ, {"DEV_SKILLS_NO_CTX": "1"}):
                    r_en_noctx = deliver_gate.run_deliver_gate(repo, lang="en", profile="lite")
                r_zh = deliver_gate.run_deliver_gate(repo, lang="zh-CN", profile="lite")
                self.assertEqual(r_en_ctx["checked"], r_en_noctx["checked"])
                self.assertEqual(r_en_ctx["findings"], r_en_noctx["findings"])
                self.assertEqual(r_en_ctx["failures"], r_en_noctx["failures"])
                en_rules = sorted(f["rule_id"] for f in r_en_ctx["findings"])
                zh_rules = sorted(f["rule_id"] for f in r_zh["findings"])
                self.assertEqual(en_rules, zh_rules)

    def test_property_status_and_failures_conservation(self) -> None:
        rng = random.Random(7)
        for _ in range(6):
            with tempfile.TemporaryDirectory() as td:
                repo = Path(td)
                (repo / "index.html").write_text(
                    "<img src='a.png'>\n<script>el.innerHTML = userHtml;</script>\n",
                    encoding="utf-8",
                )
                rules = ["UI_IMG_MISSING_ALT", "UI_DANGEROUS_HTML_SINK"]
                chosen = rng.sample(rules, k=rng.randint(1, 2))
                (repo / ".dev-skills.json").write_text(
                    json.dumps({"ignore_rules": chosen, "fail_on": "critical"}),
                    encoding="utf-8",
                )
                rep = deliver_gate.run_deliver_gate(repo, profile="lite")
                if rep["passed"]:
                    self.assertEqual(rep["failures"], [], rep)
                    self.assertIn(rep["status"], {"PASS", "PARTIAL_PASS"})
                else:
                    self.assertTrue(rep["failures"], rep)
                    self.assertEqual(rep["status"], "FAIL")

    def test_property_static_inner_html_and_deterministic_date_invariance(self) -> None:
        rng = random.Random(123)
        static_texts = ["", "Empty", "<p class='empty'>No data</p>", "<span>0</span>"]
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            for idx in range(10):
                txt = rng.choice(static_texts)
                pad = " " * rng.randint(0, 3)
                semi = ";" if rng.random() > 0.3 else ""
                p_html = base / f"s_{idx}.html"
                p_html.write_text(
                    f'<script>{pad}box.innerHTML{pad}={pad}"{txt}"{semi}{pad}</script>\n',
                    encoding="utf-8",
                )
                self.assertEqual(ui_gate.check_path_report(p_html, lang="en").findings, [])

                prop = f"field_{idx}"
                p_tsx = base / f"d_{idx}.tsx"
                p_tsx.write_text(
                    f"export function C{idx}({{ ts }}: {{ ts: string }}) {{\n"
                    f"  const obj = {{ {prop}: new Date().toISOString() }};\n"
                    f"  return (<time data-v={{obj.{prop}}}>"
                    f"{{new Date(ts).toLocaleString()}}</time>);\n"
                    f"}}\n",
                    encoding="utf-8",
                )
                self.assertEqual(list(ui_gate.check_path_report(p_tsx, lang="en").warnings), [])

    def test_property_sarif_output_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            for fname, content in _DIRTY_SAMPLES:
                (repo / fname).write_text(content, encoding='utf-8')
            rep = deliver_gate.run_deliver_gate(repo, profile='lite')
            sarif = gate_common.findings_to_sarif(
                rep['findings'], tool_name='dev-skills', status=rep['status']
            )
            self.assertEqual(sarif['version'], '2.1.0')
            run = sarif['runs'][0]
            results = run['results']
            rule_ids = {r['id'] for r in run['tool']['driver']['rules']}
            self.assertEqual(len(results), len(rep['findings']))
            for res in results:
                self.assertIn(res['ruleId'], rule_ids)
                loc = res['locations'][0]['physicalLocation']
                self.assertGreaterEqual(loc['region']['startLine'], 1)
                self.assertTrue(loc['artifactLocation']['uri'])


if __name__ == "__main__":
    unittest.main()
