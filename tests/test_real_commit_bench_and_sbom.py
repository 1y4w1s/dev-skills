import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import real_commit_bench  # noqa: E402
import sbom_gen  # noqa: E402


class TestRealCommitBenchAndSbom(unittest.TestCase):
    def test_real_commit_bench_extracts_and_scans_anonymized_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample_repo"
            repo.mkdir()
            for cmd in (
                ["git", "init"],
                ["git", "config", "user.email", "t@example.com"],
                ["git", "config", "user.name", "T"],
            ):
                subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
            (repo / "app.py").write_text("import pickle\npickle.loads(b'x')\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "c1"], cwd=repo, check=True, capture_output=True)

            res = real_commit_bench.run_benchmark([repo], commits_per_repo=5, anonymize=True)
            self.assertEqual(res["commits_scanned"], 1)
            self.assertEqual(res["per_repo"][0]["repo"], "repo_1")
            self.assertGreaterEqual(res["total_findings"], 1)
            self.assertIn("SEC_APP_UNSAFE_DESER_OR_EVAL", res["top_rules"])

    def test_sbom_gen_emits_cyclonedx_1_5_for_repo(self) -> None:
        sbom = sbom_gen.generate_sbom(ROOT)
        self.assertEqual(sbom["bomFormat"], "CycloneDX")
        self.assertEqual(sbom["specVersion"], "1.5")
        self.assertEqual(sbom["metadata"]["component"]["name"], "dev-skills")
        names = {c["name"] for c in sbom["components"]}
        self.assertIn("pytest", names)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sbom.json"
            rc = sbom_gen.main([str(ROOT), "--output", str(out)])
            self.assertEqual(rc, 0)
            parsed = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(parsed["bomFormat"], "CycloneDX")


if __name__ == "__main__":
    unittest.main()
