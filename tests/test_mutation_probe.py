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


if __name__ == "__main__":
    unittest.main()
