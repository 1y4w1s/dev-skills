from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ai_gate  # noqa: E402


class TestAiGate(unittest.TestCase):
    def test_detects_all_eight_ai_rules(self) -> None:
        bad_py = chr(10).join(
            [
                "import json",
                "from openai import OpenAI",
                "client = OpenAI()",
                "def run(store, user_q: str):",
                "    docs = store.similarity_search(user_q, k=5)",
                "    while True:",
                "        resp = client.chat.completions.create("
                'model="gpt-5", system=f"Hi {user_q}", messages=[])',
                "        _ = json.loads(resp.choices[0].message.content)",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            p = base / "bad_agent.py"
            p.write_text(bad_py, encoding="utf-8")
            req = base / "requirements.txt"
            req.write_text("litellm>=1.0.0" + chr(10), encoding="utf-8")
            rep = ai_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "FAIL")
            expected = set(ai_gate.AI_RULE_IDS) - {
                "AI_DECODE_ERROR",
                "AI_PROMPT_USER_INJECTION_DELIM",
            }
            self.assertEqual({f.rule_id for f in rep.findings}, expected)
            gbk = base / "gbk.py"
            gbk.write_bytes("# 中文".encode("gbk"))
            rep_gbk = ai_gate.check_path_report(gbk, lang="en")
            self.assertEqual(rep_gbk.status, "UNKNOWN")
            self.assertEqual(rep_gbk.unknowns[0].code, "AI_DECODE_ERROR")

    def test_clean_client_timeout_reasoning_tokens_and_self_test(self) -> None:
        good_py = chr(10).join(
            [
                "import json",
                "from openai import OpenAI",
                "client = OpenAI(timeout=30.0)",
                "def run(store, q: str, tid: str):",
                '    _ = store.similarity_search(q, filter={"tenant_id": tid})',
                "    resp = client.chat.completions.create("
                'model="o3", max_completion_tokens=256, messages=[])',
                "    try:",
                "        return json.loads(resp.choices[0].message.content)",
                "    except json.JSONDecodeError:",
                "        return {}",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "good_agent.py"
            p.write_text(good_py, encoding="utf-8")
            self.assertEqual(ai_gate.check_path_report(p, lang="zh-CN").status, "PASS")
        self.assertEqual(ai_gate.main(["self-test"]), 0)

    def test_adversarial_bypasses_and_system_role_injection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            py = base / "evade.py"
            py.write_text(
                chr(10).join(
                    [
                        "import json",
                        "from openai import OpenAI",
                        "# single_tenant",
                        "client = OpenAI(timeout=10.0)",
                        "def run(store, user_q: str):",
                        "    _ = store.similarity_search(user_q)",
                        "    resp = client.chat.completions.create(",
                        "        model=" + chr(34) + "gpt-5" + chr(34) + ",",
                        "        max_completion_tokens=128,",
                        "        messages=[{"
                        + chr(34)
                        + "role"
                        + chr(34)
                        + ": "
                        + chr(34)
                        + "system"
                        + chr(34)
                        + ", "
                        + chr(34)
                        + "content"
                        + chr(34)
                        + ": f"
                        + chr(34)
                        + "{user_q}"
                        + chr(34)
                        + "}],",
                        "    )",
                        "    try:",
                        "        return json.loads(resp.choices[0].message.content)",
                        "    finally:",
                        "        pass",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            rep_py = ai_gate.check_path_report(py, lang="en")
            self.assertEqual(
                {f.rule_id for f in rep_py.findings},
                {
                    "AI_VECTOR_MISSING_FILTER",
                    "AI_PROMPT_FSTRING_INJECTION",
                    "AI_RAW_JSON_LOADS_LLM",
                },
            )
            js = base / "evade.ts"
            js.write_text(
                chr(10).join(
                    [
                        "import OpenAI from " + chr(34) + "openai" + chr(34) + ";",
                        "const retry = 1;",
                        "await client.chat.completions.create({ model: "
                        + chr(34)
                        + "gpt-5"
                        + chr(34)
                        + ", max_tokens: 100 });",
                        "await client.chat.completions.create({ model: "
                        + chr(34)
                        + "gpt-5"
                        + chr(34)
                        + " });",
                        "const out = JSON.parse(llm_resp);",
                    ]
                )
                + chr(10),
                encoding="utf-8",
            )
            rep_js = ai_gate.check_path_report(js, lang="en")
            self.assertEqual(
                {f.rule_id for f in rep_js.findings},
                {"AI_CALL_MISSING_MAX_TOKENS", "AI_RAW_JSON_LOADS_LLM"},
            )

    def test_skips_test_and_example_files_in_dir_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "history.test.ts").write_text(
                "const out = JSON.parse(llm_resp);\n", encoding="utf-8"
            )
            ex = base / "examples"
            ex.mkdir()
            (ex / "demo.py").write_text(
                "import json\nfrom openai import OpenAI\njson.loads(resp.choices[0].text)\n",
                encoding="utf-8",
            )
            rep = ai_gate.check_path_report(base, lang="en")
            self.assertEqual(rep.status, "UNKNOWN")
            self.assertEqual(rep.findings, [])


    def test_prompt_delim_injection_vs_cli_status_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cli = base / "cli.py"
            cli.write_text(
                chr(10).join([
                    "def log(report, target):",
                    '    print(f"[FAIL] {report[\'target\']} -> {target}")',
                ]) + chr(10),
                encoding="utf-8",
            )
            rep_cli = ai_gate.check_path_report(cli, lang="en")
            self.assertEqual(rep_cli.findings, [])
            bad = base / "prompt.py"
            bad.write_text(
                chr(10).join([
                    "def build(user_input: str) -> str:",
                    "    return f'<system>{user_input}</system>'",
                ]) + chr(10),
                encoding="utf-8",
            )
            rep_bad = ai_gate.check_path_report(bad, lang="en")
            self.assertEqual(
                {f.rule_id for f in rep_bad.findings},
                {"AI_PROMPT_USER_INJECTION_DELIM"},
            )
            self.assertTrue(len(rep_bad.blind_spots) >= 1)

    def test_skips_ast_parse_for_non_ai_python_files(self) -> None:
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
                rep = ai_gate.check_path_report(plain, lang="en")
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(rep.findings, [])


if __name__ == "__main__":
    unittest.main()
