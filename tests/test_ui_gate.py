from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ai_gate  # noqa: E402
import be_gate  # noqa: E402
import contract_gate  # noqa: E402
import db_gate  # noqa: E402
import doc_gate  # noqa: E402
import rel_gate  # noqa: E402
import sec_gate  # noqa: E402
import test_gate  # noqa: E402
import ui_gate  # noqa: E402
import ui_runtime_probe  # noqa: E402


class TestUiGate(unittest.TestCase):
    def test_adversarial_clean_corpus_zero_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "clean.css").write_text(
                "/* transition: all; transform: scale(0); font-weight: 900; */\n"
                "// transition: width 200ms ease-in;\n"
                "@font-face { font-family: 'Brand'; font-weight: 900; src: url(a.woff2); }\n"
                ".brand-logo { font-family: Brand, sans-serif; font-weight: 900; }\n"
                ".btn::after { content: 'transition: all scale(0)'; }\n"
                ".card { transition: transform 180ms ease-out; font-weight: 600; }\n"
                ".button:hover { transition: opacity 120ms ease-in; }\n"
                ".button:focus-visible { transition: box-shadow 120ms ease-in; }\n"
                "@media (hover: hover) and (pointer: fine) {\n"
                "  .button { transition: opacity 120ms ease-in; }\n"
                "}\n"
                ".toast-hide { transition: opacity 120ms ease-in; }\n"
                ".panel-dismiss { transition: opacity 120ms ease-in; }\n"
                ".toast-hide[data-state='closed'] { transition: opacity 120ms ease-in; }\n"
                ".ellipsis-title { white-space: nowrap; overflow: hidden; }\n"
                ".clipped-title { white-space: nowrap; overflow: clip; }\n"
                ".spinner { animation: spin 1s ease-in infinite; }\n"
                "@media (prefers-reduced-motion: reduce) {\n"
                "  * { transition: all 0s !important; }\n"
                "}\n"
                ".instant-reset { transition: all 0.01ms; }\n"
                ".instant-width { transition: width 0.01ms; }\n"
                ".default-width-noop { transition: width; }\n"
                ".default-all-noop { transition: all; }\n"
                ".default-prop-width { transition-property: width; }\n"
                ".default-prop-all { transition-property: all; }\n"
                ".mixed-width-reset { transition: width 0s, opacity 200ms; }\n"
                ".mixed-all-reset { transition: all 0s, opacity 200ms; }\n"
                ".parallel-reset { transition-property: width, opacity; "
                "transition-duration: 0s, 200ms; }\n"
                ".horiz-guarded { white-space: nowrap; overflow: hidden visible; }\n"
                ".scroll-box { overflow-x: auto; }\n"
                ".scroll-box .row-label { white-space: nowrap; }\n",
                encoding="utf-8",
            )
            (base / "wrap.css").write_text(
                ".wrap { overflow-x: auto; }\n.title { white-space: nowrap; }\n",
                encoding="utf-8",
            )
            (base / "clean.html").write_text(
                "<!doctype html><html><body>\n"
                "<!-- <img src='x.png'> <div class='transition-all mt-[13px]'></div> -->\n"
                "<img src='hero.png' alt='' role='presentation'>\n"
                "<img [src]='src' [alt]='label'>\n"
                "<img [src]='src' [attr.alt]='label'>\n"
                "<div class='transition-all duration-0'></div>\n"
                "<div class='transition-[width] duration-0'></div>\n"
                "<div class='transition-all duration-[0.01ms]'></div>\n"
                "<div class='motion-reduce:transition-none mt-[calc(12px+4px)]'></div>\n"
                "<span class='brand-logo'>ACME</span>\n"
                "<div class='wrap'><span class='title'>中文长文本与超长URL</span></div>\n"
                "<div class='overflow-x-auto'><span class='whitespace-nowrap'>长表格</span></div>\n"
                "<div class='overflow-x-clip whitespace-nowrap'>裁剪文本</div>\n"
                "<div class='animate-spin ease-in'></div>\n"
                "<button class='hover:ease-in peer-focus:ease-in'>Hover</button>\n"
                "<div role='status' aria-live='polite' class='animate-pulse'>Lädt…</div>\n"
                "<div role='status' aria-live='polite' class='animate-pulse'>読み込み中…</div>\n"
                "<div class='w-[calc(100%-2rem)] grid-cols-[240px_1fr] mt-[16px] p-[0px]'>\n"
                "  <span class='whitespace-nowrap overflow-hidden truncate'>标题</span>\n"
                "</div>\n"
                "<script>const tip = 'avoid transition-all scale-0 mt-[13px]';</script>\n"
                "</body></html>\n",
                encoding="utf-8",
            )
            (base / "CleanCard.tsx").write_text(
                "import React from 'react';\n"
                "// <img src='commented.png' /> className='transition-all mt-[13px]'\n"
                "const DOC = 'avoid transition-all scale-0 font-black mt-[13px]';\n"
                "export function CleanCard({ props }: { props: Record<string, string> }) {\n"
                "  return (\n"
                "    <section className='w-[calc(100%-2rem)] mt-[16px] font-semibold'>\n"
                "      <img src='/a.png' alt='Dashboard preview' />\n"
                "    </section>\n"
                "  );\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "CleanWidget.vue").write_text(
                "<template>\n"
                "  <!-- <img src='x.png'> -->\n"
                "  <div class='p-[8px] font-medium overflow-x-auto'>\n"
                "    <img :src='src' :alt='label' />\n"
                "    <p class='whitespace-nowrap'>{{ text }}</p>\n"
                "  </div>\n"
                "</template>\n"
                "<script setup lang='ts'>\n"
                "const msg = 'transition-all scale-0 mt-[7px]';\n"
                "</script>\n"
                "<style scoped>\n"
                "/* transition: all; */\n"
                ".box { transition: transform 150ms ease-out; }\n"
                "</style>\n",
                encoding="utf-8",
            )
            rep_zh = ui_gate.check_path_report(base, lang="zh-CN")
            rep_en = ui_gate.check_path_report(base, lang="en")
            rep_single = ui_gate.check_path_report(base / "wrap.css", lang="zh-CN")
            self.assertEqual(rep_zh.status, "PASS")
            self.assertEqual(rep_zh.findings, [])
            self.assertEqual(rep_zh.unknowns, [])
            self.assertEqual(rep_en.status, "PASS")
            self.assertEqual(rep_single.status, "PASS")

    def test_css_comment_stripper_preserves_selector_attribute_strings(self) -> None:
        raw = ".toast[data-state=\"closed\"] { /* comment */ content: 'transition: all'; }"
        blocks = ui_gate._iter_css_blocks(raw, 1)
        self.assertEqual(blocks[0].selector, '.toast[data-state="closed"]')
        self.assertEqual(blocks[0].decls[0], (1, "content", ""))

    def test_detects_every_declared_rule_and_extended_variant_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "bad.css").write_text(
                ".card {\n"
                "  transition: all 200ms ease-out;\n"
                "  transform: scale(0.0);\n"
                "  scale: 0%;\n"
                "  white-space: nowrap;\n"
                "}\n"
                ".calc-scale { scale: calc(0%); }\n"
                ".visible-hidden { white-space: nowrap; overflow: visible hidden; }\n"
                ".visible-clip { white-space: nowrap; overflow: visible clip; }\n"
                ".ellipsis-only {\n"
                "  white-space: nowrap;\n"
                "  text-overflow: ellipsis;\n"
                "}\n"
                ".panel {\n"
                "  transition: max-height 300ms ease-out, grid-template-columns 200ms ease-out;\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "bad_tw.html").write_text(
                "<div class='mt-[13px]! scale-[0.0]! scale-[0%] transition-all! "
                "motion-reduce:transition-all motion-reduce:transition-[width] "
                "[&>*]:mt-[13px] data-[state=open]:mt-[13px] mt-[calc(13px+2px)] "
                "transition-[width] transition-[height] transition-[margin]'></div>"
                "<div onclick='go()'></div>"
                "<button class='btn-danger' autofocus>Del</button>"
                "<img src='h.png' alt='h' loading='lazy' fetchpriority='high'>"
                "<a href='https://example.com' target='_blank'>Ext</a>"
                "<a href='javascript:void(0)'>Bad</a>"
                "<meta name='viewport' content='width=device-width, maximum-scale=1'>\n",
                encoding="utf-8",
            )
            (base / "Bad.tsx").write_text(
                "export function Bad() {\n"
                "  return (\n"
                "    <div className='mt-[13px] !mt-[13px] -mt-[13px] gap-[13.5px] "
                "mt-[calc(13px)] !transition-[all] scale-x-0 scale-[0.0] "
                "whitespace-nowrap'>\n"
                "      <img src='/broken.png' />\n"
                "    </div>\n"
                "  );\n"
                "}\n",
                encoding="utf-8",
            )
            (base / "Bad.vue").write_text(
                "<template>\n"
                "  <div class='gap-[7px]'><img src='/x.png' /></div>\n"
                "</template>\n"
                "<style>.v { transition-property: width; transition-duration: 200ms; }</style>\n",
                encoding="utf-8",
            )
            (base / "bad_gbk.html").write_bytes("<h1>中文</h1>".encode("gbk"))
            findings = ui_gate.check_path(base, lang="zh-CN")
            found_rules = {f.rule_id for f in findings}
            self.assertEqual(
                found_rules,
                set(ui_gate.UI_RULE_IDS)
                - {
                    "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
                    "UI_DANGEROUS_HTML_SINK",
                    "UI_TW_ESCAPED_CLASS_LITERAL",
                    "UI_NONDETERMINISTIC_RENDER",
                    "UI_MICRO_SLOP_BORDER",
                    "UI_EXTERNAL_CSS_IMPORT",
                    "UI_IME_ENTER_UNSAFE",
                    "UI_KEEPALIVE_UNGATED_EFFECT",
                    "UI_PASTE_UNSANITIZED_HTML",
                    "UI_HOVER_LAYOUT_SHIFT",
                    "UI_HIGH_RISK_FORM_GUARD",
                },
            )
            details = {f.detail for f in findings}
            for expected in (
                "transform: scale(0.0)",
                "scale: 0%",
                "scale: calc(0%)",
                "scale-x-0",
                "scale-[0.0]",
                "scale-[0.0]!",
                "scale-[0%]",
                "transition: max-height 300ms ease-out",
                "transition: grid-template-columns 200ms ease-out",
                "transition-[width]",
                "transition-[height]",
                "transition-[margin]",
                "motion-reduce:transition-all",
                "motion-reduce:transition-[width]",
                ".ellipsis-only -> white-space: nowrap",
                ".visible-hidden -> white-space: nowrap",
                ".visible-clip -> white-space: nowrap",
                "gap-[13.5px]",
                "mt-[calc(13px)]",
                "mt-[calc(13px+2px)]",
                "!mt-[13px]",
                "mt-[13px]!",
                "[&>*]:mt-[13px]",
                "data-[state=open]:mt-[13px]",
                "-mt-[13px]",
                "!transition-[all]",
                "transition-all!",
            ):
                self.assertIn(expected, details)

    def test_table_driven_property_duration_unit_binding_matrix(self) -> None:
        cases = [
            ("css_default_width", "a.css", ".x { transition: width; }", "PASS", []),
            ("css_default_all", "a.css", ".x { transition: all; }", "PASS", []),
            ("css_prop_default_width", "a.css", ".x { transition-property: width; }", "PASS", []),
            ("css_prop_default_all", "a.css", ".x { transition-property: all; }", "PASS", []),
            ("css_width_0s", "a.css", ".x { transition: width 0s; }", "PASS", []),
            ("css_width_001ms", "a.css", ".x { transition: width 0.01ms; }", "PASS", []),
            (
                "css_mixed_0s_opacity",
                "a.css",
                ".x { transition: width 0s, opacity 200ms; }",
                "PASS",
                [],
            ),
            (
                "css_mixed_all_0s_opacity",
                "a.css",
                ".x { transition: all 0s, opacity 200ms; }",
                "PASS",
                [],
            ),
            (
                "css_width_200ms",
                "a.css",
                ".x { transition: width 200ms; }",
                "FAIL",
                ["UI_REFLOW_ANIMATION"],
            ),
            (
                "css_all_200ms",
                "a.css",
                ".x { transition: all 200ms; }",
                "FAIL",
                ["UI_TRANSITION_ALL"],
            ),
            (
                "css_omitted_prop_200ms",
                "a.css",
                ".x { transition: 200ms ease-out; }",
                "FAIL",
                ["UI_TRANSITION_ALL"],
            ),
            (
                "css_prop_width_200ms",
                "a.css",
                ".x { transition-property: width; transition-duration: 200ms; }",
                "FAIL",
                ["UI_REFLOW_ANIMATION"],
            ),
            (
                "css_overflow_horiz_guard",
                "a.css",
                ".x { white-space: nowrap; overflow: hidden visible; }",
                "PASS",
                [],
            ),
            (
                "css_overflow_vert_only",
                "a.css",
                ".x { white-space: nowrap; overflow: visible hidden; }",
                "FAIL",
                ["UI_UNSAFE_NOWRAP"],
            ),
            (
                "css_brand_wordmark_900",
                "a.css",
                "@font-face { font-family: Brand; font-weight: 900; src: url(b.woff2); }\n"
                ".brand-logo { font-family: Brand, sans-serif; font-weight: 900; }",
                "PASS",
                [],
            ),
            (
                "css_prop_var_dynamic",
                "a.css",
                ".x { transition-property: var(--prop); transition-duration: 200ms; }",
                "UNKNOWN",
                ["UI_REFLOW_ANIMATION"],
            ),
            (
                "css_scale_var_dynamic",
                "a.css",
                ".x { transform: scale(var(--s)); }",
                "UNKNOWN",
                ["UI_SCALE_ZERO"],
            ),
            (
                "css_scale_prop_var_dynamic",
                "a.css",
                ".x { scale: var(--s); }",
                "UNKNOWN",
                ["UI_SCALE_ZERO"],
            ),
            (
                "css_scale_mixed_calc",
                "a.css",
                ".x { scale: calc(0% + 0px); }",
                "UNKNOWN",
                ["UI_SCALE_ZERO"],
            ),
            (
                "tw_mixed_calc_spacing",
                "a.html",
                "<div class='mt-[calc(13px+1rem)]'></div>",
                "UNKNOWN",
                ["UI_OFF_SCALE_SPACING"],
            ),
            (
                "tw_const_calc_spacing_ok",
                "a.html",
                "<div class='mt-[calc(12px+4px)]'></div>",
                "PASS",
                [],
            ),
            (
                "tw_const_calc_spacing_bad",
                "a.html",
                "<div class='mt-[calc(13px+2px)]'></div>",
                "FAIL",
                ["UI_OFF_SCALE_SPACING"],
            ),
            (
                "tw_motion_reduce_none",
                "a.html",
                "<div class='motion-reduce:transition-none'></div>",
                "PASS",
                [],
            ),
            (
                "tw_motion_reduce_all",
                "a.html",
                "<div class='motion-reduce:transition-all'></div>",
                "FAIL",
                ["UI_TRANSITION_ALL"],
            ),
            (
                "html_img_missing_alt",
                "a.html",
                "<img src='a.png'>",
                "FAIL",
                ["UI_IMG_MISSING_ALT"],
            ),
            (
                "html_img_v_bind_unknown",
                "a.html",
                "<img v-bind='attrs'>",
                "UNKNOWN",
                ["UI_IMG_MISSING_ALT"],
            ),
            (
                "jsx_img_spread_unknown",
                "A.tsx",
                "export const A = (p: any) => <img {...p} />;",
                "UNKNOWN",
                ["UI_IMG_MISSING_ALT"],
            ),
        ]
        for name, filename, content, exp_status, exp_rules in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / filename
                p.write_text(content, encoding="utf-8")
                rep = ui_gate.check_path_report(p, lang="zh-CN")
                self.assertEqual(rep.status, exp_status, msg=f"{name}: {rep}")
                items = rep.findings if exp_status == "FAIL" else rep.unknowns
                self.assertEqual([i.rule_id for i in items], exp_rules, msg=name)

    def test_cli_unknown_exit_codes_and_strict_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "dyn.html"
            p.write_text("<img v-bind='attrs'>\n", encoding="utf-8")

            buf_default = io.StringIO()
            with redirect_stdout(buf_default):
                rc_default = ui_gate.main(["check", str(p), "--lang", "zh-CN", "--format", "json"])
            out_default = json.loads(buf_default.getvalue())
            self.assertEqual(rc_default, 0)
            self.assertEqual(out_default["status"], "UNKNOWN")
            self.assertIsNone(out_default["passed"])
            self.assertEqual(out_default["unknown_count"], 1)

            buf_strict = io.StringIO()
            with redirect_stdout(buf_strict):
                rc_strict = ui_gate.main(
                    ["check", str(p), "--lang", "zh-CN", "--format", "json", "--strict-unknown"]
                )
            out_strict = json.loads(buf_strict.getvalue())
            self.assertEqual(rc_strict, 1)
            self.assertEqual(out_strict["status"], "UNKNOWN")
            self.assertFalse(out_strict["passed"])

            api_items = ui_gate.check_path(p, lang="zh-CN")
            self.assertEqual(len(api_items), 1)
            self.assertEqual(api_items[0].severity, "unknown")

    def test_interaction_a11y_rules(self) -> None:
        cases = [
            (
                "html_div_onclick_fail",
                "a.html",
                '<div onclick="go()">Open</div>',
                "FAIL",
                ["UI_DIV_CLICK_NO_SEMANTICS"],
            ),
            (
                "html_div_onclick_role_tabindex_no_key_fail",
                "a.html",
                '<div onclick="go()" role="button" tabindex="0">Open</div>',
                "FAIL",
                ["UI_DIV_CLICK_NO_SEMANTICS"],
            ),
            (
                "html_div_onclick_role_tabindex_key_pass",
                "a.html",
                '<div onclick="go()" onkeydown="go()" role="button" tabindex="0">Open</div>',
                "PASS",
                [],
            ),
            (
                "jsx_span_onclick_fail",
                "A.tsx",
                "export const A = () => <span onClick={go}>Go</span>;",
                "FAIL",
                ["UI_DIV_CLICK_NO_SEMANTICS"],
            ),
            (
                "html_danger_autofocus_fail",
                "a.html",
                '<button class="btn-danger" autofocus>Delete</button>',
                "FAIL",
                ["UI_DANGER_AUTOFOCUS"],
            ),
            (
                "html_cancel_autofocus_pass",
                "a.html",
                '<button class="btn-cancel" autofocus>Cancel</button>',
                "PASS",
                [],
            ),
        ]
        for name, filename, content, exp_status, exp_rules in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / filename
                p.write_text(content, encoding="utf-8")
                rep = ui_gate.check_path_report(p, lang="zh-CN")
                self.assertEqual(rep.status, exp_status, msg=f"{name}: {rep}")
                self.assertEqual([f.rule_id for f in rep.findings], exp_rules, msg=name)

    def test_perf_loading_rules(self) -> None:
        cases = [
            (
                "html_lazy_high_fail",
                "a.html",
                '<img src="hero.png" alt="Hero" loading="lazy" fetchpriority="high">',
                "FAIL",
                ["UI_LAZY_HIGH_PRIORITY_CONFLICT"],
            ),
            (
                "jsx_lazy_high_fail",
                "A.tsx",
                (
                    'export const A = () => <img src="/a.png" alt="A" '
                    'loading="lazy" fetchPriority="high" />;'
                ),
                "FAIL",
                ["UI_LAZY_HIGH_PRIORITY_CONFLICT"],
            ),
            (
                "html_high_only_pass",
                "a.html",
                '<img src="hero.png" alt="Hero" fetchpriority="high">',
                "PASS",
                [],
            ),
            (
                "html_lazy_only_pass",
                "a.html",
                '<img src="below.png" alt="Below" loading="lazy">',
                "PASS",
                [],
            ),
        ]
        for name, filename, content, exp_status, exp_rules in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / filename
                p.write_text(content, encoding="utf-8")
                rep = ui_gate.check_path_report(p, lang="zh-CN")
                self.assertEqual(rep.status, exp_status, msg=f"{name}: {rep}")
                self.assertEqual([f.rule_id for f in rep.findings], exp_rules, msg=name)

    def test_frontend_security_rules(self) -> None:
        cases = [
            (
                "html_blank_no_rel_fail",
                "a.html",
                '<a href="https://example.com" target="_blank">Doc</a>',
                "FAIL",
                ["UI_UNSAFE_TARGET_BLANK"],
            ),
            (
                "html_blank_noopener_pass",
                "a.html",
                '<a href="https://example.com" target="_blank" rel="noopener noreferrer">Doc</a>',
                "PASS",
                [],
            ),
            (
                "jsx_blank_no_rel_fail",
                "A.tsx",
                'export const A = () => <a href="https://example.com" target="_blank">Doc</a>;',
                "FAIL",
                ["UI_UNSAFE_TARGET_BLANK"],
            ),
            (
                "html_js_href_fail",
                "a.html",
                '<a href="  JaVaScRiPt:alert(1)">Click</a>',
                "FAIL",
                ["UI_JAVASCRIPT_HREF"],
            ),
            (
                "html_https_href_pass",
                "a.html",
                '<a href="https://example.com/docs">Docs</a>',
                "PASS",
                [],
            ),
        ]
        for name, filename, content, exp_status, exp_rules in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / filename
                p.write_text(content, encoding="utf-8")
                rep = ui_gate.check_path_report(p, lang="zh-CN")
                self.assertEqual(rep.status, exp_status, msg=f"{name}: {rep}")
                self.assertEqual([f.rule_id for f in rep.findings], exp_rules, msg=name)

    def test_i18n_compat_rules(self) -> None:
        cases = [
            (
                "viewport_no_scale_fail",
                "a.html",
                '<meta name="viewport" content="width=device-width, user-scalable=no">',
                "FAIL",
                ["UI_ZOOM_DISABLED_VIEWPORT"],
            ),
            (
                "viewport_max1_fail",
                "a.html",
                '<meta name="viewport" content="width=device-width, maximum-scale=1.0">',
                "FAIL",
                ["UI_ZOOM_DISABLED_VIEWPORT"],
            ),
            (
                "viewport_normal_pass",
                "a.html",
                '<meta name="viewport" content="width=device-width, initial-scale=1">',
                "PASS",
                [],
            ),
        ]
        for name, filename, content, exp_status, exp_rules in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / filename
                p.write_text(content, encoding="utf-8")
                rep = ui_gate.check_path_report(p, lang="zh-CN")
                self.assertEqual(rep.status, exp_status, msg=f"{name}: {rep}")
                self.assertEqual([f.rule_id for f in rep.findings], exp_rules, msg=name)

    def test_css_url_comment_scss_nesting_and_empty_dir_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            empty_dir = base / "empty"
            empty_dir.mkdir()
            rep_empty = ui_gate.check_path_report(empty_dir, lang="zh-CN")
            self.assertEqual(rep_empty.status, "UNKNOWN")
            self.assertIsNone(rep_empty.passed)

            url_css = base / "url.css"
            url_css.write_text(
                ".hero{background:url(https://x.test/a.png)} .b{transition:all 200ms}\n",
                encoding="utf-8",
            )
            rep_url = ui_gate.check_path_report(url_css, lang="zh-CN")
            self.assertEqual([f.rule_id for f in rep_url.findings], ["UI_TRANSITION_ALL"])

            scss = base / "nested.scss"
            scss.write_text(
                ".card { transition: all 200ms; .title { color: #111; } }\n",
                encoding="utf-8",
            )
            rep_scss = ui_gate.check_path_report(scss, lang="zh-CN")
            self.assertEqual([f.rule_id for f in rep_scss.findings], ["UI_TRANSITION_ALL"])

    def test_locale_key_parity_and_full_rule_coverage(self) -> None:
        zh = doc_gate.load_locale("zh-CN")
        en = doc_gate.load_locale("en")
        self.assertEqual(set(zh.keys()), set(en.keys()))
        self.assertEqual(set(zh["messages"].keys()), set(en["messages"].keys()))
        expected_rules = (
            set(doc_gate.DOC_RULE_IDS)
            | set(ui_gate.UI_RULE_IDS)
            | set(be_gate.BE_RULE_IDS)
            | set(sec_gate.SEC_RULE_IDS)
            | set(db_gate.DB_RULE_IDS)
            | set(test_gate.TEST_RULE_IDS)
            | set(ai_gate.AI_RULE_IDS)
            | set(rel_gate.REL_RULE_IDS)
            | set(contract_gate.CONTRACT_RULE_IDS)
        )
        self.assertEqual(set(zh["messages"].keys()), expected_rules)

    def test_skill_line_budgets_and_examples_red_to_green(self) -> None:
        skill_files = sorted((ROOT / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skill_files), 10)
        for skill_md in skill_files:
            rel = skill_md.relative_to(ROOT).as_posix()
            text = skill_md.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 80, f"{rel} exceeded 80 lines ({len(lines)})")
            self.assertLessEqual(len(text), 4500, f"{rel} exceeded 4500 chars ({len(text)})")
        for ref in sorted((ROOT / "skills").rglob("references/*.md")):
            rel = ref.relative_to(ROOT).as_posix()
            text = ref.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 150, f"{rel} exceeded 150 lines ({len(lines)})")
            self.assertLessEqual(len(text), 9000, f"{rel} exceeded 9000 chars ({len(text)})")
            head_blob = "\n".join(lines[:6])
            self.assertIn("Load when", head_blob, f"{rel} missing Load when header")

        before_dir = ROOT / "evals" / "canaries" / "ui-slop-before"
        after_dir = ROOT / "tests" / "fixtures" / "ui-slop-after"
        self.assertTrue(before_dir.is_dir(), "evals/canaries/ui-slop-before must exist")
        self.assertTrue(after_dir.is_dir(), "tests/fixtures/ui-slop-after must exist")

        buf_before = io.StringIO()
        with redirect_stdout(buf_before):
            code_before = ui_gate.main(
                ["check", str(before_dir), "--no-suppress", "--lang", "zh-CN", "--format", "json"]
            )
        self.assertEqual(code_before, 1)
        before_out = json.loads(buf_before.getvalue())
        self.assertGreaterEqual(before_out["count"], 5)

        buf_after = io.StringIO()
        with redirect_stdout(buf_after):
            code_after = ui_gate.main(
                ["check", str(after_dir), "--lang", "zh-CN", "--format", "json"]
            )
        self.assertEqual(code_after, 0)
        after_out = json.loads(buf_after.getvalue())
        self.assertTrue(after_out["passed"])

    def test_router_and_docs_active_domain_ssot_parity(self) -> None:
        import re

        router_text = (ROOT / "skills/router/SKILL.md").read_text(encoding="utf-8")
        row_re = re.compile(
            r"^\|\s*(\d+)\s*\|[^|]*\(`([a-z]+)`\)\s*\|\s*`(active|planned)`\s*\|[^|]*\|([^|]+)\|$"
        )
        router_domains: dict[int, tuple[str, str, str]] = {}
        for line in router_text.splitlines():
            m = row_re.match(line.strip())
            if m:
                num = int(m.group(1))
                router_domains[num] = (m.group(2), m.group(3), m.group(4).strip())

        self.assertEqual(len(router_domains), 11, "Router must declare all 11 domains")
        active_nums = {n for n, (_, st, _) in router_domains.items() if st == "active"}
        planned_nums = {n for n, (_, st, _) in router_domains.items() if st == "planned"}
        self.assertEqual(active_nums, {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11})
        self.assertEqual(planned_nums, set())

        # Verify every active domain's declared skill entry path exists on disk
        for n in active_nums:
            slug, _, entry = router_domains[n]
            if slug == "docs":
                for sub in ("init", "orchestrator", "worker", "reviewer", "audit"):
                    self.assertTrue((ROOT / f"skills/docs-{sub}/SKILL.md").is_file())
            else:
                paths = [
                    t
                    for t in entry.split("`")
                    if t.startswith("skills/") and t.endswith("SKILL.md")
                ]
                self.assertEqual(len(paths), 1, f"Domain #{n} ({slug}) must name one SKILL.md")
                self.assertTrue((ROOT / paths[0]).is_file(), f"Missing {paths[0]}")

        # Parse active/planned domain number sets in README.md (zh-CN), README.en.md, overview.md
        def extract_nums(line_text: str) -> set[int]:
            return {int(x) for x in re.findall(r"(?:\*\*|`|^|\s)(\d+)\.\s", line_text)}

        readme_en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        self.assertIn(f"{len(active_nums)} / 11 Active", readme_en)
        en_active = next(line for line in readme_en.splitlines() if "**Active (" in line)
        en_planned = next(line for line in readme_en.splitlines() if "**Planned (" in line)
        self.assertEqual(extract_nums(en_active), active_nums)
        self.assertEqual(extract_nums(en_planned), planned_nums)

        readme_zh = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"{len(active_nums)} / 11 已上线", readme_zh)
        zh_active = next(line for line in readme_zh.splitlines() if "**已上线（Active" in line)
        zh_planned = next(line for line in readme_zh.splitlines() if "**规划中（Planned" in line)
        self.assertEqual(extract_nums(zh_active), active_nums)
        self.assertEqual(extract_nums(zh_planned), planned_nums)

        overview = (ROOT / "docs/architecture/overview.md").read_text(encoding="utf-8")
        self.assertIn(f"当前已实现（{len(active_nums)} / 11）", overview)
        ov_active = next(line for line in overview.splitlines() if "**当前已实现" in line)
        ov_planned = next(line for line in overview.splitlines() if "**当前尚未实现" in line)
        self.assertEqual(extract_nums(ov_active), active_nums)
        self.assertEqual(extract_nums(ov_planned), planned_nums)
        total_rules = (
            len(doc_gate.DOC_RULE_IDS)
            + len(ui_gate.UI_RULE_IDS)
            + len(be_gate.BE_RULE_IDS)
            + len(sec_gate.SEC_RULE_IDS)
            + len(db_gate.DB_RULE_IDS)
            + len(test_gate.TEST_RULE_IDS)
            + len(ai_gate.AI_RULE_IDS)
            + len(rel_gate.REL_RULE_IDS)
            + len(contract_gate.CONTRACT_RULE_IDS)
        )
        self.assertIn(f"{total_rules} declared rules", readme_en)
        self.assertIn(f"{total_rules} 条已声明规则", readme_zh)
        self.assertIn(f"{total_rules} 条已声明静态门禁规则", overview)
        d_n, u_n, b_n, s_n, db_n, t_n, a_n, r_n, c_n = (
            len(doc_gate.DOC_RULE_IDS),
            len(ui_gate.UI_RULE_IDS),
            len(be_gate.BE_RULE_IDS),
            len(sec_gate.SEC_RULE_IDS),
            len(db_gate.DB_RULE_IDS),
            len(test_gate.TEST_RULE_IDS),
            len(ai_gate.AI_RULE_IDS),
            len(rel_gate.REL_RULE_IDS),
            len(contract_gate.CONTRACT_RULE_IDS),
        )
        self.assertIn(
            f"{d_n} docs + {u_n} UI + {b_n} Python backend + "
            f"{s_n} security + {db_n} storage + {t_n} testing + "
            f"{a_n} AI/RAG + {r_n} release + {c_n} contract",
            readme_en,
        )
        self.assertIn(
            f"{d_n} 条文档 + {u_n} 条 UI + {b_n} 条后端 + "
            f"{s_n} 条安全 + {db_n} 条存储 + {t_n} 条测试 + "
            f"{a_n} 条 AI/RAG + {r_n} 条发布 + {c_n} 条契约",
            readme_zh,
        )
        self.assertIn("scripts/be_gate.py", readme_en)
        self.assertIn("scripts/be_gate.py", readme_zh)
        self.assertIn("scripts/sec_gate.py", readme_en)
        self.assertIn("scripts/sec_gate.py", readme_zh)
        self.assertIn("scripts/db_gate.py", readme_en)
        self.assertIn("scripts/db_gate.py", readme_zh)
        self.assertIn("scripts/test_gate.py", readme_en)
        self.assertIn("scripts/test_gate.py", readme_zh)
        self.assertIn("scripts/ai_gate.py", readme_en)
        self.assertIn("scripts/ai_gate.py", readme_zh)
        self.assertIn("scripts/rel_gate.py", readme_en)
        self.assertIn("scripts/rel_gate.py", readme_zh)
        self.assertIn("scripts/contract_gate.py", readme_en)
        self.assertIn("scripts/contract_gate.py", readme_zh)
        import json

        tasks_n = len(json.loads((ROOT / "evals/tasks.json").read_text(encoding="utf-8"))["tasks"])
        cases_n = len(
            json.loads((ROOT / "tests/routing_cases.json").read_text(encoding="utf-8"))["cases"]
        )
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"{tasks_n} internal task checks", readme_en)
        self.assertIn(f"{tasks_n} 条内部任务结构检查", readme_zh)
        self.assertIn(f"{tasks_n} 条内部任务结构检查", overview)
        self.assertIn(f"{cases_n}-case table-driven routing suite", changelog)

    def test_skill_hygiene_no_process_chronicle_or_mega_lines(self) -> None:
        import re

        process_re = re.compile(r"\bQ\d{1,2}\s*·|\bR1[3-9]\s*·|phase frozen", re.IGNORECASE)
        for md in sorted((ROOT / "skills").rglob("*.md")):
            rel = md.relative_to(ROOT).as_posix()
            for lineno, line in enumerate(md.read_text(encoding="utf-8").splitlines(), start=1):
                self.assertIsNone(
                    process_re.search(line),
                    f"Internal process marker leaked into {rel}:{lineno}: {line[:80]}",
                )
                limit = 480 if line.lstrip().startswith("|") else 460
                self.assertLessEqual(
                    len(line),
                    limit,
                    f"Mega-line ({len(line)} > {limit} chars) in {rel}:{lineno}",
                )

    def test_doctrine_mode_catches_issue1_repro_without_failing_default_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "slop_repro.html"
            p.write_text(
                "<!doctype html><html><head><style>"
                "h1 { font-size: 28px; }"
                ".card { border-radius: 12px; }"
                ".kicker { text-transform: uppercase; }"
                "</style></head><body>"
                "<span class='kicker'>FEATURED</span>"
                "<h1>Workspace</h1>"
                "<h2>🚀 Overview</h2>"
                "<div class='card'><span>01 / 封面</span></div>"
                "</body></html>",
                encoding="utf-8",
            )
            rep_default = ui_gate.check_path_report(p, lang="zh-CN")
            self.assertEqual(rep_default.status, "PASS")
            self.assertEqual(rep_default.warnings, ())

            rep_doc = ui_gate.check_path_report(p, lang="zh-CN", doctrine=True)
            self.assertEqual(rep_doc.status, "PASS")
            warn_ids = {w.rule_id for w in rep_doc.warnings}
            self.assertEqual(
                warn_ids,
                {
                    "UI_DOCTRINE_HEADING_SIZE",
                    "UI_DOCTRINE_PUFFY_RADIUS",
                    "UI_DOCTRINE_UPPERCASE_KICKER",
                    "UI_DOCTRINE_DECORATIVE_NUM_PREFIX",
                    "UI_DOCTRINE_HEADING_EMOJI",
                },
            )

            clean_p = Path(tmp) / "clean_doctrine.html"
            clean_p.write_text(
                "<!doctype html><html><head><style>"
                "h1 { font-size: 18px; }"
                ".avatar { border-radius: 999px; }"
                ".card-avatar { border-radius: 999px; }"
                ".btn { text-transform: uppercase; }"
                "</style></head><body>"
                "<h1>Workspace</h1><h2>✓ Done ★</h2>"
                "<span>02 / 12</span><span>11/30/2026</span>"
                "<button class='rounded-xl'>Save</button>"
                "</body></html>",
                encoding="utf-8",
            )
            rep_clean = ui_gate.check_path_report(clean_p, lang="zh-CN", doctrine=True)
            self.assertEqual(rep_clean.status, "PASS")
            self.assertEqual(rep_clean.warnings, ())

            tsx_p = Path(tmp) / "Card.tsx"
            tsx_p.write_text(
                "export const Card = () => ("
                "<div className='card rounded-2xl'>"
                "<span className='kicker uppercase'>Tag</span></div>);",
                encoding="utf-8",
            )
            rep_tsx = ui_gate.check_path_report(tsx_p, lang="zh-CN", doctrine=True)
            self.assertEqual(
                {w.rule_id for w in rep_tsx.warnings},
                {"UI_DOCTRINE_PUFFY_RADIUS", "UI_DOCTRINE_UPPERCASE_KICKER"},
            )

            vue_p = Path(tmp) / "Panel.vue"
            vue_p.write_text(
                "<template><div class='panel rounded-xl'>Hi</div></template>"
                "<style>h1 { font-size: 28px; }</style>",
                encoding="utf-8",
            )
            rep_vue = ui_gate.check_path_report(vue_p, lang="zh-CN", doctrine=True)
            self.assertEqual(
                {w.rule_id for w in rep_vue.warnings},
                {"UI_DOCTRINE_PUFFY_RADIUS", "UI_DOCTRINE_HEADING_SIZE"},
            )

    def test_single_file_unsupported_ext_gbk_exclude_and_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ts_file = base / "plain.py"
            ts_file.write_text("x = 1\n", encoding="utf-8")
            rep_ts = ui_gate.check_path_report(ts_file, lang="zh-CN")
            self.assertEqual(rep_ts.status, "UNKNOWN")
            self.assertEqual(rep_ts.unknowns[0].rule_id, "UI_NO_SCANNED_FILES")

            gbk_file = base / "gbk.html"
            gbk_file.write_bytes("<h1>中文</h1>".encode("gbk"))
            rep_gbk = ui_gate.check_path_report(gbk_file, lang="zh-CN")
            self.assertEqual(rep_gbk.status, "UNKNOWN")
            self.assertEqual(rep_gbk.unknowns[0].rule_id, "UI_DECODE_ERROR")

            proj = base / "proj"
            vendor = proj / "vendor"
            vendor.mkdir(parents=True)
            (vendor / "bad.css").write_text(".x{transition:all 200ms}", encoding="utf-8")
            (proj / "ok.html").write_text("<img src='a.png' alt='a'>", encoding="utf-8")
            rep_ex = ui_gate.check_path_report(proj, lang="zh-CN", exclude_paths=["./vendor"])
            self.assertEqual(rep_ex.status, "PASS")

            dot_cache = proj / ".cache"
            dot_cache.mkdir()
            (dot_cache / "bad.html").write_text("<img src='a.png'>", encoding="utf-8")
            rep_dot = ui_gate.check_path_report(
                proj, lang="zh-CN", exclude_paths=["vendor", "cache"]
            )
            self.assertEqual(rep_dot.status, "FAIL")

        self.assertEqual(ui_gate.main(["self-test"]), 0)

    def test_inline_ignore_and_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            suppressed = base / "suppressed.html"
            suppressed.write_text(
                "<!-- gate-ignore: UI_IMG_MISSING_ALT -->\n<img src='a.png'>\n",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path_report(suppressed, lang="en").status, "PASS")

            legacy = base / "legacy.html"
            legacy.write_text("<img src='a.png'>\n", encoding="utf-8")
            bl = base / "ui-baseline.json"
            self.assertEqual(ui_gate.main(["check", str(legacy), "--write-baseline", str(bl)]), 0)
            self.assertEqual(ui_gate.main(["check", str(legacy), "--baseline", str(bl)]), 0)
            legacy.write_text("<img src='a.png'>\n<div onclick='x()'></div>\n", encoding="utf-8")
            self.assertEqual(ui_gate.main(["check", str(legacy), "--baseline", str(bl)]), 1)

    def test_wave3_ui_gate_and_probe_hardening(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            p_tw = base / "tw.html"
            p_tw.write_text(
                "<div class=" + chr(34) + "transition-all hover:duration-0" + chr(34) + "></div>",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path_report(p_tw, lang="en").status, "FAIL")
            p_gap = base / "gap.html"
            p_gap.write_text(
                "<div class=" + chr(34) + "mt-(--gap)" + chr(34) + "></div>",
                encoding="utf-8",
            )
            rep_gap = ui_gate.check_path_report(p_gap, lang="en")
            self.assertEqual(rep_gap.status, "UNKNOWN")
            self.assertEqual(rep_gap.unknowns[0].rule_id, "UI_OFF_SCALE_SPACING")
            p_css = base / "anim.css"
            p_css.write_text(
                "@keyframes slide { from { width: 0; } to { width: 100px; } }"
                + chr(10)
                + ".esc { trans"
                + chr(92)
                + "69 tion: all 200ms; }",
                encoding="utf-8",
            )
            rep_css = ui_gate.check_path_report(p_css, lang="en")
            self.assertEqual(rep_css.status, "FAIL")
            self.assertEqual(
                {f.rule_id for f in rep_css.findings},
                {"UI_REFLOW_ANIMATION", "UI_TRANSITION_ALL"},
            )
            p_huge = base / "huge.html"
            p_huge.write_text(
                "<div class=mt-[calc(" + ("9" * 400) + "px)]></div>",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path_report(p_huge, lang="en").status, "UNKNOWN")
            p_tsx = base / "Comp.tsx"
            p_tsx.write_text(
                chr(10).join(
                    [
                        "export function fn<T extends object>(x: T) {",
                        "  return (",
                        "    <div className={cn("
                        + chr(34)
                        + "transition-all"
                        + chr(34)
                        + ")} "
                        + chr(10)
                        + "    style={{ transition: "
                        + chr(34)
                        + "all 200ms"
                        + chr(34)
                        + " }}>",
                        "      <div onClick={go} {...props}>x</div>",
                        "    </div>",
                        "  );",
                        "}",
                    ]
                ),
                encoding="utf-8",
            )
            rep_tsx = ui_gate.check_path_report(p_tsx, lang="en")
            self.assertEqual(rep_tsx.status, "FAIL")
            self.assertTrue(any(u.rule_id == "UI_DIV_CLICK_NO_SEMANTICS" for u in rep_tsx.unknowns))
            p_vue = base / "Nested.vue"
            p_vue.write_text(
                "<template><div><template #slot><img src=x.png /></template></div></template>",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path_report(p_vue, lang="en").status, "FAIL")
            p_txt = base / "notes.txt"
            p_txt.write_text("hello", encoding="utf-8")
            self.assertEqual(
                ui_gate.main(["check", str(p_txt), "--write-baseline", str(base / "bl.json")]),
                1,
            )
            p_html = base / "app.html"
            p_html.write_text("<html><body>ok</body></html>", encoding="utf-8")
            probe_res = ui_runtime_probe.probe_target(str(p_html), playwright_loader=lambda: None)
            self.assertEqual(probe_res["status"], "SKIPPED_MISSING_RUNTIME")
            self.assertTrue(any(v["width"] == 320 for v in ui_runtime_probe.VIEWPORT_MATRIX))


    def test_modal_presentation_and_stop_propagation_exempt(self) -> None:
        q = chr(34)
        tsx = (
            'export function Modal({ onClose }: { onClose: () => void }) {\n'
            '  return (\n'
            '    <div role=' + q + 'presentation' + q + ' onClick={() => onClose()}>\n'
            '      <div role=' + q + 'dialog' + q + ' onClick={(e) => e.stopPropagation()} />\n'
            '    </div>\n'
            '  );\n'
            '}\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / 'Modal.tsx'
            fp.write_text(tsx, encoding='utf-8')
            rep = ui_gate.check_path_report(fp, lang='en')
            hits = [f for f in rep.findings if f.rule_id == 'UI_DIV_CLICK_NO_SEMANTICS']
            self.assertEqual(hits, [])


    def test_giant_tsx_component_emits_non_blocking_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "Giant.tsx"
            body = (
                "const [x, setX] = useState(0);\nfetch('/api/x');\n"
                + ("const k = 1;\n" * 260)
            )
            f.write_text(body, encoding="utf-8")
            rep = ui_gate.check_path_report(f, lang="en")
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(
                [w.rule_id for w in rep.warnings],
                ["UI_GIANT_COMPONENT_OR_MIXED_CONCERNS"],
            )

    def test_giant_vue_component_positive_and_clean_negative(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            giant = Path(td) / "Giant.vue"
            giant.write_text(
                "<script setup>\nconst items = ref([]);\nawait fetch('/api/items');\n"
                + ("const n = 1;\n" * 255)
                + "</script>\n<template><div>ok</div></template>\n",
                encoding="utf-8",
            )
            rep_giant = ui_gate.check_path_report(giant, lang="en")
            self.assertEqual(rep_giant.status, "PASS")
            self.assertEqual(
                [w.rule_id for w in rep_giant.warnings],
                ["UI_GIANT_COMPONENT_OR_MIXED_CONCERNS"],
            )
            clean = Path(td) / "Clean.vue"
            clean.write_text(
                "<script setup>\nconst title = ref('ok');\n</script>\n"
                "<template><div>{{ title }}</div></template>\n",
                encoding="utf-8",
            )
            rep_clean = ui_gate.check_path_report(clean, lang="en")
            self.assertEqual(rep_clean.status, "PASS")
            self.assertEqual(list(rep_clean.warnings), [])

    def test_modern_framework_rules_ts_classes_xss_noreferrer_and_canary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ts_bad = base / "tokens.ts"
            ts_bad.write_text(
                'export const cls = "insp\\\\_\\\\_foot transition-all";\n'
                "el.innerHTML = userHtml;\n",
                encoding="utf-8",
            )
            rep_ts = ui_gate.check_path_report(ts_bad, lang="en")
            self.assertEqual(
                sorted(f.rule_id for f in rep_ts.findings),
                [
                    "UI_DANGEROUS_HTML_SINK",
                    "UI_TRANSITION_ALL",
                    "UI_TW_ESCAPED_CLASS_LITERAL",
                ],
            )
            jsx_ok = base / "Safe.tsx"
            jsx_ok.write_text(
                "export function Safe({ html }: { html: string }) {\n"
                '  return (<a href="https://example.com" target="_blank" rel="noreferrer">x</a>);\n'
                "}\n",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path_report(jsx_ok, lang="en").status, "PASS")
            jsx_warn = base / "Warn.tsx"
            jsx_warn.write_text(
                "export function Warn({ html }: { html: string }) {\n"
                '  return (<div className="border-l-4 rounded-xl" '
                "dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }}>"
                "{Date.now()}</div>);\n"
                "}\n",
                encoding="utf-8",
            )
            rep_warn = ui_gate.check_path_report(jsx_warn, lang="en")
            self.assertEqual(rep_warn.status, "PASS")
            self.assertEqual(
                sorted(w.rule_id for w in rep_warn.warnings),
                ["UI_MICRO_SLOP_BORDER", "UI_NONDETERMINISTIC_RENDER"],
            )
            html_safe = base / "static_inner.html"
            html_safe.write_text(
                '<script>el.innerHTML = ""; '
                'box.innerHTML = \'<p class="empty">Empty</p>\';</script>',
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path_report(html_safe, lang="en").findings, [])
            html_dyn = base / "dyn_inner.html"
            html_dyn.write_text(
                '<script>el.innerHTML = "<p>" + userInput + "</p>";</script>',
                encoding="utf-8",
            )
            self.assertEqual(
                [f.rule_id for f in ui_gate.check_path_report(html_dyn, lang="en").findings],
                ["UI_DANGEROUS_HTML_SINK"],
            )
            jsx_det = base / "Det.tsx"
            jsx_det.write_text(
                "export function Det({ ts }: { ts: string }) {\n"
                "  const payload = { startedAt: new Date().toISOString() };\n"
                "  return (<time data-p={payload.startedAt}>"
                "{new Date(ts).toLocaleString()}</time>);\n"
                "}\n",
                encoding="utf-8",
            )
            self.assertEqual(list(ui_gate.check_path_report(jsx_det, lang="en").warnings), [])
        canary_rep = ui_gate.check_path_report(
            ROOT / "evals" / "canaries" / "ui-slop-before", lang="en"
        )
        self.assertEqual(canary_rep.status, "FAIL")
        self.assertGreaterEqual(len(canary_rep.findings), 5)

    def test_rules_registry_ssot_parity(self) -> None:
        import json

        reg = json.loads((ROOT / "rules/registry.json").read_text(encoding="utf-8"))
        rules_md = (ROOT / "docs/rules.md").read_text(encoding="utf-8")
        reg_ids = {r["id"] for r in reg["rules"]}
        self.assertEqual(reg["total_rules"], len(reg["rules"]))
        all_gate_ids = (
            set(doc_gate.DOC_RULE_IDS)
            | set(ui_gate.UI_RULE_IDS)
            | set(be_gate.BE_RULE_IDS)
            | set(sec_gate.SEC_RULE_IDS)
            | set(db_gate.DB_RULE_IDS)
            | set(test_gate.TEST_RULE_IDS)
            | set(ai_gate.AI_RULE_IDS)
            | set(rel_gate.REL_RULE_IDS)
            | set(contract_gate.CONTRACT_RULE_IDS)
        )
        self.assertEqual(reg_ids, all_gate_ids)
        for entry in reg["rules"]:
            self.assertIn("owner", entry)
            self.assertIn("status", entry)
            self.assertIn(f'id="{entry["id"].lower()}"', rules_md)

    def test_wai_aria_space_or_enter_activation_not_flagged_as_ime_unsafe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok = Path(tmp) / "keys.js"
            ok.write_text(
                "el.addEventListener('keydown', (e) => {\n"
                "  if (e.key === ' ' || e.key === 'Enter') {\n"
                "    e.preventDefault();\n"
                "    activate(e.target);\n"
                "  }\n"
                "});\n",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path(ok, lang="en"), [])

            bad = Path(tmp) / "chat.js"
            bad.write_text(
                "input.addEventListener('keydown', (e) => {\n"
                "  if (e.key === 'Enter') {\n"
                "    e.preventDefault();\n"
                "    handleSubmit();\n"
                "  }\n"
                "});\n",
                encoding="utf-8",
            )
            self.assertEqual(
                [f.rule_id for f in ui_gate.check_path(bad, lang="en")],
                ["UI_IME_ENTER_UNSAFE"],
            )

    def test_high_risk_form_guard_catches_number_money_and_loading_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "BadPay.tsx"
            bad.write_text(
                "export function BadPay({ loading }: { loading: boolean }) {\n"
                "  return (\n"
                "    <form>\n"
                "      <input type='number' name='amount' />\n"
                "      <button type='submit' disabled={loading}>Pay</button>\n"
                "    </form>\n"
                "  );\n"
                "}\n",
                encoding="utf-8",
            )
            bad_rules = [f.rule_id for f in ui_gate.check_path(bad, lang="en")]
            self.assertEqual(
                bad_rules,
                ["UI_HIGH_RISK_FORM_GUARD", "UI_HIGH_RISK_FORM_GUARD"],
            )

            clean = Path(tmp) / "CleanPay.tsx"
            clean.write_text(
                "export function CleanPay({ loading }: { loading: boolean }) {\n"
                "  return (\n"
                "    <form>\n"
                "      <input type='text' inputMode='decimal' name='amount' />\n"
                "      <input type='number' name='seats' />\n"
                "      <button type='submit' aria-disabled={loading} "
                "aria-busy={loading}>Pay</button>\n"
                "    </form>\n"
                "  );\n"
                "}\n",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path(clean, lang="en"), [])

    def test_declared_css_vars_allowed_under_strict_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "motion.css").write_text(
                ":root { --gap: 16px; --s: 0.98; --m-fast: 120ms; }\n"
                ".ok { transition: var(--m-fast) opacity; transform: scale(var(--s)); }\n",
                encoding="utf-8",
            )
            (base / "view.html").write_text(
                "<div class='mt-(--gap) scale-[var(--s)]'></div>\n",
                encoding="utf-8",
            )
            rep_ok = ui_gate.check_path_report(base, lang="en")
            self.assertEqual(rep_ok.status, "PASS")
            self.assertEqual(rep_ok.findings, [])
            self.assertEqual(rep_ok.unknowns, [])

            zero_css = base / "zero.css"
            zero_css.write_text(
                ":root { --z: 0; }\n.bad { transform: scale(var(--z)); }\n",
                encoding="utf-8",
            )
            rep_zero = ui_gate.check_path_report(zero_css, lang="en")
            self.assertEqual(rep_zero.status, "FAIL")
            self.assertEqual([f.rule_id for f in rep_zero.findings], ["UI_SCALE_ZERO"])

    def test_ime_enter_early_return_guard_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ok = Path(tmp) / "ChatPanel.tsx"
            ok.write_text(
                "function handleKeyDown(e: any) {\n"
                "  if (\n"
                "    e.nativeEvent.isComposing ||\n"
                "    e.nativeEvent.keyCode === 229\n"
                "  ) {\n"
                "    return;\n"
                "  }\n"
                "  if (e.key === 'Enter' && !e.shiftKey) {\n"
                "    e.preventDefault();\n"
                "    onSend();\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            self.assertEqual(ui_gate.check_path(ok, lang="en"), [])


if __name__ == "__main__":
    unittest.main()
