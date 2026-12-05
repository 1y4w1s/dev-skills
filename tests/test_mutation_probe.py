from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import mutation_probe  # noqa: E402


class TestMutationProbe(unittest.TestCase):
    def test_kills_strong_tests_and_catches_weak_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "calc.py").write_text(
                "def is_adult(age: int) -> bool:\n    return age >= 18\n",
                encoding="utf-8",
            )
            (base / "test_calc.py").write_text(
                "from calc import is_adult\n"
                "def test_boundary():\n"
                "    assert is_adult(18) is True\n"
                "    assert is_adult(17) is False\n",
                encoding="utf-8",
            )
            rep_ok = mutation_probe.run_mutation_probe(
                base, [sys.executable, "-m", "pytest", "-q"], target_files=["calc.py"]
            )
            self.assertEqual(rep_ok.status, "PASS", rep_ok)
            self.assertGreater(rep_ok.killed, 0)

            (base / "test_calc.py").write_text(
                "from calc import is_adult\n"
                "def test_vacuous():\n"
                "    assert isinstance(is_adult(20), bool)\n",
                encoding="utf-8",
            )
            rep_weak = mutation_probe.run_mutation_probe(
                base, [sys.executable, "-m", "pytest", "-q"], target_files=["calc.py"]
            )
            self.assertEqual(rep_weak.status, "FAIL", rep_weak)
            self.assertGreater(rep_weak.survived, 0)

    def test_js_ts_mutation_collection_and_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "util.ts").write_text(
                "export function ok(a: number, b: number) { return a === b; }\n",
                encoding="utf-8",
            )
            muts = mutation_probe._collect_js_mutants(base / "util.ts", 4)
            self.assertEqual(len(muts), 1)
            self.assertIn("!==", muts[0][2])
            rep = mutation_probe.run_mutation_probe(
                base,
                [
                    sys.executable,
                    "-c",
                    "import pathlib,sys; "
                    "sys.exit(0 if '===' in pathlib.Path('util.ts').read_text() else 1)",
                ],
                target_files=["util.ts"],
            )
            self.assertEqual(rep.status, "PASS", rep)
            self.assertEqual(rep.killed, 1)

    def test_go_rust_java_mutation_collection_and_test_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "ok.go").write_text(
                "package main\nfunc eq(a, b int) bool { return a == b }\n", encoding="utf-8"
            )
            (base / "ok_test.go").write_text("package main\n", encoding="utf-8")
            (base / "lib.rs").write_text(
                "pub fn ge(a: i32) -> bool { a >= 10 }\n", encoding="utf-8"
            )
            (base / "App.java").write_text(
                "class App { boolean ok(boolean a, boolean b) { return a && b; } }\n",
                encoding="utf-8",
            )
            self.assertTrue(mutation_probe._is_test_py(Path("ok_test.go")))
            self.assertTrue(mutation_probe._is_test_py(Path("AppTest.java")))
            self.assertIn("!=", mutation_probe._collect_js_mutants(base / "ok.go", 2)[0][2])
            self.assertIn("<", mutation_probe._collect_js_mutants(base / "lib.rs", 2)[0][2])
            self.assertIn("||", mutation_probe._collect_js_mutants(base / "App.java", 2)[0][2])


if __name__ == "__main__":
    unittest.main()
