from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN_RE = re.compile(r"[a-z0-9_+-]+")
STOPWORDS = {
    "and", "the", "for", "with", "when", "does", "not", "own", "see", "all",
    "only", "from", "that", "this", "into", "skill", "skills", "md", "or",
}


def _tokens(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if len(t) > 1 and t not in STOPWORDS}


class TestRouting(unittest.TestCase):
    def test_active_skill_descriptions_do_not_collide_and_route_cases(self) -> None:
        active_dirs = ("prd", "ux-design", "arch", "frontend", "backend", "docs-orchestrator")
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

        cases = json.loads((ROOT / "tests/routing_cases.json").read_text(encoding="utf-8"))[
            "cases"
        ]
        for case in cases:
            q_toks = _tokens(case["query"])
            scores = {name: len(q_toks & toks) for name, toks in desc_tokens.items()}
            best = max(scores, key=lambda k: scores[k])
            self.assertEqual(best, case["expected"], f"Query routed to {best}: {scores}")
            for bad in case["not_expected"]:
                self.assertGreater(scores[case["expected"]], scores[bad])


if __name__ == "__main__":
    unittest.main()
