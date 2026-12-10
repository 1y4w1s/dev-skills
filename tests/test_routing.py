from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_RE = re.compile(r"[a-z0-9_+-]+")
STOPWORDS = {
    "and",
    "the",
    "for",
    "with",
    "when",
    "does",
    "not",
    "own",
    "see",
    "all",
    "only",
    "from",
    "that",
    "this",
    "into",
    "skill",
    "skills",
    "md",
    "or",
}
ROW_RE = re.compile(
    r"^\|\s*\d+\s*\|\s*[^|]+\(`(?P<key>[^`]+)`\)\s*\|\s*`(?P<status>active|planned)`\s*\|"
    r"\s*(?P<signals>[^|]+)\|\s*(?P<entry>[^|]+)\|$"
)


def _tokens(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if len(t) > 1 and t not in STOPWORDS}


def _parse_router_table(router_text: str) -> dict[str, tuple[str, set[str], str]]:
    routes: dict[str, tuple[str, set[str], str]] = {}
    for line in router_text.splitlines():
        m = ROW_RE.match(line.strip())
        if not m:
            continue
        key = m.group("key").strip()
        status = m.group("status").strip()
        signals = _tokens(m.group("signals"))
        entry = m.group("entry").strip().strip("`")
        routes[key] = (status, signals, entry)
    return routes


def _resolve_route_label(key: str, status: str, entry: str) -> str:
    if status == "planned":
        if "skills/arch/SKILL.md" in entry:
            return "arch"
        return f"planned:{key}"
    if "docs-" in entry:
        return "docs-orchestrator"
    if "ux-design" in entry:
        return "ux-design"
    return key


class TestRouting(unittest.TestCase):
    def test_active_skill_descriptions_do_not_collide_and_router_table_routes_cases(self) -> None:
        active_dirs = (
            "prd",
            "ux-design",
            "arch",
            "frontend",
            "backend",
            "security",
            "storage",
            "testing",
            "ai",
            "release",
            "docs-init",
            "docs-orchestrator",
            "docs-worker",
            "docs-reviewer",
            "docs-audit",
        )
        desc_tokens: dict[str, set[str]] = {}
        for name in active_dirs:
            raw = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            m = re.search(r"^description:\s*(.+)$", raw, re.MULTILINE)
            self.assertIsNotNone(m, f"{name}/SKILL.md missing description")
            desc_tokens[name] = _tokens(m.group(1))

        names = list(desc_tokens.keys())
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = names[i], names[j]
                inter = len(desc_tokens[a] & desc_tokens[b])
                union = len(desc_tokens[a] | desc_tokens[b])
                jaccard = inter / union if union else 0.0
                self.assertLess(jaccard, 0.5, f"High overlap between {a} and {b}: {jaccard:.2f}")

        router_text = (ROOT / "skills" / "router" / "SKILL.md").read_text(encoding="utf-8")
        table = _parse_router_table(router_text)
        self.assertEqual(len(table), 11, "router/SKILL.md must declare all 11 domains")

        cases = json.loads((ROOT / "tests/routing_cases.json").read_text(encoding="utf-8"))["cases"]
        self.assertGreaterEqual(len(cases), 22)
        for case in cases:
            q_toks = _tokens(case["query"])
            scores: dict[str, int] = {}
            for key, (status, sigs, entry) in table.items():
                label = _resolve_route_label(key, status, entry)
                scores[label] = max(scores.get(label, 0), len(q_toks & sigs))
            best = max(scores, key=lambda k: scores[k])
            self.assertEqual(best, case["expected"], f"Query '{case['query']}' -> {best}: {scores}")
            for bad in case["not_expected"]:
                self.assertGreater(scores[case["expected"]], scores.get(bad, 0))
        self.assertIn("PLANNED_DOMAIN_GAP", router_text)
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        import handoff_gate

        m_tpl = re.search(r"`(\| OQ-xx [^`]+\|)`", router_text)
        self.assertIsNotNone(m_tpl)
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            p_prd = Path(tmp) / "prd.md"
            p_arch = Path(tmp) / "arch.md"
            p_prd.write_text(
                "# PRD\n- CAP-01 Core\n" + m_tpl.group(1).replace("OQ-xx", "OQ-01") + "\n",
                encoding="utf-8",
            )
            p_arch.write_text("# Arch\n- CAP-01 -> Svc\n", encoding="utf-8")
            rep = handoff_gate.check_handoff(p_prd, p_arch)
            self.assertEqual(rep["status"], "FAIL")
            self.assertEqual(rep["findings"][0]["rule_id"], "HANDOFF_OPEN_BLOCKER")

    def test_skill_names_match_directory_and_distribution_files_exist(self) -> None:
        self.assertTrue((ROOT / "LICENSE").is_file(), "Missing root LICENSE")
        self.assertTrue((ROOT / "CHANGELOG.md").is_file(), "Missing root CHANGELOG.md")
        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "dev-skills")
        self.assertEqual(plugin["license"], "MIT")
        for skill_md in sorted((ROOT / "skills").glob("*/SKILL.md")):
            raw = skill_md.read_text(encoding="utf-8")
            fm_match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", raw)
            self.assertIsNotNone(fm_match, f"{skill_md} missing YAML frontmatter")
            for fm_line in fm_match.group(1).splitlines():
                kv = re.match(r"^[a-zA-Z0-9_-]+:\s*(.*)$", fm_line)
                if not kv:
                    continue
                val = kv.group(1).strip()
                if val and val[0] not in ('"', "'", "|", ">"):
                    msg = f"{skill_md} unquoted colon breaks strict YAML parsers"
                    self.assertNotIn(": ", val, msg)
                    self.assertFalse(val.endswith(":"), msg)
            m = re.search(r"^name:\s*(.+)$", raw, re.MULTILINE)
            self.assertIsNotNone(m, f"{skill_md} missing name")
            self.assertEqual(m.group(1).strip(), skill_md.parent.name)


if __name__ == "__main__":
    unittest.main()
