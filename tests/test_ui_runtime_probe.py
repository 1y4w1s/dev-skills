from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ui_runtime_probe  # noqa: E402


class _FakeConsoleMsg:
    def __init__(self, msg_type: str, text: str) -> None:
        self.type = msg_type
        self.text = text


class _FakePage:
    def __init__(
        self,
        metrics: dict[str, Any],
        goto_error: Exception | None = None,
        console_msgs: list[_FakeConsoleMsg] | None = None,
        page_errors: list[str] | None = None,
    ) -> None:
        self._metrics = metrics
        self._goto_error = goto_error
        self._console_msgs = console_msgs or []
        self._page_errors = page_errors or []
        self._handlers: dict[str, list[Any]] = {}

    def on(self, event: str, handler: Any) -> None:
        self._handlers.setdefault(event, []).append(handler)

    def goto(self, _url: str, wait_until: str = "load") -> None:
        if self._goto_error is not None:
            raise self._goto_error
        for msg in self._console_msgs:
            for fn in self._handlers.get("console", []):
                fn(msg)
        for err in self._page_errors:
            for fn in self._handlers.get("pageerror", []):
                fn(err)

    def evaluate(self, _script: str, _arg: Any) -> dict[str, Any]:
        return self._metrics


class _FakeContext:
    def __init__(
        self,
        metrics: dict[str, Any],
        goto_error: Exception | None = None,
        console_msgs: list[_FakeConsoleMsg] | None = None,
        page_errors: list[str] | None = None,
    ) -> None:
        self._metrics = metrics
        self._goto_error = goto_error
        self._console_msgs = console_msgs
        self._page_errors = page_errors

    def new_page(self) -> _FakePage:
        return _FakePage(
            self._metrics,
            goto_error=self._goto_error,
            console_msgs=self._console_msgs,
            page_errors=self._page_errors,
        )

    def close(self) -> None:
        return None


class _FakeBrowser:
    def __init__(
        self,
        metrics: dict[str, Any],
        goto_error: Exception | None = None,
        console_msgs: list[_FakeConsoleMsg] | None = None,
        page_errors: list[str] | None = None,
    ) -> None:
        self._metrics = metrics
        self._goto_error = goto_error
        self._console_msgs = console_msgs
        self._page_errors = page_errors

    def new_context(self, **_kwargs: Any) -> _FakeContext:
        return _FakeContext(
            self._metrics,
            goto_error=self._goto_error,
            console_msgs=self._console_msgs,
            page_errors=self._page_errors,
        )

    def close(self) -> None:
        return None


class _FakePlaywrightModule:
    def __init__(
        self,
        metrics: dict[str, Any],
        goto_error: Exception | None = None,
        console_msgs: list[_FakeConsoleMsg] | None = None,
        page_errors: list[str] | None = None,
    ) -> None:
        self._metrics = metrics
        self._goto_error = goto_error
        self._console_msgs = console_msgs
        self._page_errors = page_errors

    def sync_playwright(self) -> Any:
        metrics = self._metrics
        goto_error = self._goto_error
        console_msgs = self._console_msgs
        page_errors = self._page_errors

        class _Ctx:
            def __enter__(self_inner) -> Any:
                class _P:
                    class chromium:
                        @staticmethod
                        def launch(headless: bool = True) -> _FakeBrowser:
                            return _FakeBrowser(
                                metrics,
                                goto_error=goto_error,
                                console_msgs=console_msgs,
                                page_errors=page_errors,
                            )

                return _P()

            def __exit__(self_inner, *_args: Any) -> None:
                return None

        return _Ctx()


CLEAN_METRICS = {
    "horizontal_overflow_px": 0,
    "broken_images": [],
    "distorted_images": [],
    "small_hit_targets": [],
    "missing_tabular_nums": [],
    "low_contrast": [],
    "active_motion_under_reduced_motion": [],
}


