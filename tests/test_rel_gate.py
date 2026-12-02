from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import rel_gate  # noqa: E402

NL = chr(10)


class TestRelGate(unittest.TestCase):
    def test_detects_all_eight_release_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "Dockerfile").write_text(
                "FROM python:latest" + NL + "CMD python app.py" + NL,
                encoding="utf-8",
            )
            (base / "docker-compose.yml").write_text(
                "services:" + NL + "  app:" + NL + "    image: nginx:latest" + NL,
                encoding="utf-8",
            )
            (base / "deploy.yaml").write_text(
                "apiVersion: apps/v1"
                + NL
                + "kind: Deployment"
                + NL
                + "spec:"
                + NL
                + "  template:"
                + NL
                + "    spec:"
                + NL
                + "      containers:"
                + NL
                + "        - name: app"
                + NL,
                encoding="utf-8",
            )
            wf = base / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "release.yml").write_text(
                "on:"
                + NL
                + "  release:"
                + NL
                + "    types: [published]"
                + NL
                + "jobs:"
                + NL
                + "  rel:"
                + NL
                + "    steps:"
                + NL
                + "      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683"
                + NL
                + "      - run: cosign sign img"
                + NL,
                encoding="utf-8",
            )
            (base / "CHANGELOG.md").write_text(
                "# Changelog"
                + NL
                + "## [v1.0.0] - 2026-12-01"
                + NL
                + "### Random"
                + NL
                + "- x"
                + NL,
                encoding="utf-8",
            )
            (base / "probe.py").write_text(
                "@app.get("
                + chr(39)
                + "/readyz"
                + chr(39)
                + ")"
                + NL
                + "def readyz():"
                + NL
                + "    return {"
                + chr(39)
                + "status"
                + chr(39)
                + ": "
                + chr(39)
                + "ok"
                + chr(39)
                + "}"
                + NL,
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            expected = set(rel_gate.REL_RULE_IDS) - {"REL_DECODE_ERROR"}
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
                NL.join(
                    [
                        "FROM python:3.12-slim AS builder",
                        "FROM scratch",
                        "FROM builder AS final",
                        "CMD [" + chr(39) + "/app" + chr(39) + "]",
                    ]
                )
                + NL,
                encoding="utf-8",
            )
            (base / "deploy.yaml").write_text(
                NL.join(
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
                + NL,
                encoding="utf-8",
            )
            (base / "CHANGELOG.md").write_text(
                "# Changelog" + NL + "## [Unreleased]" + NL + "### Added" + NL + "- feat" + NL,
                encoding="utf-8",
            )
            (base / "probe.py").write_text(
                NL.join(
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
                + NL,
                encoding="utf-8",
            )
            rep = rel_gate.check_path_report(base, lang="zh-CN")
            self.assertEqual(rep.status, "PASS", msg=rep)
        self.assertEqual(rel_gate.main(["self-test"]), 0)


if __name__ == "__main__":
    unittest.main()
