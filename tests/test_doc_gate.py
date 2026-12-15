from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import doc_gate  # noqa: E402


def _seed_clean_repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def run():\n    return True\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")
    (tmp_path / "docs" / "architecture").mkdir(parents=True)
    (tmp_path / "docs" / "INDEX.md").write_text(
        "# Index\n\n- [Overview](architecture/overview.md)\n",
        encoding="utf-8",
    )
    # gate-ignore: SEC_AI_AUTONOMOUS_CONFIG_WRITE expires=2027-12-31
    (tmp_path / "docs" / "architecture" / "overview.md").write_text(
        "---\n"
        "doc_type: architecture\n"
        "status: active\n"
        "source_files:\n"
        "  - src/app.py\n"
        "  - .github/workflows/ci.yml\n"
        "---\n\n"
        "# Overview\n\n"
        "Current runtime entry lives in `src/app.py`. Syntax: `[label](relative/path.md)`.\n",
        encoding="utf-8",
    )
    return tmp_path


class TestDocGate(unittest.TestCase):
    def test_clean_repo_passes_both_locales_and_preserves_dotfile_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            self.assertEqual(
                doc_gate.normalize_rel_path(".github/workflows/ci.yml"),
                ".github/workflows/ci.yml",
            )
            self.assertEqual(doc_gate.normalize_rel_path("./src\\app.py"), "src/app.py")
            self.assertEqual(doc_gate.check_repo(repo, lang="zh-CN"), [])
            self.assertEqual(doc_gate.check_repo(repo, lang="en"), [])

    def test_adversarial_clean_markdown_zero_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / "docs" / "api_(v2).md").write_text(
                "---\ndoc_type: reference\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n# API v2\n",
                encoding="utf-8",
            )
            (repo / "docs" / "my guide.md").write_text(
                "---\ndoc_type: guide\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n# My Guide\n",
                encoding="utf-8",
            )
            (repo / "docs" / "INDEX.md").write_text(
                "# Index\n\n"
                "- [Overview](architecture/overview.md)\n"
                "- [API v2](api_(v2).md)\n"
                "- [My Guide](<my guide.md>)\n"
                "- [My Guide Encoded](my%20guide.md)\n",
                encoding="utf-8",
            )
            # gate-ignore: SEC_AI_AUTONOMOUS_CONFIG_WRITE expires=2027-12-31
            (repo / "docs" / "architecture" / "overview.md").write_text(
                "---\n"
                "doc_type: architecture\n"
                "status: active\n"
                "source_files:\n"
                "  - .github/workflows/ci.yml\n"
                "---\n\n"
                "# Overview\n\n"
                "Sentinel is `TBD` by design, and ``nested `TODO` code`` is literal.\n\n"
                "<!-- [commented link](missing.md) TBD -->\n\n"
                "~~~\n"
                "TBD inside tilde fence\n"
                "[ignored](nope.md)\n"
                "~~~\n\n"
                "```\n"
                "TBD inside backtick fence\n"
                "```\n",
                encoding="utf-8",
            )
            self.assertEqual(doc_gate.check_repo(repo, lang="zh-CN"), [])
            self.assertEqual(doc_gate.check_repo(repo, lang="en"), [])

    def test_detects_missing_local_image_link_and_allows_existing_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            img = repo / "docs" / "architecture" / "ok.png"
            img.write_bytes(b"PNG")
            overview = repo / "docs" / "architecture" / "overview.md"
            overview.write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n"
                "![ok](ok.png)\n![broken](missing.png)\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(repo, lang="en")
            self.assertEqual(
                [(f.rule_id, f.detail) for f in findings],
                [("BROKEN_LINK", "missing.png")],
            )

    def test_detects_frontmatter_missing_invalid_doc_type_and_index_too_long(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / "docs" / "no_meta.md").write_text("# No Frontmatter\n", encoding="utf-8")
            (repo / "docs" / "bad_type.md").write_text(
                "---\ndoc_type: blogpost\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n# Bad\n",
                encoding="utf-8",
            )
            filler = "\n".join(f"line {i}" for i in range(10))
            (repo / "docs" / "INDEX.md").write_text(
                "# Index\n\n"
                "- [Overview](architecture/overview.md)\n"
                "- [No Meta](no_meta.md)\n"
                "- [Bad Type](bad_type.md)\n\n"
                f"{filler}\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(repo, lang="en", max_index_lines=5)
            rule_ids = {f.rule_id for f in findings}
            self.assertEqual(
                rule_ids,
                {"INDEX_TOO_LONG", "FRONTMATTER_MISSING", "INVALID_DOC_TYPE"},
            )

    def test_detects_orphan_broken_source_and_broken_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / "docs" / "orphan.md").write_text(
                "---\ndoc_type: guide\nstatus: active\n"
                "source_files: [src/missing.py]\n---\n\n"
                "See [missing](architecture/nope.md).\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(repo, lang="zh-CN")
            rule_ids = {f.rule_id for f in findings}
            self.assertEqual(rule_ids, {"ORPHAN_DOC", "BROKEN_SOURCE_FILE", "BROKEN_LINK"})

    def test_detects_chronicle_log_and_placeholder_per_locale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            overview = repo / "docs" / "architecture" / "overview.md"
            overview.write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n"
                "## 2026-11-27 修改记录\n\n今天我们修改了入口，细节 TBD。\n",
                encoding="utf-8",
            )
            zh_rules = {f.rule_id for f in doc_gate.check_repo(repo, lang="zh-CN")}
            self.assertIn("CHRONICLE_LOG", zh_rules)
            self.assertIn("PLACEHOLDER_LEFT", zh_rules)

            overview.write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n"
                "## Day 1\n\nToday we tried rewriting the parser.\n",
                encoding="utf-8",
            )
            en_rules = {f.rule_id for f in doc_gate.check_repo(repo, lang="en")}
            self.assertIn("CHRONICLE_LOG", en_rules)

    def test_affected_maps_windows_and_posix_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            self.assertEqual(
                doc_gate.find_affected_docs(repo, [r"src\app.py"]),
                ["docs/architecture/overview.md"],
            )
            self.assertEqual(
                doc_gate.find_affected_docs(repo, [".github/workflows/ci.yml"]),
                ["docs/architecture/overview.md"],
            )
            self.assertEqual(doc_gate.find_affected_docs(repo, ["src/other.py"]), [])

    def test_record_failures_preserves_history_and_trips_circuit_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "docs" / "failures.md"
            sample = [
                {
                    "rule_id": "CHRONICLE_LOG",
                    "severity": "error",
                    "file": "docs/architecture/overview.md",
                    "line": 8,
                    "message": "chronicle",
                    "detail": "## 2026-11-27 log",
                }
            ]
            r1 = doc_gate.record_failures(ledger, sample, max_retries=2)
            r2 = doc_gate.record_failures(ledger, sample, max_retries=2)
            r3 = doc_gate.record_failures(ledger, sample, max_retries=2)
            self.assertFalse(r1["circuit_breaker_tripped"])
            self.assertFalse(r2["circuit_breaker_tripped"])
            self.assertTrue(r3["circuit_breaker_tripped"])
            text = ledger.read_text(encoding="utf-8")
            self.assertIn("| `CHRONICLE_LOG` | docs/architecture/overview.md | 3 |", text)
            self.assertIn("## Event History", text)
            self.assertIn("(hit #1):", text)
            self.assertIn("(hit #3):", text)

    def test_cli_check_json_exits_nonzero_on_violation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / "docs" / "INDEX.md").unlink()
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = doc_gate.main(["check", str(repo), "--lang", "en", "--format", "json"])
            self.assertEqual(code, 1)
            out = json.loads(buf.getvalue())
            self.assertFalse(out["passed"])
            self.assertEqual(out["findings"][0]["rule_id"], "INDEX_MISSING")

    def test_lowercase_index_md_is_recognized_without_self_orphan_or_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            idx_upper = repo / "docs" / "INDEX.md"
            content = idx_upper.read_text(encoding="utf-8")
            idx_upper.unlink()
            (repo / "docs" / "index.md").write_text(
                content + "- [Missing](missing.md)\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(repo, lang="zh-CN")
            self.assertEqual(
                [(f.rule_id, f.file, f.detail) for f in findings],
                [("BROKEN_LINK", "docs/index.md", "missing.md")],
            )

    def test_exclude_paths_and_frontmatter_modes_isolate_frozen_archives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / "docs" / "archive").mkdir()
            (repo / "docs" / "archive" / "old.md").write_text(
                "# Old\n\nSee [gone](nope.md) TODO\n",
                encoding="utf-8",
            )
            (repo / "docs" / "legacy_stamped.md").write_text(
                "# Legacy\n\n> updated 2026-11-29 · abc1234\n\nActive note.\n",
                encoding="utf-8",
            )
            (repo / "docs" / "INDEX.md").write_text(
                "# Index\n\n"
                "- [Overview](architecture/overview.md)\n"
                "- [Legacy](legacy_stamped.md)\n",
                encoding="utf-8",
            )
            self.assertEqual(
                doc_gate.check_repo(
                    repo,
                    lang="zh-CN",
                    exclude_paths=["archive"],
                    frontmatter_mode="compat",
                ),
                [],
            )
            strict_rules = {
                f.rule_id
                for f in doc_gate.check_repo(
                    repo,
                    lang="zh-CN",
                    exclude_paths=["docs/archive"],
                    frontmatter_mode="strict",
                )
            }
            self.assertEqual(strict_rules, {"FRONTMATTER_MISSING"})

    def test_negated_placeholder_prose_is_not_flagged_while_real_placeholder_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            overview = repo / "docs" / "architecture" / "overview.md"
            overview.write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n"
                "# Overview\n\n"
                "停手项（非 active TODO）且以下不得再列 active TODO; no active TODO here.\n",
                encoding="utf-8",
            )
            self.assertEqual(doc_gate.check_repo(repo, lang="zh-CN"), [])
            self.assertEqual(doc_gate.check_repo(repo, lang="en"), [])

            overview.write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n"
                "# Overview\n\n"
                "TODO: fill in real architecture.\n",
                encoding="utf-8",
            )
            self.assertEqual(
                [f.rule_id for f in doc_gate.check_repo(repo, lang="zh-CN")],
                ["PLACEHOLDER_LEFT"],
            )

    def test_tracked_only_catches_untracked_link_and_respects_gitignore_and_prefixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / ".gitignore").write_text("docs/local_note.md\n", encoding="utf-8")
            (repo / "docs" / "local_note.md").write_text("# Local\n", encoding="utf-8")
            (repo / "research").mkdir()
            (repo / "research" / "scratch.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "untracked.py").write_text("y = 2\n", encoding="utf-8")
            overview = repo / "docs" / "architecture" / "overview.md"
            overview.write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src/app.py]\n---\n\n"
                "# Overview\n\n"
                "- [Local](../local_note.md)\n"
                "- [Research](../../research/scratch.py)\n"
                "- [Untracked](../../untracked.py)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(
                [
                    "git",
                    "add",
                    ".gitignore",
                    "docs/INDEX.md",
                    "docs/architecture/overview.md",
                    "src/app.py",
                ],
                cwd=repo,
                check=True,
            )

            # Default mode checks disk -> all 3 link targets exist -> 0 BROKEN_LINK.
            default_broken = [
                f for f in doc_gate.check_repo(repo, lang="zh-CN") if f.rule_id == "BROKEN_LINK"
            ]
            self.assertEqual(default_broken, [])

            # --tracked-only catches untracked files while honoring .gitignore.
            tracked_details = {
                f.detail
                for f in doc_gate.check_repo(repo, lang="zh-CN", tracked_only=True)
                if f.rule_id == "BROKEN_LINK"
            }
            self.assertEqual(tracked_details, {"../../research/scratch.py", "../../untracked.py"})

            # --ignore-link-prefix skips research/ while still flagging untracked.py.
            filtered_details = {
                f.detail
                for f in doc_gate.check_repo(
                    repo,
                    lang="zh-CN",
                    tracked_only=True,
                    ignore_link_prefixes=["research"],
                )
                if f.rule_id == "BROKEN_LINK"
            }
            self.assertEqual(filtered_details, {"../../untracked.py"})

    def test_status_validation_case_insensitive_placeholder_and_compat_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "INDEX.md").write_text(
                "# Index\n- [Bad](bad.md)\n- [Compat](compat.md)\n",
                encoding="utf-8",
            )
            (root / "docs" / "bad.md").write_text(
                "---\ndoc_type: plan\nstatus: bogus\nsource_files: []\n---\n\n"
                "# Bad\n\nLeave todo: fix later.\n",
                encoding="utf-8",
            )
            compat_lines = ["<!-- header -->"] * 12 + [
                "# Compat Doc",
                "",
                "> updated 2026-11-30 · v0.1.0",
                "",
                "Clean body.",
            ]
            (root / "docs" / "compat.md").write_text(
                "\n".join(compat_lines) + "\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(root, lang="en", frontmatter_mode="compat")
            by_file = {(f.file, f.rule_id) for f in findings}
            self.assertIn(("docs/bad.md", "INVALID_STATUS"), by_file)
            self.assertIn(("docs/bad.md", "PLACEHOLDER_LEFT"), by_file)
            self.assertNotIn(("docs/compat.md", "FRONTMATTER_MISSING"), by_file)

    def test_tracked_only_rejects_untracked_source_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            (root / "src").mkdir()
            (root / "src" / "untracked.py").write_text("x = 1\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "INDEX.md").write_text("# Index\n- [A](a.md)\n", encoding="utf-8")
            (root / "docs" / "a.md").write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files:\n  - src/untracked.py\n---\n# A\n",
                encoding="utf-8",
            )
            subprocess.run(
                ["git", "add", "docs/INDEX.md", "docs/a.md"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            findings_untracked = doc_gate.check_repo(root, lang="en", tracked_only=True)
            self.assertEqual(
                [(f.file, f.rule_id) for f in findings_untracked],
                [("docs/a.md", "BROKEN_SOURCE_FILE")],
            )

    def test_dir_source_dir_index_gbk_none_mode_profile_and_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            docs = base / "docs"
            sub = docs / "guide"
            sub.mkdir(parents=True)
            (base / "src.py").write_text("x = 1\n", encoding="utf-8")
            (docs / "INDEX.md").write_text("- [A](guide/a.md)\n", encoding="utf-8")
            (sub / "a.md").write_text(
                "---\ndoc_type: plan\nstatus: draft\nsource_files: [docs/guide]\n---\n"
                "# Draft PRD\n",
                encoding="utf-8",
            )
            res_dir_src = doc_gate.check_repo(base, lang="zh-CN")
            self.assertEqual([f.rule_id for f in res_dir_src], ["BROKEN_SOURCE_FILE"])

            res_none = doc_gate.check_repo(base, lang="zh-CN", frontmatter_mode="none")
            self.assertEqual(res_none, [])

            res_prd = doc_gate.check_repo(
                base, lang="zh-CN", frontmatter_mode="none", profile="prd"
            )
            self.assertTrue(any(f.rule_id == "DOC_PROFILE_MISSING" for f in res_prd))

            (docs / "INDEX.md").write_text("- [Root](./)\n", encoding="utf-8")
            res_root = doc_gate.check_repo(base, lang="zh-CN", frontmatter_mode="none")
            self.assertTrue(any(f.rule_id == "ORPHAN_DOC" for f in res_root))

            (docs / "INDEX.md").write_text("- [Guide](guide/)\n", encoding="utf-8")
            (sub / "a.md").unlink()
            (sub / "bom.md").write_bytes(
                (
                    "\ufeff---\ndoc_type: guide\nstatus: active\nsource_files: [src.py]\n---\n# B\n"
                ).encode("utf-8")
            )
            res_dir_link = doc_gate.check_repo(base, lang="zh-CN")
            self.assertTrue(any(f.rule_id == "ORPHAN_DOC" for f in res_dir_link))
            (docs / "INDEX.md").write_text("- [B](guide/bom.md)\n", encoding="utf-8")
            res_bom = doc_gate.check_repo(base, lang="zh-CN")
            self.assertEqual(res_bom, [])

            (sub / "a.md").write_text(
                "---\ndoc_type: plan\nstatus: draft\nsource_files: [src.py]\n---\n"
                "# Incomplete PRD\n",
                encoding="utf-8",
            )
            res_prd_bad = doc_gate.check_repo(base, lang="zh-CN", profile="prd")
            self.assertTrue(any(f.rule_id == "DOC_PROFILE_MISSING" for f in res_prd_bad))

            ledger = docs / "failures.md"
            ledger.write_text("# Failure Ledger\n\n> Owner note: keep this\n", encoding="utf-8")
            doc_gate.record_failures(
                ledger, [{"rule_id": "R1", "file": "a.md", "detail": "d"}], max_retries=2
            )
            self.assertIn("> Owner note: keep this", ledger.read_text(encoding="utf-8"))

            bad_json = base / "bad_shape.json"
            bad_json.write_text("[1, 2, 3]", encoding="utf-8")
            self.assertEqual(
                doc_gate.main(["record-failure", str(base), "--input", str(bad_json)]), 2
            )

        self.assertEqual(doc_gate.main(["self-test"]), 0)

    def test_inline_ignore_and_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            docs = base / "docs"
            docs.mkdir()
            (base / "src.py").write_text("x = 1\n", encoding="utf-8")
            (docs / "INDEX.md").write_text("- [A](a.md)\n", encoding="utf-8")
            (docs / "a.md").write_text(
                "---\ndoc_type: guide\nstatus: active\nsource_files: [src.py]\n---\n"
                "# A\n<!-- gate-ignore: BROKEN_LINK -->\n[missing](nope.md)\n",
                encoding="utf-8",
            )
            self.assertEqual(doc_gate.check_repo(base, lang="en"), [])

            (docs / "b.md").write_text("# Legacy unindexed doc\n", encoding="utf-8")
            bl = base / "doc-baseline.json"
            self.assertEqual(doc_gate.main(["check", str(base), "--write-baseline", str(bl)]), 0)
            self.assertEqual(doc_gate.main(["check", str(base), "--baseline", str(bl)]), 0)
            (docs / "c.md").write_text("# New unindexed doc\n", encoding="utf-8")
            self.assertEqual(doc_gate.main(["check", str(base), "--baseline", str(bl)]), 1)
            self.assertEqual(
                doc_gate.main(["check", str(base / "nope_root"), "--write-baseline", str(bl)]), 2
            )

    def test_profile_rejects_mismatched_doc_type_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            docs = base / "docs"
            docs.mkdir()
            (base / "src.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
            (docs / "INDEX.md").write_text("- [PRD](prd.md)\n", encoding="utf-8")
            (docs / "prd.md").write_text(
                "---\ndoc_type: architecture\nstatus: active\nsource_files: [src.py]\n---\n# PRD\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(base, lang="en", profile="prd")
            self.assertTrue(any(f.rule_id == "DOC_PROFILE_MISSING" for f in findings))
            self.assertTrue(any("doc_type=plan" in f.detail for f in findings))
            (docs / "arch.md").write_text(
                "---\ndoc_type: architecture\nstatus: active\n"
                "source_files: [src.py]\n---\n# Arch\n",
                encoding="utf-8",
            )
            (docs / "INDEX.md").write_text("- [PRD](prd.md)\n- [Arch](arch.md)\n", encoding="utf-8")
            arch_findings = [
                f
                for f in doc_gate.check_repo(base, lang="en", profile="prd")
                if f.file == "docs/arch.md"
            ]
            self.assertEqual(arch_findings, [])

    def test_ref_links_char_budget_unclosed_quote_arch_profile_and_baseline_fail_closed(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            docs = base / "docs"
            docs.mkdir()
            (base / "src.py").write_text("x = 1\n", encoding="utf-8")
            (docs / "INDEX.md").write_text("- [G][gref]\n[gref]: guide.md\n", encoding="utf-8")
            (docs / "guide.md").write_text(
                "---\ndoc_type: guide\nstatus: active\nsource_files: [src.py]\n---\n# Guide\n",
                encoding="utf-8",
            )
            self.assertEqual(doc_gate.check_repo(base, lang="en"), [])
            self.assertTrue(
                any(
                    f.rule_id == "INDEX_TOO_LONG"
                    for f in doc_gate.check_repo(base, lang="en", max_index_chars=10)
                )
            )
            self.assertTrue(
                any(
                    f.rule_id == "DOC_PROFILE_MISSING"
                    for f in doc_gate.check_repo(base, lang="en", profile="architecture")
                )
            )
            (docs / "badq.md").write_text(
                "---\ndoc_type: "
                + chr(39)
                + "guide\nstatus: active\nsource_files: [src.py]\n---\n# BadQ\n",
                encoding="utf-8",
            )
            (docs / "INDEX.md").write_text("- [G](guide.md)\n- [B](badq.md)\n", encoding="utf-8")
            self.assertTrue(
                any(
                    f.rule_id == "FRONTMATTER_MISSING" and "unclosed quote" in f.detail
                    for f in doc_gate.check_repo(base, lang="en")
                )
            )
            (docs / "badq.md").unlink()
            (docs / "gbk.md").write_bytes("# 中文".encode("gbk"))
            self.assertEqual(
                doc_gate.main(["check", str(base), "--write-baseline", str(base / "bl.json")]), 2
            )
            ledger_dir = base / "ledger_dir"
            ledger_dir.mkdir()
            rep_json = base / "rep.json"
            rep_json.write_text("{'findings': []}".replace(chr(39), chr(34)), encoding="utf-8")
            self.assertEqual(
                doc_gate.main(
                    [
                        "record-failure",
                        str(base),
                        "--input",
                        str(rep_json),
                        "--ledger",
                        "ledger_dir",
                    ]
                ),
                2,
            )

    def test_tightened_prd_and_ux_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            docs = base / "docs"
            (docs / "plans").mkdir(parents=True)
            (docs / "ux").mkdir(parents=True)
            (docs / "INDEX.md").write_text(
                "# Index"
                + chr(10)
                + "- [PRD](plans/p.md)"
                + chr(10)
                + "- [UX](ux/design.md)"
                + chr(10),
                encoding="utf-8",
            )
            (docs / "plans" / "p.md").write_text(
                "---"
                + chr(10)
                + "doc_type: plan"
                + chr(10)
                + "status: active"
                + chr(10)
                + "source_files: []"
                + chr(10)
                + "---"
                + chr(10)
                + "# PRD"
                + chr(10)
                + "## Non-Goals"
                + chr(10)
                + "CAP-X"
                + chr(10)
                + "PRD-X"
                + chr(10)
                + "## Open Questions"
                + chr(10)
                + "| OQ-01 | Q | pending |"
                + chr(10),
                encoding="utf-8",
            )
            (docs / "ux" / "design.md").write_text(
                "---"
                + chr(10)
                + "doc_type: guide"
                + chr(10)
                + "status: draft"
                + chr(10)
                + "source_files: []"
                + chr(10)
                + "---"
                + chr(10)
                + "# UX Spec"
                + chr(10)
                + "Surface Mode: Operate"
                + chr(10)
                + "OKLCH contrast >=4.5:1"
                + chr(10)
                + "| State | Rule |"
                + chr(10)
                + "|---|---|"
                + chr(10)
                + "| 6-state | all |"
                + chr(10),
                encoding="utf-8",
            )
            prd_f = doc_gate.check_repo(base, lang="en", profile="prd")
            self.assertTrue(any("OQ-xx" in f.detail for f in prd_f))
            self.assertTrue(any("CAP-xx" in f.detail for f in prd_f))
            self.assertTrue(any("INV-" in f.detail for f in prd_f))
            ux_f = doc_gate.check_repo(base, lang="en", profile="ux")
            self.assertEqual(ux_f, [])



    def test_record_failure_shard_avoids_conflicts_and_passes_doc_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            docs = repo / "docs"
            docs.mkdir()
            (docs / "INDEX.md").write_text("# Index\n", encoding="utf-8")
            rep_fp = repo / "rep.json"
            rep_fp.write_text(
                json.dumps(
                    {
                        "findings": [
                            {"rule_id": "BE_01", "file": "auth/login.py", "line": 3, "detail": "x"}
                        ]
                    }
                ),
                encoding="utf-8",
            )
            rc = doc_gate.main([
                "record-failure", str(repo), "--input", str(rep_fp), "--shard", "auto"
            ])
            self.assertEqual(rc, 0)
            self.assertTrue((docs / "failures" / "auth.md").is_file())
            self.assertEqual(doc_gate.check_repo(repo, lang="en"), [])

    def test_cli_accepts_docs_dir_and_single_md_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / 'README.md').write_text(
                '---\ndoc_type: guide\nstatus: active\nsource_files: [src/app.py]\n---\n\n'
                '# README\n\nSee [Overview](docs/architecture/overview.md).\n',
                encoding='utf-8',
            )
            (repo / 'docs' / 'orphan.md').write_text(
                '---\ndoc_type: guide\nstatus: active\nsource_files: [src/app.py]\n---\n\n'
                '# Orphan\n',
                encoding='utf-8',
            )
            buf_dir = io.StringIO()
            with redirect_stdout(buf_dir):
                rc_dir = doc_gate.main(
                    ['check', str(repo / 'docs'), '--lang', 'en', '--format', 'json']
                )
            self.assertEqual(rc_dir, 1)
            dir_out = json.loads(buf_dir.getvalue())
            self.assertEqual([f['rule_id'] for f in dir_out['findings']], ['ORPHAN_DOC'])

            buf_ok = io.StringIO()
            with redirect_stdout(buf_ok):
                rc_ok = doc_gate.main([
                    'check',
                    str(repo / 'docs' / 'architecture' / 'overview.md'),
                    '--lang',
                    'en',
                    '--format',
                    'json',
                ])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(json.loads(buf_ok.getvalue())['passed'])

            buf_readme = io.StringIO()
            with redirect_stdout(buf_readme):
                rc_readme = doc_gate.main(
                    ['check', str(repo / 'README.md'), '--lang', 'en', '--format', 'json']
                )
            self.assertEqual(rc_readme, 0)
            self.assertTrue(json.loads(buf_readme.getvalue())['passed'])

            buf_orphan = io.StringIO()
            with redirect_stdout(buf_orphan):
                rc_orphan = doc_gate.main([
                    'check',
                    str(repo / 'docs' / 'orphan.md'),
                    '--lang',
                    'en',
                    '--format',
                    'json',
                ])
            self.assertEqual(rc_orphan, 1)
            orphan_out = json.loads(buf_orphan.getvalue())
            self.assertEqual([f['rule_id'] for f in orphan_out['findings']], ['ORPHAN_DOC'])


    def test_broken_symbol_ref_and_sync_doc_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "src").mkdir()
            (base / "src" / "app.py").write_text("def real_fn():\n    return 1\n", encoding="utf-8")
            docs = base / "docs"
            docs.mkdir()
            (docs / "INDEX.md").write_text("# Index\n- [Arch](arch.md)\n", encoding="utf-8")
            (docs / "arch.md").write_text(
                "---\ndoc_type: architecture\nstatus: active\nlang: en\n"
                "source_files:\n  - src/app.py\n---\n"
                "# Arch\n\n> updated 2026-12-04 · v0.4.0\n\nCalls `real_fn()` and `ghost_fn()`.\n"
                "Proposal Name: `planned_fn()`\n"
                "\u65b9\u6848\u540d: `draft_hook()`\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(base, lang="en")
            sym_hits = [f for f in findings if f.rule_id == "DOC_BROKEN_SYMBOL_REF"]
            self.assertEqual(len(sym_hits), 1)
            self.assertIn("ghost_fn()", sym_hits[0].detail)

    def test_tracked_only_chinese_paths_and_missing_outside_links(self) -> None:
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            docs = repo / "docs"
            docs.mkdir()
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "core.quotepath", "true"],
                cwd=repo, check=True, capture_output=True,
            )
            zh_doc = docs / "中文说明.md"
            zh_doc.write_text(
                "---\ndoc_type: guide\nstatus: active\nlang: zh-CN\n"
                + "source_files: []\n---\n# 中文\n\n[Out](../../missing_outside.md)\n",
                encoding="utf-8",
            )
            (docs / "INDEX.md").write_text("# Index\n- [中文](中文说明.md)\n", encoding="utf-8")
            subprocess.run(
                ["git", "add", "docs/INDEX.md", "docs/中文说明.md"],
                cwd=repo, check=True, capture_output=True,
            )
            tracked = doc_gate._git_tracked_files(repo)
            self.assertIn("docs/中文说明.md", tracked)
            findings = doc_gate.check_repo(repo, lang="zh-CN", tracked_only=True)
            self.assertTrue(any(f.rule_id == "BROKEN_LINK" for f in findings), findings)

    def test_reads_dev_skills_json_exclude_and_lowercase_index_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _seed_clean_repo(Path(tmp))
            (repo / ".dev-skills.json").write_text(
                json.dumps({"exclude": ["docs/archive"]}), encoding="utf-8"
            )
            (repo / "docs" / "archive").mkdir()
            (repo / "docs" / "archive" / "old.md").write_text("# Old TODO\n", encoding="utf-8")
            idx_upper = repo / "docs" / "INDEX.md"
            idx_text = idx_upper.read_text(encoding="utf-8")
            idx_upper.unlink()
            (repo / "docs" / "index.md").write_text(idx_text, encoding="utf-8")
            (repo / "docs" / "orphan.md").write_text(
                "---\ndoc_type: guide\nstatus: active\nsource_files: [src/app.py]\n---\n# O\n",
                encoding="utf-8",
            )
            findings = doc_gate.check_repo(repo, lang="en")
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].rule_id, "ORPHAN_DOC")
            self.assertIn("docs/index.md", findings[0].message)

if __name__ == "__main__":
    unittest.main()
