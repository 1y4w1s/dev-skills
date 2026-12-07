from __future__ import annotations

import hashlib
import http.client
import json
import os
import secrets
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

MAX_BODY_BYTES = 1_048_576
MAX_CACHE_ENTRIES = 64
_LOCAL_TOKENS: dict[int, str] = {}


def _daemon_code_version() -> str:
    h = hashlib.sha256()
    for name in ("deliver_daemon.py", "deliver_gate.py"):
        fp = SCRIPTS_DIR / name
        if fp.is_file():
            h.update(fp.read_bytes())
    return h.hexdigest()[:16]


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


def _read_state_info(
    root: Path, *, state_file: Path | None = None
) -> tuple[int | None, str | None]:
    sf = state_file or default_state_file(root)
    if not sf.is_file():
        return None, None
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
        port = int(data.get("port") or 0)
        tok = str(data.get("token") or "") or None
    except (OSError, ValueError, json.JSONDecodeError):
        return None, None
    if port <= 0:
        return None, None
    return port, tok


def resolve_running_daemon_port(
    root: Path, *, state_file: Path | None = None
) -> int | None:
    sf = state_file or default_state_file(root)
    port, tok = _read_state_info(root, state_file=sf)
    if port is None:
        return None
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.25)
    try:
        conn.request("GET", "/health")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        if resp.status == 200:
            try:
                hdata = json.loads(body)
            except json.JSONDecodeError:
                hdata = {}
            if hdata.get("version") == _daemon_code_version():
                return port
            if tok:
                c2 = http.client.HTTPConnection("127.0.0.1", port, timeout=0.25)
                try:
                    c2.request("POST", "/shutdown", body=b"{}", headers={"X-Dev-Skills-Token": tok})
                    c2.getresponse().read()
                except OSError:
                    pass
                finally:
                    c2.close()
            try:
                sf.unlink(missing_ok=True)
            except OSError:
                pass
            return None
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
        token: str | None = None,
    ) -> None:
        self._cache: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._index_cache: dict[str, tuple[str, Any]] = {}
        self._lock = threading.Lock()
        self._idle_timeout_sec = max(0.0, float(idle_timeout_sec))
        self._last_activity = time.monotonic()
        self._state_file = state_file or (default_state_file(root) if root is not None else None)
        self._root = root.resolve() if root is not None else None
        self._token = token or secrets.token_hex(16)
        self._version = _daemon_code_version()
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
                        {
                            "status": "ok",
                            "version": daemon_ref._version,
                            "cached_entries": cached,
                            "indexed_repos": idx_cnt,
                        },
                    )
                    return
                self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:
                daemon_ref._last_activity = time.monotonic()
                if self.path not in {"/check", "/callers", "/shutdown"}:
                    self._send_json(404, {"error": "not found"})
                    return
                req_tok = self.headers.get("X-Dev-Skills-Token") or ""
                if not secrets.compare_digest(req_tok, daemon_ref._token):
                    self._send_json(401, {"error": "unauthorized"})
                    return
                if self.path == "/shutdown":
                    self._send_json(200, {"status": "shutting_down"})
                    threading.Thread(target=daemon_ref.stop, daemon=True).start()
                    return
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    self._send_json(400, {"error": "invalid Content-Length"})
                    return
                if length < 0 or length > MAX_BODY_BYTES:
                    self._send_json(413, {"error": "payload too large"})
                    return
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    req = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    self._send_json(400, {"error": f"bad json: {exc}"})
                    return
                root = Path(str(req.get("root") or ".")).resolve()
                if daemon_ref._root is not None:
                    try:
                        if not root.is_relative_to(daemon_ref._root):
                            self._send_json(403, {"error": "root outside daemon workspace"})
                            return
                    except ValueError:
                        self._send_json(403, {"error": "root outside daemon workspace"})
                        return
                t0 = time.perf_counter()
                raw_excl = req.get("exclude") or ()
                excl_tuple = tuple(str(x) for x in raw_excl) if isinstance(raw_excl, list) else ()
                fp = _compute_tree_fingerprint(root, exclude_paths=excl_tuple)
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
                            if len(daemon_ref._index_cache) >= MAX_CACHE_ENTRIES:
                                daemon_ref._index_cache.pop(next(iter(daemon_ref._index_cache)))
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
                tier = str(req.get("tier") or "fast")
                fail_on = req.get("fail_on")
                strict_unknown = bool(req.get("strict_unknown", True))
                no_suppress = bool(req.get("no_suppress", False))
                strict_semantic = bool(req.get("strict_semantic", False))
                require_runtime = bool(req.get("require_runtime", False))
                allow_skipped = bool(req.get("allow_skipped_engines", False))
                full_repo = bool(req.get("full_repo", False))
                diff_tracked_only = bool(req.get("diff_tracked_only", False))
                baseline_raw = req.get("baseline")
                baseline_path = Path(str(baseline_raw)) if baseline_raw else None
                cache_key = (
                    str(root),
                    str(diff_base or ""),
                    lang,
                    profile,
                    tier,
                    excl_tuple,
                    no_suppress,
                    strict_semantic,
                    str(fail_on or ""),
                    str(baseline_path or ""),
                    strict_unknown,
                    require_runtime,
                    allow_skipped,
                    full_repo,
                    diff_tracked_only,
                )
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
                    diff_tracked_only=diff_tracked_only,
                    profile=profile,
                    tier=tier,
                    exclude_paths=list(excl_tuple),
                    fail_on=fail_on,
                    baseline_path=baseline_path,
                    strict_unknown=strict_unknown,
                    require_runtime=require_runtime,
                    no_suppress=no_suppress,
                    strict_semantic=strict_semantic,
                    allow_skipped_engines=allow_skipped,
                    full_repo=full_repo,
                )
                with daemon_ref._lock:
                    if len(daemon_ref._cache) >= MAX_CACHE_ENTRIES:
                        daemon_ref._cache.pop(next(iter(daemon_ref._cache)))
                    daemon_ref._cache[cache_key] = {"fingerprint": fp, "report": rep}
                out_rep = dict(rep)
                out_rep["cache_hit"] = False
                out_rep["daemon_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                self._send_json(200, out_rep)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self.port = int(self.server.server_address[1])
        _LOCAL_TOKENS[self.port] = self._token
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
            "token": self._token,
            "version": self._version,
        }
        tmp = self._state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, self._state_file)
        if os.name != "nt":
            try:
                os.chmod(self._state_file, 0o600)
            except OSError:
                pass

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
        _LOCAL_TOKENS.pop(self.port, None)
        self.server.shutdown()
        self.server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self._state_file is not None:
            try:
                self._state_file.unlink(missing_ok=True)
            except OSError:
                pass