class TestUiRuntimeProbe(unittest.TestCase):
    def test_missing_runtime_returns_explicit_skipped_never_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "index.html"
            html.write_text("<!doctype html><html><body>ok</body></html>", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                code_default = ui_runtime_probe.main(
                    [str(html), "--format", "json"],
                    playwright_loader=lambda: None,
                )
            self.assertEqual(code_default, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "SKIPPED_MISSING_RUNTIME")
            self.assertIsNone(payload["passed"])

            buf_req = io.StringIO()
            with redirect_stdout(buf_req):
                code_req = ui_runtime_probe.main(
                    [str(html), "--format", "json", "--require-runtime"],
                    playwright_loader=lambda: None,
                )
            self.assertEqual(code_req, 3)

    def test_page_navigation_crash_returns_error_not_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "index.html"
            html.write_text("<!doctype html><html><body>ok</body></html>", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                code = ui_runtime_probe.main(
                    [str(html), "--format", "json"],
                    playwright_loader=lambda: _FakePlaywrightModule(
                        {},
                        goto_error=RuntimeError("navigation crashed"),
                    ),
                )
            self.assertEqual(code, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "ERROR")
            self.assertFalse(payload["passed"])
            self.assertIn("navigation crashed", payload["reason"])

    def test_console_and_page_errors_captured_by_listeners_trigger_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "index.html"
            html.write_text("<!doctype html><html><body>ok</body></html>", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                code = ui_runtime_probe.main(
                    [str(html), "--format", "json"],
                    playwright_loader=lambda: _FakePlaywrightModule(
                        CLEAN_METRICS,
                        console_msgs=[
                            _FakeConsoleMsg("log", "ignored info"),
                            _FakeConsoleMsg("error", "Failed to load resource: 404"),
                        ],
                        page_errors=["Uncaught TypeError: boom"],
                    ),
                )
            self.assertEqual(code, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "FAIL")
            self.assertFalse(payload["passed"])
            vp0 = payload["viewports"][0]
            self.assertEqual(vp0["console_errors"], ["Failed to load resource: 404"])
            self.assertEqual(vp0["page_errors"], ["Uncaught TypeError: boom"])

    def test_runtime_pass_and_fail_paths_including_reduced_motion(self) -> None:
        failing_metrics = {
            "horizontal_overflow_px": 48,
            "broken_images": ["missing.png"],
            "distorted_images": [],
            "small_hit_targets": [{"tag": "button", "text": "x", "width": 20, "height": 20}],
            "missing_tabular_nums": [{"text": "1234", "fontVariantNumeric": "normal"}],
            "low_contrast": [{"tag": "p", "text": "muted", "ratio": 2.1, "threshold": 4.5}],
            "active_motion_under_reduced_motion": [
                {"tag": "div", "transitionDuration": "0.3s", "animationDuration": "0s"}
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "index.html"
            html.write_text("<!doctype html><html><body>ok</body></html>", encoding="utf-8")

            buf_ok = io.StringIO()
            with redirect_stdout(buf_ok):
                code_ok = ui_runtime_probe.main(
                    [str(html), "--format", "json"],
                    playwright_loader=lambda: _FakePlaywrightModule(CLEAN_METRICS),
                )
            self.assertEqual(code_ok, 0)
            ok_out = json.loads(buf_ok.getvalue())
            self.assertEqual(ok_out["status"], "PASS")
            self.assertTrue(ok_out["passed"])
            self.assertEqual(len(ok_out["viewports"]), 5)

            buf_bad = io.StringIO()
            with redirect_stdout(buf_bad):
                code_bad = ui_runtime_probe.main(
                    [str(html), "--format", "json"],
                    playwright_loader=lambda: _FakePlaywrightModule(failing_metrics),
                )
            self.assertEqual(code_bad, 1)
            bad_out = json.loads(buf_bad.getvalue())
            self.assertEqual(bad_out["status"], "FAIL")
            self.assertFalse(bad_out["passed"])

    def test_safe_interaction_probe_detects_modal_focus_and_overflow(self) -> None:
        class _FakeBtn:
            def is_enabled(self) -> bool:
                return True

            def inner_text(self, timeout: int = 300) -> str:
                return "Open Settings"

            def get_attribute(self, _name: str) -> str | None:
                return None

            def click(self, timeout: int = 1000) -> None:
                return None

        class _FakeLocator:
            def count(self) -> int:
                return 1

            def nth(self, _i: int) -> _FakeBtn:
                return _FakeBtn()

        class _FakeKeyboard:
            def __init__(self) -> None:
                self.keys: list[str] = []

            def press(self, key: str) -> None:
                self.keys.append(key)

        class _InteractivePage:
            def __init__(self) -> None:
                self.keyboard = _FakeKeyboard()

            def locator(self, _sel: str) -> _FakeLocator:
                return _FakeLocator()

            def evaluate(self, _script: str) -> dict[str, Any]:
                return {"overflow": 24, "hasModal": True, "modalFocusOk": False}

        page = _InteractivePage()
        issues = ui_runtime_probe._run_safe_interaction_probe(page)
        kinds = {i["kind"] for i in issues}
        self.assertEqual(kinds, {"interaction_overflow", "modal_focus_not_trapped"})
        self.assertEqual(page.keyboard.keys, ["Tab", "Escape"])


    def test_axe_core_violations_trigger_fail(self) -> None:
        class _AxePage(_FakePage):
            def __init__(self) -> None:
                super().__init__(CLEAN_METRICS)
                self.injected = False
            def add_script_tag(self, content: str = "") -> None:
                self.injected = bool(content)
            def evaluate(self, script: str, arg: Any = None) -> Any:
                if "window.axe.run" in script:
                    return [{"id": "button-name", "impact": "critical", "nodes": 1}]
                return super().evaluate(script, arg)
        class _AxeCtx(_FakeContext):
            def new_page(self) -> _FakePage:
                return _AxePage()
        class _AxeBrowser(_FakeBrowser):
            def new_context(self, **_kw: Any) -> _FakeContext:
                return _AxeCtx(CLEAN_METRICS)
        class _AxePW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _AxeBrowser(CLEAN_METRICS))
                        ch = type("Ch", (), {"launch": lnch})
                        return type("P", (), {"chromium": ch})()
                    def __exit__(self_inner, *_a): return None
                return _C()
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            axe_js = Path(tmp) / "axe.min.js"
            axe_js.write_text("window.axe={};", encoding="utf-8")
            rep = ui_runtime_probe.probe_target(
                str(html), playwright_loader=lambda: _AxePW(), axe_script_path=axe_js
            )
            self.assertEqual(rep["status"], "FAIL")
            self.assertEqual(rep["viewports"][0]["axe_engine"], "axe-core")
            self.assertEqual(rep["viewports"][0]["axe_violations"][0]["id"], "button-name")

    def test_require_runtime_returns_unknown_when_axe_unavailable(self) -> None:
        class _CleanPW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _FakeBrowser(CLEAN_METRICS))
                        ch = type("Ch", (), {"launch": lnch})
                        return type("P", (), {"chromium": ch})()
                    def __exit__(self_inner, *_a): return None
                return _C()
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            missing_axe = Path(tmp) / "missing_axe.js"
            rep = ui_runtime_probe.probe_target(
                str(html),
                playwright_loader=lambda: _CleanPW(),
                axe_script_path=missing_axe,
                require_runtime=True,
            )
            self.assertEqual(rep["status"], "UNKNOWN")
            self.assertIsNone(rep["passed"])

    def test_gradient_skip_does_not_unknown_and_baseline_compare_detects_regression(self) -> None:
        grad_metrics = {**CLEAN_METRICS, "skipped_contrast_count": 3}

        class _GradPW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _FakeBrowser(grad_metrics))
                        ch = type("Ch", (), {"launch": lnch})
                        return type("P", (), {"chromium": ch})()

                    def __exit__(self_inner, *_a):
                        return None

                return _C()

        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            rep = ui_runtime_probe.probe_target(
                str(html), playwright_loader=lambda: _GradPW(), require_runtime=False
            )
            self.assertEqual(rep["status"], "PASS")
            bl = Path(tmp) / "baseline.json"
            bl.write_text(json.dumps(rep), encoding="utf-8")
            cur_bad = {
                **rep,
                "viewports": [
                    {**vp, "duplicate_ids": ["dup-id"]} for vp in rep["viewports"]
                ],
            }
            regs = ui_runtime_probe._compare_against_baseline(cur_bad, rep)
            self.assertEqual(len(regs), 5)
            self.assertEqual(regs[0]["metric"], "duplicate_ids")


    def test_cls_and_stress_overflow_fail_when_exceeded(self) -> None:
        class _StressPage:
            def __init__(self) -> None:
                self.url = 'about:blank'
            def on(self, *_a) -> None: pass
            def goto(self, u, **_k) -> None: self.url = u
            def evaluate(self, js, arg=None):
                if '__devSkillsClsObs' in str(js) and 'takeRecords' in str(js):
                    return 0.24
                if 'dirtyText' in str(js):
                    return 48
                return CLEAN_METRICS
        class _StressBrowser:
            def new_context(self, **_k):
                return type(
                    'Ctx', (), {'new_page': lambda _s: _StressPage(), 'close': lambda _s: None}
                )()
            def close(self) -> None: pass
        class _StressPW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _StressBrowser())
                        return type('P', (), {'chromium': type('Ch', (), {'launch': lnch})})()
                    def __exit__(self_inner, *_a): return None
                return _C()
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / 'i.html'
            html.write_text('<!doctype html><html><body></body></html>', encoding='utf-8')
            rep = ui_runtime_probe.probe_target(
                str(html),
                playwright_loader=lambda: _StressPW(),
                interact=True,
                stress=True,
            )
            self.assertEqual(rep['status'], 'FAIL')
            desk = next(v for v in rep['viewports'] if v['viewport'] == 'desktop_1440x900')
            self.assertGreater(desk['cls_score'], 0.1)
            self.assertEqual(desk['stress_overflow_px'], 48)


    def test_screenshot_capture_writes_viewport_png_paths(self) -> None:
        class _ShotPage:
            def __init__(self) -> None:
                self.url = 'about:blank'
            def on(self, *_a) -> None: pass
            def goto(self, u, **_k) -> None: self.url = u
            def evaluate(self, _js, _arg=None): return CLEAN_METRICS
            def screenshot(self, *, path: str, full_page: bool = False) -> None:
                Path(path).write_bytes(b'PNG_STUB')
        class _ShotBrowser:
            def new_context(self, **_k):
                return type(
                    'Ctx', (), {'new_page': lambda _s: _ShotPage(), 'close': lambda _s: None}
                )()
            def close(self) -> None: pass
        class _ShotPW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _ShotBrowser())
                        return type('P', (), {'chromium': type('Ch', (), {'launch': lnch})})()
                    def __exit__(self_inner, *_a): return None
                return _C()
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / 'i.html'
            shot_dir = Path(tmp) / 'shots'
            html.write_text('<!doctype html><html><body></body></html>', encoding='utf-8')
            rep = ui_runtime_probe.probe_target(
                str(html),
                playwright_loader=lambda: _ShotPW(),
                screenshot_dir=shot_dir,
            )
            self.assertEqual(rep['status'], 'PASS')
            self.assertTrue((shot_dir / 'desktop_1440x900.png').is_file())
            self.assertTrue((shot_dir / 'mobile_375x812.png').is_file())


    def test_halfscreen_action_evaporated_detected(self) -> None:
        class _HalfPage(_FakePage):
            def __init__(self, width: int) -> None:
                actions = ["button:Save", "button:Export"] if width >= 1440 else ["button:Save"]
                super().__init__({**CLEAN_METRICS, "visible_actions": actions})

        class _HalfBrowser(_FakeBrowser):
            def new_context(self, **kwargs: Any) -> _FakeContext:
                w = int((kwargs.get("viewport") or {}).get("width", 1440))
                ctx = _FakeContext(CLEAN_METRICS)
                ctx.new_page = lambda: _HalfPage(w)  # type: ignore[method-assign]
                return ctx

        class _HalfPW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _HalfBrowser(CLEAN_METRICS))
                        return type("P", (), {"chromium": type("Ch", (), {"launch": lnch})})()
                    def __exit__(self_inner, *_a): return None
                return _C()

        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            rep = ui_runtime_probe.probe_target(str(html), playwright_loader=lambda: _HalfPW())
            self.assertEqual(rep["status"], "FAIL")
            half = next(v for v in rep["viewports"] if v["viewport"] == "halfscreen_820x900")
            self.assertEqual(half["halfscreen_action_evaporated"], ["button:Export"])

    def test_hover_layout_shift_detected(self) -> None:
        class _ShiftBtn:
            def __init__(self) -> None:
                self._hovered = False
            def is_enabled(self) -> bool: return True
            def inner_text(self, timeout: int = 300) -> str: return "Menu"
            def get_attribute(self, _n: str) -> str | None: return None
            def bounding_box(self) -> dict[str, float]:
                y = 28.0 if self._hovered else 20.0
                return {"x": 10.0, "y": y, "width": 80.0, "height": 32.0}
            def hover(self, timeout: int = 1500) -> None:
                self._hovered = True
            def click(self, timeout: int = 3000) -> None: return None

        class _Loc:
            def count(self) -> int: return 1
            def nth(self, _i: int) -> _ShiftBtn: return _ShiftBtn()

        class _Kbd:
            def press(self, _k: str) -> None: return None

        class _Page:
            def __init__(self) -> None:
                self.keyboard = _Kbd()
            def locator(self, _s: str) -> _Loc: return _Loc()
            def evaluate(self, _js: str) -> dict[str, Any]:
                return {"overflow": 0, "hasModal": False, "modalFocusOk": True}

        issues = ui_runtime_probe._run_safe_interaction_probe(_Page())
        shifts = [i for i in issues if i.get("kind") == "hover_layout_shift"]
        self.assertEqual(len(shifts), 1)
        self.assertGreater(shifts[0]["shift_y_px"], 2.0)

    def test_hit_target_overlap_and_severe_truncation_trigger_fail(self) -> None:
        bad = {
            **CLEAN_METRICS,
            "hit_target_overlap": [{"a": "#btn1", "b": "#btn2", "overlap_px": 120}],
            "severe_text_truncation": [{"selector": ".lbl", "text": "Long", "clientWidth": 12}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            rep = ui_runtime_probe.probe_target(
                str(html), playwright_loader=lambda: _FakePlaywrightModule(bad)
            )
            self.assertEqual(rep["status"], "FAIL")
            self.assertFalse(rep["passed"])

    def test_theme_both_runs_light_and_dark_schemes(self) -> None:
        seen_schemes: list[str | None] = []

        class _ThemeBrowser(_FakeBrowser):
            def new_context(self, **kwargs: Any) -> _FakeContext:
                seen_schemes.append(kwargs.get("color_scheme"))
                return super().new_context(**kwargs)

        class _ThemePW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        lnch = staticmethod(lambda **_k: _ThemeBrowser(CLEAN_METRICS))
                        return type("P", (), {"chromium": type("Ch", (), {"launch": lnch})})()
                    def __exit__(self_inner, *_a): return None
                return _C()

        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            rep = ui_runtime_probe.probe_target(
                str(html), playwright_loader=lambda: _ThemePW(), theme="both"
            )
            self.assertEqual(rep["status"], "PASS")
            self.assertEqual(seen_schemes.count("light"), 5)
            self.assertEqual(seen_schemes.count("dark"), 5)
            self.assertEqual(len(rep["viewports"]), 10)

    def test_network_410_fails_while_err_aborted_ignored(self) -> None:
        class _Resp:
            def __init__(self, status: int, url: str) -> None:
                self.status = status
                self.url = url
                self.request = type("Req", (), {"method": "GET"})()

        class _ReqFail:
            def __init__(self, info: str, url: str) -> None:
                self.failure = type("Fail", (), {"information": info})()
                self.url = url

        class _NetPage:
            def __init__(self) -> None:
                self._h: dict[str, list[Any]] = {}
            def on(self, ev: str, fn: Any) -> None:
                self._h.setdefault(ev, []).append(fn)

        p1_page = _NetPage()
        c1, pe1, n1 = [], [], []
        ui_runtime_probe._attach_error_listeners(p1_page, c1, pe1, n1)
        for fn in p1_page._h.get("requestfailed", []):
            fn(_ReqFail("net::ERR_ABORTED", "http://127.0.0.1/route-cancel"))
        for fn in p1_page._h.get("console", []):
            fn(_FakeConsoleMsg("error", "Failed to load resource: net::ERR_ABORTED"))
        self.assertEqual(n1, [])
        self.assertEqual(c1, [])

        p2_page = _NetPage()
        c2, pe2, n2 = [], [], []
        ui_runtime_probe._attach_error_listeners(p2_page, c2, pe2, n2)
        for fn in p2_page._h.get("response", []):
            fn(_Resp(410, "http://127.0.0.1/api/gone"))
        self.assertEqual(n2, ["410 GET /api/gone"])

    def test_channel_option_forwarded_to_chromium_launch(self) -> None:
        launch_calls: list[dict[str, Any]] = []

        class _ChanPW:
            def sync_playwright(self) -> Any:
                class _C:
                    def __enter__(self_inner):
                        def _launch(**kwargs: Any) -> _FakeBrowser:
                            launch_calls.append(kwargs)
                            return _FakeBrowser(CLEAN_METRICS)
                        ch = type("Ch", (), {"launch": staticmethod(_launch)})
                        return type("P", (), {"chromium": ch})()
                    def __exit__(self_inner, *_a): return None
                return _C()

        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "i.html"
            html.write_text("<!doctype html><html><body></body></html>", encoding="utf-8")
            rep = ui_runtime_probe.probe_target(
                str(html), playwright_loader=lambda: _ChanPW(), channel="msedge"
            )
            self.assertEqual(rep["status"], "PASS")
            self.assertEqual(len(launch_calls), 1)
            self.assertEqual(launch_calls[0].get("channel"), "msedge")


if __name__ == "__main__":
    unittest.main()
