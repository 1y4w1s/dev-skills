from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_doctor(target: Path) -> dict[str, Any]:
    import contextlib
    import io
    import tempfile
    from unittest.mock import patch  # gate-ignore: BE_PROD_MOCK_OR_FIXTURE_IMPORT - doctor probe

    import deliver_gate

    root = target.resolve()
    checks: list[dict[str, Any]] = []

    def _probe_hook(
        stdin_text: str,
        *,
        env_extra: dict[str, str] | None = None,
        slow_sec: float = 0.0,
        raise_err: bool = False,
    ) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "app.py").write_text("x = 1\n", encoding="utf-8")
            env_map = {
                "DEV_SKILLS_HOOK_STATE_DIR": str(td_path / "state"),
                "DEV_SKILLS_DAEMON_AUTO_LAUNCH": "0",
            }
            if env_extra:
                env_map.update(env_extra)
            out_buf = io.StringIO()
            release_ev = threading.Event()
            try:
                with (
                    patch.dict(os.environ, env_map, clear=False),
                    patch.object(sys, "stdin", io.StringIO(stdin_text)),
                    patch.object(sys.stdin, "isatty", return_value=False),
                    contextlib.redirect_stdout(out_buf),
                ):
                    cur_mod = deliver_gate
                    if slow_sec > 0:
                        def _slow(*_a: Any, **_kw: Any) -> dict[str, Any]:
                            release_ev.wait(timeout=slow_sec)
                            return {"passed": True, "failures": []}

                        with patch.object(cur_mod, "run_deliver_gate", side_effect=_slow):
                            rc = deliver_gate.main(["hook", str(td_path)])
                    elif raise_err:
                        with patch.object(
                            cur_mod,
                            "run_deliver_gate",
                            side_effect=RuntimeError("doctor_injected_error"),
                        ):
                            rc = deliver_gate.main(["hook", str(td_path)])
                    else:
                        rc = deliver_gate.main(["hook", str(td_path)])
            finally:
                release_ev.set()
            return rc, out_buf.getvalue()

    rc_bad_json, out_bad_json = _probe_hook("{not-json")
    checks.append(
        {
            "name": "hook_malformed_json_fail_closed",
            "passed": rc_bad_json == 2 and '"block"' in out_bad_json,
            "detail": f"exit={rc_bad_json}",
        }
    )

    rc_empty, out_empty = _probe_hook("")
    checks.append(
        {
            "name": "hook_empty_payload_fail_closed",
            "passed": rc_empty == 2 and '"block"' in out_empty,
            "detail": f"exit={rc_empty}",
        }
    )

    with tempfile.TemporaryDirectory() as td_to:
        tp = Path(td_to)
        (tp / "app.py").write_text("x = 1\n", encoding="utf-8")
        ev_edit = json.dumps(
            {
                "cwd": str(tp),
                "hook_event_name": "PreToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": str(tp / "app.py")},
            }
        )
        rc_to, out_to = _probe_hook(
            ev_edit,
            env_extra={"DEV_SKILLS_HOOK_TIMEOUT_SEC": "0.05", "DEV_SKILLS_HOOK_FAIL_OPEN": "0"},
            slow_sec=0.5,
        )
        checks.append(
            {
                "name": "hook_watchdog_timeout_fail_closed",
                "passed": rc_to == 2 and "HOOK_WATCHDOG_TIMEOUT" in out_to,
                "detail": f"exit={rc_to}",
            }
        )
        rc_err, out_err = _probe_hook(ev_edit, raise_err=True)
        checks.append(
            {
                "name": "hook_internal_error_fail_closed",
                "passed": rc_err == 2 and "deliver_gate hook internal error" in out_err,
                "detail": f"exit={rc_err}",
            }
        )

    path_blk = deliver_gate._inspect_tool_path(root / "./.claude/settings.json", root, "Write")
    bash_blk = deliver_gate._inspect_bash_command("rm -rf ./scripts", root)
    checks.append(
        {
            "name": "hook_path_and_guard_dir_protection",
            "passed": bool(path_blk and bash_blk),
            "detail": "normalized relative path and guardrail dir guards active",
        }
    )

    vc_cmd = deliver_gate._resolve_vibecheck_cmd()
    checks.append(
        {
            "name": "vibecheck_availability",
            "passed": True,
            "optional": True,
            "detail": f"available ({vc_cmd[0]})" if vc_cmd else "not found (optional)",
        }
    )

    all_ok = all(bool(c["passed"]) for c in checks)
    return {
        "status": "PASS" if all_ok else "FAIL",
        "passed": all_ok,
        "target": str(root),
        "checks": checks,
    }


