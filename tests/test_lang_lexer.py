from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import lang_lexer  # noqa: E402


class TestLangLexer(unittest.TestCase):
    def test_rust_impl_for_lifetimes_raw_strings_and_nested_comments(self) -> None:
        src = (
            "/* outer /* nested for x in xs { db_query(); } */ still comment */\n"
            "pub trait Provider<'a> { fn start(&'a mut self); }\n"
            "impl<'a> Provider<'a> for Disabled<'a> {\n"
            "    fn start(&'a mut self) {\n"
            '        let s = r#"for x in xs { load_item(); }"#;\n'
            "        let ch = '\\n';\n"
            "        let _ = (s, ch);\n"
            "    }\n"
            "}\n"
            "pub async fn real_loop(ids: Vec<i64>, pool: &Pool) {\n"
            "    for id in ids {\n"
            "        repo::load_item(pool, id).await;\n"
            "    }\n"
            "}\n"
        )
        loops = list(lang_lexer.iter_loop_bodies(src, "rust"))
        self.assertEqual(len(loops), 1, loops)
        calls = list(lang_lexer.iter_calls_in_tokens(loops[0][1], lang="rust"))
        self.assertEqual(calls, [("repo.load_item", 12)])

    def test_go_raw_string_and_real_loop_calls(self) -> None:
        src = (
            "package main\n"
            "func handle(ids []string) {\n"
            "    _ = `for _, x := range ids { fetchRow(x) }`\n"
            "    for _, id := range ids {\n"
            "        store.FetchRow(id)\n"
            "    }\n"
            "}\n"
        )
        loops = list(lang_lexer.iter_loop_bodies(src, "go"))
        self.assertEqual(len(loops), 1, loops)
        calls = list(lang_lexer.iter_calls_in_tokens(loops[0][1], lang="go"))
        self.assertEqual(calls, [("store.FetchRow", 5)])

    def test_java_string_and_method_decl_skipped_real_loop_detected(self) -> None:
        src = (
            "public class Svc {\n"
            '    String doc = "for (int i = 0; i < 1; i++) { findUser(i); }";\n'
            "    public void syncAll(long[] ids) {\n"
            "        for (long id : ids) {\n"
            "            repo.findUser(id);\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        loops = list(lang_lexer.iter_loop_bodies(src, "java"))
        self.assertEqual(len(loops), 1, loops)
        calls = list(lang_lexer.iter_calls_in_tokens(loops[0][1], lang="java"))
        self.assertEqual(calls, [("repo.findUser", 5)])

    def test_max_brace_nesting_ignores_strings_and_comments(self) -> None:
        src = (
            "package main\n"
            'const fake = "{{{{{{{{{{";\n'
            "// {{{{{{{{{{\n"
            "func f() {\n"
            "    if true {\n"
            "        return\n"
            "    }\n"
            "}\n"
        )
        self.assertEqual(lang_lexer.max_brace_nesting(src, "go"), 2)


if __name__ == "__main__":
    unittest.main()
