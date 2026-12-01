from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_gate  # noqa: E402


class TestDeliverGate(unittest.TestCase):
    def test_check_and_hook_block_on_gate_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app.py").write_text(
                "import requests\nrequests.get(\x27https://x.test\x27, timeout=5)\n",
                encoding="utf-8",
            )
            self.assertEqual(deliver_gate.main(["check", str(base)]), 0)
            self.assertEqual(deliver_gate.main(["hook", str(base)]), 0)

            (base / "app.py").write_text(
                "import aiohttp\nasync def f(u):\n"
                "    async with aiohttp.ClientSession() as s:\n        return await s.get(u)\n",
                encoding="utf-8",
            )
            self.assertEqual(deliver_gate.main(["check", str(base)]), 1)
            self.assertEqual(deliver_gate.main(["hook", str(base)]), 2)

            self.assertEqual(
                deliver_gate.main(["check", str(base), "--exclude", "app.py"]),
                0,
            )
            with patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": str(base)}))):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            with patch.object(
                sys,
                "stdin",
                io.StringIO(json.dumps({"cwd": str(base), "stop_hook_active": True})),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 0)
            pre = {"cwd": str(base), "hook_event_name": "PreToolUse"}
            buf = io.StringIO()
            with (
                patch.object(sys, "stdin", io.StringIO(json.dumps(pre))),
                patch.object(sys, "stdout", buf),
            ):
                self.assertEqual(deliver_gate.main(["hook"]), 2)
            self.assertEqual(
                json.loads(buf.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny"
            )
            ro = {"cwd": str(base), "hook_event_name": "PreToolUse", "tool_name": "Read"}
            with patch.object(sys, "stdin", io.StringIO(json.dumps(ro))):
                self.assertEqual(deliver_gate.main(["hook"]), 0)

            script_path = str(ROOT / "scripts" / "deliver_gate.py")
            p_stop = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps({"cwd": str(base)}),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_stop.returncode, 2)
            self.assertEqual(json.loads(p_stop.stdout)["decision"], "block")

            p_write = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps(
                    {"cwd": str(base), "hook_event_name": "PreToolUse", "tool_name": "Write"}
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_write.returncode, 2)
            self.assertEqual(
                json.loads(p_write.stdout)["hookSpecificOutput"]["permissionDecision"], "deny"
            )

            p_read = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps(
                    {"cwd": str(base), "hook_event_name": "PreToolUse", "tool_name": "Read"}
                ),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_read.returncode, 0)

            cn_dir = base / "中文目录"
            cn_dir.mkdir()
            (cn_dir / "clean.py").write_text(
                "import requests\nrequests.get('https://x.test', timeout=5)\n",
                encoding="utf-8",
            )
            p_cn = subprocess.run(
                [sys.executable, script_path, "hook"],
                input=json.dumps({"cwd": str(cn_dir)}, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(p_cn.returncode, 0, p_cn.stdout + p_cn.stderr)


if __name__ == "__main__":
    unittest.main()
