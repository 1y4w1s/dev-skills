from __future__ import annotations

import argparse
import fnmatch
import ipaddress
import json
import math
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProbeTargetResult:
    kind: str
    target: str
    status: str
    detail: str
    blocking: bool


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _positive_timeout(value: str) -> float:
    try:
        t = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid timeout: {value}") from exc
    if not math.isfinite(t) or t <= 0.0 or t > 60.0:
        raise argparse.ArgumentTypeError("Timeout must be in (0, 60] seconds")
    return t


def inspect_git_dirty(root: Path) -> tuple[bool, str | None, list[str]]:
    if not root.exists():
        return False, None, []
    try:
        top = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False, None, []
    if top.returncode != 0 or not top.stdout.strip():
        return False, None, []
    toplevel = top.stdout.strip()
    try:
        proc = subprocess.run(
            [
                "git", "-C", toplevel, "-c",
                "core.quotePath=false", "status", "--porcelain", "-uall",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return True, toplevel, []
    if proc.returncode != 0:
        return True, toplevel, []
    lines = [line.rstrip() for line in proc.stdout.splitlines() if line.strip()]
    return True, toplevel, lines


def _parse_headers(headers: Sequence[str], cookies: Sequence[str]) -> dict[str, str]:
    result: dict[str, str] = {"User-Agent": "dev-skills-preflight/1.0"}
    for item in headers:
        if ":" in item:
            k, v = item.split(":", 1)
            result[k.strip()] = v.strip()
    if cookies:
        result["Cookie"] = "; ".join(c.strip() for c in cookies if c.strip())
    return result


def _validate_probe_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError("invalid_url: Only http/https URLs with host allowed")
    target_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    infos = socket.getaddrinfo(parsed.hostname, target_port)
    for info in infos:
        addr = info[4][0].split("%", 1)[0]
        ip = ipaddress.ip_address(addr)
        if ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError(f"blocked_ip: Disallowed probe IP {ip}")
    return url


def probe_http_url(
    url: str,
    timeout: float = 3.0,
    headers: dict[str, str] | None = None,
    follow_to: Sequence[str] = (),
    expect_status: Sequence[int] = (),
) -> ProbeTargetResult:
    try:
        safe_url = _validate_probe_url(url)
    except ValueError as exc:
        msg = str(exc)
        status, _, detail = msg.partition(": ")
        return ProbeTargetResult("url", url, status, detail or msg, True)
    except OSError as exc:
        return ProbeTargetResult("url", url, "unreachable", str(exc), True)

    req_headers = headers or {"User-Agent": "dev-skills-preflight/1.0"}
    req = urllib.request.Request(safe_url, method="GET", headers=req_headers)
    opener = urllib.request.build_opener(_NoRedirectHandler)
    expected_set = set(expect_status)
    try:
        with opener.open(req, timeout=timeout) as resp:
            code = getattr(resp, "status", 200)
            return ProbeTargetResult("url", url, "ok", f"HTTP {code}", False)
    except urllib.error.HTTPError as exc:
        if exc.code in expected_set:
            return ProbeTargetResult("url", url, "ok", f"HTTP {exc.code}", False)
        if 300 <= exc.code < 400:
            loc = exc.headers.get("Location", "") if exc.headers else ""
            if any(loc.startswith(p) for p in follow_to):
                return ProbeTargetResult(
                    "url", url, "ok", f"HTTP {exc.code} -> {loc}", False
                )
            return ProbeTargetResult(
                "url",
                url,
                "redirect_blocked",
                f"HTTP {exc.code} -> {loc or 'unknown'}",
                True,
            )
        if exc.code in {401, 403}:
            return ProbeTargetResult(
                "url", url, "blocked_auth", f"HTTP {exc.code}", True
            )
        if exc.code >= 500:
            return ProbeTargetResult(
                "url", url, "server_error", f"HTTP {exc.code}", True
            )
        return ProbeTargetResult(
            "url", url, "client_error", f"HTTP {exc.code}", True
        )
    except (urllib.error.URLError, OSError) as exc:
        msg = str(getattr(exc, "reason", exc))
        return ProbeTargetResult("url", url, "unreachable", msg, True)


def _split_host_port(spec: str) -> tuple[str, str]:
    s = spec.strip()
    if s.startswith("[") and "]:" in s:
        host_part, port_str = s.rsplit("]:", 1)
        return host_part[1:], port_str
    if ":" in s and s.count(":") == 1:
        host_part, port_str = s.rsplit(":", 1)
        return (host_part or "127.0.0.1"), port_str
    return "127.0.0.1", s


def probe_tcp_port(spec: str, timeout: float = 1.0) -> ProbeTargetResult:
    host, port_str = _split_host_port(spec)
    try:
        port = int(port_str)
    except ValueError:
        return ProbeTargetResult("port", spec, "invalid_port", "Port 1-65535", True)
    if not (1 <= port <= 65535):
        return ProbeTargetResult("port", spec, "invalid_port", "Port 1-65535", True)

    formatted = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return ProbeTargetResult("port", formatted, "ok", "TCP connected", False)
    except OSError as exc:
        return ProbeTargetResult("port", formatted, "unreachable", str(exc), True)


def _filter_dirty(dirty_files: list[str], allow_dirty: Sequence[str]) -> list[str]:
    if not allow_dirty:
        return dirty_files
    kept: list[str] = []
    for entry in dirty_files:
        path_part = entry[3:].strip() if len(entry) > 3 else entry
        if any(fnmatch.fnmatch(path_part, pat) for pat in allow_dirty):
            continue
        kept.append(entry)
    return kept


def run_preflight(
    root: Path,
    urls: Sequence[str] = (),
    ports: Sequence[str] = (),
    timeout: float = 3.0,
    headers: Sequence[str] = (),
    cookies: Sequence[str] = (),
    follow_to: Sequence[str] = (),
    expect_status: Sequence[int] = (),
    allow_dirty: Sequence[str] = (),
    strict_dirty: bool = False,
) -> dict[str, object]:
    is_git, toplevel, raw_dirty = inspect_git_dirty(root)
    dirty_files = _filter_dirty(raw_dirty, allow_dirty)
    hdr = _parse_headers(headers, cookies)
    results: list[ProbeTargetResult] = []
    total = len(urls) + len(ports)
    if total:
        with ThreadPoolExecutor(max_workers=min(total, 8)) as pool:
            url_futures = [
                pool.submit(probe_http_url, u, timeout, hdr, follow_to, expect_status)
                for u in urls
            ]
            port_to = min(timeout, 2.0)
            port_futures = [pool.submit(probe_tcp_port, p, port_to) for p in ports]
            results.extend(f.result() for f in url_futures)
            results.extend(f.result() for f in port_futures)
    blocked = any(item.blocking for item in results)
    dirty_blocked = strict_dirty and len(dirty_files) > 0
    status = "BLOCKED" if blocked else ("DIRTY_BLOCKED" if dirty_blocked else "READY")
    return {
        "status": status,
        "root": toplevel or str(root),
        "git_repo": is_git,
        "dirty_count": len(dirty_files),
        "dirty_files": dirty_files[:50],
        "checks": [asdict(item) for item in results],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pre-edit reachability and dirty-worktree preflight probe."
    )
    parser.add_argument("--root", default=".", help="Repository or subdirectory path")
    parser.add_argument("--url", action="append", default=[], help="HTTP/HTTPS URL (2xx only)")
    parser.add_argument("--port", action="append", default=[], help="TCP host:port or [::1]:port")
    parser.add_argument("-H", "--header", action="append", default=[], help="HTTP header")
    parser.add_argument("--cookie", action="append", default=[], help="Cookie 'k=v'")
    parser.add_argument("--follow-to", action="append", default=[], help="Allowed Location prefix")
    parser.add_argument(
        "--expect-status", action="append", type=int, default=[], help="Allowed HTTP status"
    )
    parser.add_argument(
        "--allow-dirty", action="append", default=[], help="Glob pattern exempted from dirty check"
    )
    parser.add_argument(
        "--strict-dirty", action="store_true", help="Exit 3 when dirty files exist"
    )
    parser.add_argument(
        "--timeout", type=_positive_timeout, default=3.0, help="Probe timeout (0, 60]s"
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    report = run_preflight(
        Path(args.root).resolve(),
        urls=args.url,
        ports=args.port,
        timeout=args.timeout,
        headers=args.header,
        cookies=args.cookie,
        follow_to=args.follow_to,
        expect_status=args.expect_status,
        allow_dirty=args.allow_dirty,
        strict_dirty=args.strict_dirty,
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"[{report['status']}] root={report['root']} dirty_files={report['dirty_count']}")
        for item in report["checks"]:
            print(f"  - {item['kind']}:{item['target']} -> {item['status']} ({item['detail']})")
    if report["status"] == "BLOCKED":
        return 2
    if report["status"] == "DIRTY_BLOCKED":
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
