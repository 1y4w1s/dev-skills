from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gate_common  # noqa: E402


@dataclass(frozen=True)
class _FakeFinding:
    rule_id: str
    file: str
    line: int
    detail: str
    severity: str = "ERROR"
    message: str = "bad pattern"


class GateCommonTests(unittest.TestCase):
    def test_dedupe_finding_dicts_keeps_entry_with_trace(self) -> None:
        items = [
            {"gate": "sec_gate", "rule_id": "R1", "file": "a.py", "line": 10},
            {
                "gate": "sec_gate",
                "rule_id": "R1",
                "file": "a.py",
                "line": 10,
                "trace": [{"role": "sink", "file": "a.py", "line": 10}],
            },
            {"gate": "sec_gate", "rule_id": "R1", "file": "a.py", "line": 12},
        ]
        deduped = gate_common.dedupe_finding_dicts(items)
        self.assertEqual(len(deduped), 2)
        self.assertIn("trace", deduped[0])
        self.assertEqual(deduped[1]["line"], 12)

    def test_finding_fingerprint_normalizes_separators_and_dot_prefix(self) -> None:
        fp_win = gate_common.finding_fingerprint("R1", r".\src\app.py", "detail")
        fp_posix = gate_common.finding_fingerprint("R1", "src/app.py", " detail ")
        self.assertEqual(len(fp_win), 12)
        self.assertEqual(fp_win, fp_posix)

    def test_baseline_roundtrip_quota_and_ratchet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bl_old = base / "old.json"
            bl_new = base / "new.json"
            f1 = _FakeFinding("R1", "a.py", 1, "dup")
            f2 = _FakeFinding("R1", "a.py", 2, "dup")
            f3 = _FakeFinding("R2", "b.py", 5, "extra")

            self.assertEqual(gate_common.write_baseline(bl_old, [f1], root_id="proj"), 1)
            loaded = gate_common.load_baseline(bl_old, expected_root="proj")
            self.assertEqual(sum(loaded.values()), 1)

            with self.assertRaises(ValueError):
                gate_common.load_baseline(bl_old, expected_root="other")

            kept, suppressed = gate_common.filter_baseline([f1, f2, f3], loaded)
            self.assertEqual(suppressed, 1)
            self.assertEqual([f.rule_id for f in kept], ["R1", "R2"])

            gate_common.write_baseline(bl_new, [f1, f2], root_id="proj")
            ok_inc, violations_inc = gate_common.check_baseline_ratchet(bl_old, bl_new)
            self.assertFalse(ok_inc)
            self.assertTrue(any("quotas increased" in v for v in violations_inc))

            ok_shrink, violations_shrink = gate_common.check_baseline_ratchet(bl_new, bl_old)
            self.assertTrue(ok_shrink)
            self.assertEqual(violations_shrink, [])

    def test_line_suppression_respects_expiry_and_no_suppress(self) -> None:
        past = (date.today() - timedelta(days=2)).isoformat()
        future = (date.today() + timedelta(days=5)).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "sample.py"
            src.write_text(
                "\n".join(
                    [
                        f"# gate-ignore: R1 expires={future}",
                        "bad_active()",
                        f"# gate-ignore: R1 expires={past}",
                        "bad_expired()",
                        "bad_inline()  # gate-ignore: R2",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            findings = [
                _FakeFinding("R1", "sample.py", 2, "d1"),
                _FakeFinding("R1", "sample.py", 4, "d2"),
                _FakeFinding("R2", "sample.py", 5, "d3"),
            ]
            kept, sup = gate_common.filter_suppressed_findings(findings, root)
            self.assertEqual(sup, 2)
            self.assertEqual([f.line for f in kept], [4])

            kept_raw, sup_raw = gate_common.filter_suppressed_findings(
                findings, root, no_suppress=True
            )
            self.assertEqual(sup_raw, 0)
            self.assertEqual(len(kept_raw), 3)

            exp_rep = gate_common.scan_expiring_ignores(root, within_days=14)
            self.assertEqual(len(exp_rep["expired"]), 1)
            self.assertEqual(exp_rep["expired"][0]["line"], 3)
            self.assertEqual(len(exp_rep["expiring_soon"]), 1)
            self.assertEqual(exp_rep["expiring_soon"][0]["line"], 1)

    def test_non_prod_generated_and_pep758_ast_parsing(self) -> None:
        self.assertTrue(gate_common.is_non_prod_path(Path("examples/demo/app.py")))
        self.assertFalse(gate_common.is_non_prod_path(Path("src/app.py")))

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            gen = base / "types.gen.ts"
            gen.write_text("// Code generated by protoc. DO NOT EDIT.\nexport const x = 1;\n")
            hand = base / "hand.gen.ts"
            hand.write_text("export const x = 1;\n")
            self.assertTrue(gate_common.is_generated_file(gen))
            self.assertFalse(gate_common.is_generated_file(hand))

        tree = gate_common.parse_python_ast(
            "try:\n    pass\nexcept ValueError, TypeError:\n    pass\n"
        )
        self.assertIsInstance(tree, ast.Module)

    def test_scan_context_caches_files_and_respects_excludes_and_size_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "vendor").mkdir()
            ok_py = root / "src" / "ok.py"
            ok_py.write_text("x = 1\n", encoding="utf-8")
            (root / "vendor" / "skip.py").write_text("y = 2\n", encoding="utf-8")
            big = root / "src" / "big.py"
            big.write_text("a" * 64, encoding="utf-8")

            with gate_common.scan_context(root, exclude_paths=["vendor"]) as ctx:
                self.assertIsNotNone(ctx)
                files = gate_common.walk_files_pruned(root, {".git", "__pycache__"}, ["vendor"])
                rels = sorted(p.relative_to(root).as_posix() for p in files)
                self.assertEqual(rels, ["src/big.py", "src/ok.py"])

                txt, err = gate_common.read_source_safely(ok_py)
                self.assertEqual((txt, err), ("x = 1\n", None))
                t1 = gate_common.parse_python_ast_cached(ok_py, txt or "")
                t2 = gate_common.parse_python_ast_cached(ok_py, txt or "")
                self.assertIs(t1, t2)

            too_big, err_big = gate_common.read_source_safely(big, max_bytes=16)
            self.assertIsNone(too_big)
            self.assertTrue((err_big or "").startswith("file_too_large:"))

    def test_findings_to_sarif_and_repo_context(self) -> None:
        sarif = gate_common.findings_to_sarif(
            [
                _FakeFinding("SEC_TEST", "app.py", 7, "bad call", severity="HIGH"),
                {
                    "rule_id": "WARN_1",
                    "file": "b.py",
                    "line": 2,
                    "severity": "WARNING",
                    "detail": "w",
                },
            ],
            tool_name="dev-skills-test",
            status="FAIL",
            skipped_engines=["semgrep"],
        )
        self.assertEqual(sarif["version"], "2.1.0")
        run = sarif["runs"][0]
        self.assertEqual(len(run["results"]), 2)
        self.assertEqual(run["results"][0]["level"], "error")
        self.assertEqual(run["results"][1]["level"], "warning")
        notifs = run["invocations"][0]["toolConfigurationNotifications"]
        self.assertEqual(notifs[0]["descriptor"]["id"], "L3B_ENGINE_SKIPPED")

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
            (repo / ".dev-skills.json").write_text(
                json.dumps({"profile": "lite"}), encoding="utf-8"
            )
            ctx = gate_common.detect_repo_context(repo)
            self.assertIn("python", ctx["languages"])
            self.assertIn("pytest", ctx["test_frameworks"])
            self.assertEqual(gate_common.load_repo_config(repo), {"profile": "lite"})

    def test_walk_files_pruned_skips_named_venvs_site_packages_and_vendor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            for skip_rel in (
                ".venv-mcp/Lib/site-packages/pkg.py",
                "venv_dev/lib/mod.py",
                "vendor/third_party/lib.py",
                "custom_env/lib/tool.py",
            ):
                fp = root / skip_rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text("x = 2\n", encoding="utf-8")
            (root / "custom_env" / "pyvenv.cfg").write_text("home = /usr\n", encoding="utf-8")

            files = gate_common.walk_files_pruned(root, {".git", ".venv", "venv"})
            rels = [p.relative_to(root).as_posix() for p in files]
            self.assertEqual(rels, ["app.py"])


if __name__ == "__main__":
    unittest.main()
