from __future__ import annotations

import hashlib
import http.client
import json
import os
import subprocess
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


def default_state_file(root: Path) -> Path:
    key = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path.home() / ".dev-skills" / "daemon" / f"{key}.json"


def resolve_running_daemon_port(
    root: Path, *, state_file: Path | None = None
) -> int | None:
    sf = state_file or default_state_file(root)
    if not sf.is_file():
        return None
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        port = int(data.get("port") or 0)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if port <= 0:
        return None
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.25)
    try:
        conn.request("GET", "/health")
        resp = conn.getresponse()
        if resp.status == 200:
            return port
    except OSError:
        try:
            sf.unlink(missing_ok=True)
        except OSError:
            pass
    finally:
        conn.close()
    return None


class DeliverDaemon:
    def __init__(
        self,
        port: int = 0,
        *,
        idle_timeout_sec: float = 1800.0,
        state_file: Path | None = None,
        root: Path | None = None,
    ) -> None:
        self._cache: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self._index_cache: dict[str, tuple[str, Any]] = {}
        self._lock = threading.Lock()
        self._idle_timeout_sec = max(0.0, float(idle_timeout_sec))
        self._last_activity = time.monotonic()
        self._state_file = state_file or (default_state_file(root) if root is not None else None)
        self._root = root.resolve() if root is not None else None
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
                daemon_ref._last_activity = time.monotonic()
                if self.path == "/health":
                    with daemon_ref._lock:
                        cached = len(daemon_ref._cache)
                        idx_cnt = len(daemon_ref._index_cache)
                    self._send_json(
                        200,
                        {"status": "ok", "cached_entries": cached, "indexed_repos": idx_cnt},
                    )
                    return
                self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:
                daemon_ref._last_activity = time.monotonic()
                if self.path not in {"/check", "/callers"}:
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
                t0 = time.perf_counter()
                fp = _compute_tree_fingerprint(root)
                if self.path == "/callers":
                    symbol = str(req.get("symbol") or "").strip()
                    touched = str(req.get("touched_file") or "").replace("\\", "/")
                    with daemon_ref._lock:
                        cached_idx = daemon_ref._index_cache.get(str(root))
                    idx_hit = cached_idx is not None and cached_idx[0] == fp
                    if idx_hit:
                        idx_obj = cached_idx[1]
                    else:
                        import repo_index  # noqa: E402

                        idx_obj = repo_index.build_repo_index(root)
                        with daemon_ref._lock:
                            daemon_ref._index_cache[str(root)] = (fp, idx_obj)
                    callers: list[str] = []
                    if symbol:
                        seen_c: set[str] = set()
                        def_files = list(getattr(idx_obj, "defined_symbols", {}).keys())
                        for caller_sym, callees in getattr(idx_obj, "call_edges", {}).items():
                            if not any(
                                c == symbol or c.endswith(f".{symbol}") for c in callees
                            ):
                                continue
                            mod_prefix = (
                                caller_sym.rsplit(".", 1)[0]
                                if "." in caller_sym
                                else caller_sym
                            )
                            matched_file = next(
                                (
                                    rf
                                    for rf in def_files
                                    if rf != touched
                                    and (
                                        rf.rsplit(".", 1)[0].replace("/", ".") == mod_prefix
                                        or rf == caller_sym
                                    )
                                ),
                                caller_sym,
                            )
                            if matched_file != touched and matched_file not in seen_c:
                                seen_c.add(matched_file)
                                callers.append(matched_file)
                    self._send_json(
                        200,
                        {
                            "callers": callers[:8],
                            "cache_hit": idx_hit,
                            "daemon_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        },
                    )
                    return
                diff_base = req.get("diff_base")
                lang = str(req.get("lang") or "en")
                profile = str(req.get("profile") or "strict")
                fail_on = req.get("fail_on")
                cache_key = (str(root), str(diff_base or ""), lang, profile)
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
                    profile=profile,
                    fail_on=fail_on,
                    strict_unknown=bool(req.get("strict_unknown", True)),
                    no_suppress=bool(req.get("no_suppress", False)),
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
        self._stop_event = threading.Event()
        self._watchdog: threading.Thread | None = None

    def write_state(self) -> None:
        if self._state_file is None:
            return
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "port": self.port,
            "pid": os.getpid(),
            "root": str(self._root or Path(".").resolve()),
        }
        self._state_file.write_text(json.dumps(payload), encoding="utf-8")

    def _start_idle_watchdog(self) -> None:
        if self._idle_timeout_sec <= 0:
            return

        def _watch() -> None:
            while not self._stop_event.wait(timeout=min(5.0, self._idle_timeout_sec)):
                if (time.monotonic() - self._last_activity) >= self._idle_timeout_sec:
                    self.server.shutdown()
                    break

        self._watchdog = threading.Thread(target=_watch, daemon=True)
        self._watchdog.start()

    def start(self) -> int:
        self.write_state()
        self._start_idle_watchdog()
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._stop_event.set()
        self.server.shutdown()
        self.server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self._state_file is not None:
            try:
                self._state_file.unlink(missing_ok=True)
            except OSError:
                pass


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


def query_daemon_callers(
    port: int, payload: dict[str, Any], *, timeout_sec: float = 1.5
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout_sec)
    try:
        conn.request(
            "POST",
            "/callers",
            body=data,
            headers={"Content-Type": "application/json", "Content-Length": str(len(data))},
        )
        resp = conn.getresponse()
        return json.loads(resp.read().decode("utf-8"))
    finally:
        conn.close()


def ensure_daemon_background(
    root: Path, *, idle_ttl: float = 1800.0, wait_sec: float = 0.25
) -> int | None:
    running = resolve_running_daemon_port(root)
    if running is not None:
        return running
    gate_script = SCRIPTS_DIR / "deliver_gate.py"
    if not gate_script.is_file():
        return None
    cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
        subprocess, "DETACHED_PROCESS", 0
    )
    try:
        subprocess.Popen(
            [sys.executable, str(gate_script), "serve", str(root), "--idle-ttl", str(idle_ttl)],
            cwd=str(SCRIPTS_DIR),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=cflags,
            close_fds=(os.name != "nt"),
        )
    except OSError:
        return None
    deadline = time.monotonic() + max(0.0, wait_sec)
    while time.monotonic() < deadline:
        port = resolve_running_daemon_port(root)
        if port is not None:
            return port
        time.sleep(0.05)
    return None
