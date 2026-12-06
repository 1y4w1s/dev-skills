from __future__ import annotations

import http.client
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import deliver_gate  # noqa: E402
import gate_common  # noqa: E402


def _compute_tree_fingerprint(root: Path, exclude_paths: tuple[str, ...] = ()) -> str:
    files = gate_common.walk_files_pruned(
        root, {".git", ".venv", "venv", "node_modules", "__pycache__"}
    )
    parts: list[str] = []
    for fp in files:
        rel = fp.relative_to(root).as_posix()
        if any(rel == ex or rel.startswith(ex + "/") for ex in exclude_paths):
            continue
        try:
            st = fp.stat()
            parts.append(f"{rel}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            continue
    return "|".join(parts)


class DeliverDaemon:
    def __init__(self, port: int = 0) -> None:
        self._cache: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._lock = threading.Lock()
        daemon_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                del fmt, args

            def _send_json(self, code: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path == "/health":
                    with daemon_ref._lock:
                        cached = len(daemon_ref._cache)
                    self._send_json(200, {"status": "ok", "cached_entries": cached})
                    return
                self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:
                if self.path != "/check":
                    self._send_json(404, {"error": "not found"})
                    return
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    req = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self._send_json(400, {"error": f"bad json: {exc}"})
                    return
                root = Path(str(req.get("root") or ".")).resolve()
                diff_base = req.get("diff_base")
                lang = str(req.get("lang") or "en")
                t0 = time.perf_counter()
                fp = _compute_tree_fingerprint(root)
                cache_key = (str(root), str(diff_base or ""), lang)
                with daemon_ref._lock:
                    cached = daemon_ref._cache.get(cache_key)
                if cached is not None and cached.get("fingerprint") == fp:
                    rep = dict(cached["report"])
                    rep["cache_hit"] = True
                    rep["daemon_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                    self._send_json(200, rep)
                    return

                rep = deliver_gate.run_deliver_gate(
                    root,
                    lang=lang,
                    diff_base=diff_base,
                    strict_unknown=bool(req.get("strict_unknown", True)),
                )
                with daemon_ref._lock:
                    daemon_ref._cache[cache_key] = {"fingerprint": fp, "report": rep}
                out_rep = dict(rep)
                out_rep["cache_hit"] = False
                out_rep["daemon_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                self._send_json(200, out_rep)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self.port = int(self.server.server_address[1])
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


def query_daemon(
    port: int, payload: dict[str, Any], *, timeout_sec: float = 10.0
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout_sec)
    try:
        conn.request(
            "POST",
            "/check",
            body=data,
            headers={"Content-Type": "application/json", "Content-Length": str(len(data))},
        )
        resp = conn.getresponse()
        return json.loads(resp.read().decode("utf-8"))
    finally:
        conn.close()
