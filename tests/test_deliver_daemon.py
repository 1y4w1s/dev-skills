from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deliver_daemon  # noqa: E402


class TestDeliverDaemon(unittest.TestCase):
    def test_daemon_caches_warm_check_and_invalidates_on_file_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "app.py"
            app.write_text("def ok(x: int) -> int:\n    return x + 1\n", encoding="utf-8")

            daemon = deliver_daemon.DeliverDaemon(port=0)
            port = daemon.start()
            try:
                r1 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertFalse(r1["cache_hit"])
                self.assertTrue(r1["passed"], r1)

                r2 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertTrue(r2["cache_hit"])
                self.assertLess(r2["daemon_ms"], 150.0)

                app.write_text(
                    "import pickle\ndef bad(b: bytes):\n    return pickle.loads(b)\n",
                    encoding="utf-8",
                )
                r3 = deliver_daemon.query_daemon(port, {"root": str(root), "lang": "en"})
                self.assertFalse(r3["cache_hit"])
                self.assertFalse(r3["passed"])
            finally:
                daemon.stop()


if __name__ == "__main__":
    unittest.main()
