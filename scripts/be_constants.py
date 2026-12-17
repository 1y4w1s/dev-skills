from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gate_common

BE_RULE_IDS = (
    "BE_BARE_OR_SILENT_EXCEPT",
    "BE_HTTP_MISSING_TIMEOUT",
    "BE_SUBPROCESS_SHELL_TRUE",
    "BE_HARDCODED_SECRET_FALLBACK",
    "BE_MUTABLE_DEFAULT_ARG",
    "BE_PROD_TEST_MODE_BRANCH",
    "BE_N_PLUS_ONE_LOOP_IO",
    "BE_UNCLOSED_RESOURCE_OR_LEAK",
    "BE_FOREACH_ASYNC",
    "BE_GO_UNHANDLED_ERR_OR_GOROUTINE",
    "BE_RUST_UNWRAP_IN_PROD",
    "BE_HIGH_COMPLEXITY_OR_DEEP_NESTING",
    "BE_COMMENTED_DEAD_CODE",
    "BE_PROD_MOCK_OR_FIXTURE_IMPORT",
    "BE_PROD_LOCALHOST_OR_LOOPBACK",
    "BE_SILENT_EXCEPTION_FALLBACK",
    "BE_AUTH_DEV_BYPASS",
    "BE_JSONB_STRINGIFY_EQUALITY",
    "BE_BATCH_UNISOLATED_LOOP",
    "BE_RAW_ERROR_LEAK",
    "BE_QUOTA_ERROR_CONFLATION",
    "BE_SUBPROCESS_NO_TIMEOUT",
)

HTTP_VERBS = {
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
    "options",
    "request",
    "stream",
    "send",
    "urlopen",
}
HTTP_CLIENT_CTORS = {
    "requests.Session",
    "requests.sessions.Session",
    "httpx.Client",
    "httpx.AsyncClient",
    "httpx._client.Client",
    "httpx._client.AsyncClient",
}
SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output"}
SECRET_KEY_RE = re.compile(
    r"(?:^|_)(?:SECRET|TOKEN|PASSWORD|PASSWD|PASS|API_KEY|PRIVATE_KEY|CREDENTIAL)(?:$|_)",
    re.IGNORECASE,
)
TEST_ENV_RE = re.compile(
    r"^(?:TESTING|TEST_MODE|IS_TEST|PYTEST_CURRENT_TEST)$",
    re.IGNORECASE,
)
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    "dist",
    "build",
    ".mypy_cache",
    "docs_src",
    "vendor",
    "third_party",
    "manual-testing-sandbox",
}
INPROCESS_TRANSPORT_SUFFIXES = (".ASGITransport", ".WSGITransport", ".MockTransport")
UNLISTED_HTTP_CLIENT_CTORS = {
    "aiohttp.ClientSession",
    "urllib3.PoolManager",
    "urllib3.HTTPConnectionPool",
    "urllib3.HTTPSConnectionPool",
    "http.client.HTTPConnection",
    "http.client.HTTPSConnection",
}


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str


@dataclass(frozen=True)
class UnknownItem:
    code: str
    file: str
    line: int
    detail: str


@dataclass(frozen=True)
class GateReport:
    status: str
    passed: bool | None
    scanned_files: int
    findings: list[Finding]
    unknowns: list[UnknownItem]
    warnings: list[Finding] = field(default_factory=list)


def load_locale(lang: str, locales_dir: Path | None = None) -> dict[str, Any]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    return json.loads(target.read_text(encoding="utf-8"))


def _read_be_source(
    path: Path, rel_str: str, messages: dict[str, str]
) -> tuple[str | None, UnknownItem | None]:
    text, err = gate_common.read_source_safely(path)
    if text is not None:
        return text, None
    if err and err.startswith("file_too_large:"):
        return None, UnknownItem("BE_FILE_TOO_LARGE", rel_str, 1, err)
    return None, UnknownItem(
        "BE_DECODE_ERROR",
        rel_str,
        1,
        messages.get("BE_DECODE_ERROR", (err or "decode error")[:120]),
    )
