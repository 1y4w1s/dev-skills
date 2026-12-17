from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import rel_gate  # noqa: E402


class TestRelGate(unittest.TestCase):
    def test_detects_all_eight_release_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "Dockerfile").write_text(
                "FROM python:latest" + chr(10) + "CMD python app.py" + chr(10),
                encoding="utf-8",
            )
            (base / "docker-compose.yml").write_text(
                "services:" + chr(10) + "  app:" + chr(10) + "    image: nginx:latest" + chr(10),
                encoding="utf-8",
            )
            (base / "deploy.yaml").write_text(
                "apiVersion: apps/v1"
                + chr(10)
                + "kind: Deployment"
                + chr(10)
                + "spec:"
                + chr(10)
                + "  template:"
                + chr(10)
                + "    spec:"
                + chr(10)
                + "      containers:"
                + chr(10)
                + "        - name: app"
                + chr(10),
                encoding="utf-8",
            )
            wf = base / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "release.yml").write_text(
                "on:"
                + chr(10)
                + "  release:"
                + chr(10)
                + "    types: [published]"
                + chr(10)
                + "jobs:"
                + chr(10)
                + "  rel:"
                + chr(10)
                + "    steps:"
                + chr(10)
                + "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683"
                + chr(10)
                + "      - run: cosign sign img"
                + chr(10),
                encoding="utf-8",
            )
            (base / "CHANGELOG.md").write_text(
                "# Changelog"
                + chr(10)
                + "## [v1.0.0] - 2026-12-01"
                + chr(10)
                + "### Random"
                + chr(10)
                + "- x"
                + chr(10),
                encoding="utf-8",
            )
            (base / "probe.py").write_text(
                "@app.get("
                + chr(39)
                + "/readyz"
                + chr(39)
                + ")"
                + chr(10)
                + "def readyz():"
                + chr(10)
                + "    return {"
                + chr(39)
                + "status"
                + chr(39)
                + ": "
                + chr(39)
                + "ok"
                + chr(39)
                + "}"
                + chr(10),
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            expected = set(rel_gate.REL_RULE_IDS) - {"REL_DECODE_ERROR", "REL_LOCKFILE_OUT_OF_SYNC"}
            self.assertEqual({f.rule_id for f in rep.findings}, expected)
            gbk = base / "bad.py"
            gbk.write_bytes("# 中文".encode("gbk"))
            rep_gbk = rel_gate.check_path_report(gbk, lang="en")
            self.assertEqual(rep_gbk.status, "UNKNOWN")
            self.assertEqual(rep_gbk.unknowns[0].code, "REL_DECODE_ERROR")

    def test_false_positive_traps_and_clean_release_corpus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "Dockerfile").write_text(
                chr(10).join(
                    [
                        "FROM python:3.12-slim AS builder",
                        "FROM scratch",
                        "FROM builder AS final",
                        "CMD [" + chr(39) + "/app" + chr(39) + "]",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            (base / "deploy.yaml").write_text(
                chr(10).join(
                    [
                        "kind: Deployment",
                        "spec:",
                        "  template:",
                        "    spec:",
                        "      containers:",
                        "        - name: app",
                        "          readinessProbe:",
                        "            httpGet:",
                        "              path: /readyz",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            (base / "CHANGELOG.md").write_text(
                "# Changelog"
                + chr(10)
                + "## [Unreleased]"
                + chr(10)
                + "### Added"
                + chr(10)
                + "- feat"
                + chr(10),
                encoding="utf-8",
            )
            (base / "probe.py").write_text(
                chr(10).join(
                    [
                        "@app.get(" + chr(39) + "/healthz" + chr(39) + ")",
                        "def healthz():",
                        "    return {"
                        + chr(39)
                        + "status"
                        + chr(39)
                        + ": "
                        + chr(39)
                        + "ok"
                        + chr(39)
                        + "}",
                        "@app.get(" + chr(39) + "/readyz" + chr(39) + ")",
                        "def readyz(db):",
                        "    db.execute(" + chr(39) + "SELECT 1" + chr(39) + ")",
                        "    return {"
                        + chr(39)
                        + "status"
                        + chr(39)
                        + ": "
                        + chr(39)
                        + "ready"
                        + chr(39)
                        + "}",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="zh-CN")
            self.assertEqual(rep.status, "PASS", msg=rep)
        self.assertEqual(rel_gate.main(["self-test"]), 0)

    def test_multicontainer_k8s_and_per_step_gha_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "multi.yaml").write_text(
                chr(10).join(
                    [
                        "kind: Deployment",
                        "spec:",
                        "  template:",
                        "    spec:",
                        "      containers:",
                        "        - name: sidecar",
                        "          readinessProbe:",
                        "            httpGet:",
                        "              path: /readyz",
                        "        - name: app",
                        "          image: myorg/app:1.0.0",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            wf = base / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "rel.yml").write_text(
                chr(10).join(
                    [
                        "on:",
                        "  tags: [" + chr(34) + "*" + chr(34) + "]",
                        "jobs:",
                        "  a:",
                        "    steps:",
                        "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
                        "        with:",
                        "          fetch-depth: 0",
                        "  b:",
                        "    steps:",
                        "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="en")
            self.assertEqual(
                {f.rule_id for f in rep.findings},
                {"REL_K8S_MISSING_READINESS", "REL_GHA_SHALLOW_OR_MISSING_TOKEN"},
            )


    def test_rel_lockfile_out_of_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            wf = base / '.github' / 'workflows'
            wf.mkdir(parents=True)
            (wf / 'ci.yml').write_text(
                'jobs:\n  b:\n    steps:\n      - run: npm ci\n', encoding='utf-8'
            )
            rep = rel_gate.check_path_report(base, lang='en')
            self.assertTrue(any(f.rule_id == 'REL_LOCKFILE_OUT_OF_SYNC' for f in rep.findings))

    def test_covector_escaped_headers_and_case_insensitive_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "CHANGELOG.md").write_text(
                "# Changelog\n\n"
                "## \\[2.6.1]\n\n"
                "### What's Changed\n\n- A\n\n"
                "### Security fixes\n\n- B\n\n"
                "## \\[2.6.0]\n\n"
                "### Security fixes\n\n- C\n\n"
                "### New features\n\n- D\n",
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.findings, [])

    def test_conventional_changelog_emoji_and_playground_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "CHANGELOG.md").write_text(
                "# Changelog\n\n"
                "## 5.0.0\n\n"
                "### 🚀 Features\n\n- A\n\n"
                "### Chores\n\n- B\n",
                encoding="utf-8",
            )
            pg = base / "playground" / "demo"
            pg.mkdir(parents=True)
            (pg / "CHANGELOG.md").write_text("# Broken demo changelog\n", encoding="utf-8")
            rep = rel_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.findings, [])

    def test_gha_working_directory_lockfile_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "desktop").mkdir()
            (base / "desktop" / "package-lock.json").write_text("{}", encoding="utf-8")
            wf = base / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "ci.yml").write_text(
                "jobs:\n"
                "  desktop_default:\n"
                "    defaults:\n"
                "      run:\n"
                "        working-directory: desktop\n"
                "    steps:\n"
                "      - run: npm ci\n"
                "  desktop_step:\n"
                "    steps:\n"
                "      - name: Install\n"
                "        run: npm ci\n"
                "        working-directory: desktop\n"
                "  missing_sub:\n"
                "    steps:\n"
                "      - working-directory: web\n"
                "        run: npm ci\n",
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="en")
            lock_hits = [f for f in rep.findings if f.rule_id == "REL_LOCKFILE_OUT_OF_SYNC"]
            self.assertEqual(len(lock_hits), 1)
            self.assertEqual(lock_hits[0].line, 16)

    def test_skips_ast_parse_when_no_ready_route(self) -> None:
        from unittest.mock import patch

        import gate_common

        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain.py"
            plain.write_text(
                "def add(a: int, b: int) -> int:\n    return a + b\n",
                encoding="utf-8",
            )
            with patch.object(
                gate_common, "parse_python_ast", side_effect=AssertionError("should not parse")
            ):
                rep = rel_gate.check_path_report(plain, lang="en")
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(rep.findings, [])


if __name__ == "__main__":
    unittest.main()