def _resolve_token(port: int, payload: dict[str, Any], token: str | None) -> str:
    if token:
        return token
    tok = _LOCAL_TOKENS.get(int(port))
    if tok:
        return tok
    root_val = payload.get("root")
    if root_val:
        _, state_tok = _read_state_info(Path(str(root_val)))
        if state_tok:
            return state_tok
    return ""


def query_daemon(
    port: int, payload: dict[str, Any], *, timeout_sec: float = 10.0, token: str | None = None
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    tok = _resolve_token(int(port), payload, token)
    headers = {"Content-Type": "application/json", "Content-Length": str(len(data))}
    if tok:
        headers["X-Dev-Skills-Token"] = tok
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout_sec)
    try:
        conn.request("POST", "/check", body=data, headers=headers)
        resp = conn.getresponse()
        return json.loads(resp.read().decode("utf-8"))
    finally:
        conn.close()


def query_daemon_callers(
    port: int, payload: dict[str, Any], *, timeout_sec: float = 1.5, token: str | None = None
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    tok = _resolve_token(int(port), payload, token)
    headers = {"Content-Type": "application/json", "Content-Length": str(len(data))}
    if tok:
        headers["X-Dev-Skills-Token"] = tok
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout_sec)
    try:
        conn.request("POST", "/callers", body=data, headers=headers)
        resp = conn.getresponse()
        return json.loads(resp.read().decode("utf-8"))
    finally:
        conn.close()


def ensure_daemon_background(
    root: Path, *, idle_ttl: float = 1800.0, wait_sec: float = 0.0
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
