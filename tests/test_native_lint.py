from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import native_lint  # noqa: E402


class TestNativeLint(unittest.TestCase):
    def test_detects_ecosystems_and_reports_missing_runtime_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "Cargo.toml").write_text("[package]\nname='x'\n", encoding="utf-8")
            (base / "tsconfig.json").write_text("{}\n", encoding="utf-8")
            rep_skip = native_lint.run_native_lint(base, which_fn=lambda _b: None)
            self.assertEqual(rep_skip["status"], "SKIPPED_MISSING_RUNTIME")
            self.assertEqual({c["ecosystem"] for c in rep_skip["checks"]}, {"rust", "typescript"})

            rep_fail = native_lint.run_native_lint(
                base,
                which_fn=lambda b: "/bin/" + b,
                runner_fn=lambda cmd, _cwd: subprocess.CompletedProcess(
                    cmd, 1 if cmd[0] == "cargo" else 0, "error[E0001]", ""
                ),
            )
            self.assertEqual(rep_fail["status"], "FAIL")

        self.assertEqual(native_lint.main(["self-test"]), 0)

    def test_empty_dir_require_runtime_exits_3_and_recursive_src_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty"
            empty.mkdir()
            self.assertEqual(native_lint.main(["check", str(empty), "--require-runtime"]), 3)

            nested = Path(tmp) / "nested"
            (nested / "src").mkdir(parents=True)
            (nested / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
            rep = native_lint.run_native_lint(nested, which_fn=lambda _b: None)
            self.assertEqual({c["ecosystem"] for c in rep["checks"]}, {"python"})


if __name__ == "__main__":
    unittest.main()
