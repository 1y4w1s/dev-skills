from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gate_common

SEC_RULE_IDS = (
    "SEC_GHA_UNPINNED_ACTION",
    "SEC_GHA_PR_TARGET_CHECKOUT",
    "SEC_GHA_SCRIPT_INJECTION",
    "SEC_GHA_UNSAFE_ENV_WRITE",
    "SEC_GHA_BROAD_PERMISSIONS",
    "SEC_GHA_EXFIL_OR_PIPE_SH",
    "SEC_SUP_NPM_UNSAFE_INSTALL",
    "SEC_SUP_PY_INDEX_OR_PTH",
    "SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET",
    "SEC_MCP_UNSAFE_BIND_OR_OPEN",
    "SEC_AI_AUTONOMOUS_CONFIG_WRITE",
    "SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED",
    "SEC_APP_PATH_TRAVERSAL_OR_EXTRACT",
    "SEC_APP_UNSAFE_DESER_OR_EVAL",
    "SEC_APP_INJECTION_SQL_OR_CMD",
    "SEC_APP_CRYPTO_JWT_CORS",
    "SEC_APP_BOLA_MISSING_AUTHZ",
    "SEC_SKILL_INJECTION_OR_EXFIL",
    "SEC_AGENT_CONFIG_LEAK",
    "SEC_AGENT_WEAK_ALLOWLIST",
    "SEC_CLIENT_BUNDLE_SECRET",
    "SEC_DOCKER_COPY_NO_IGNORE",
    "SEC_SECRET_LITERAL",
    "SEC_DECODE_ERROR",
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
    ".ruff_cache",
}

PY_EXTS = {".py"}
JS_TS_EXTS = {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
GO_RS_EXTS = {".go", ".rs"}
JAVA_EXTS = {".java"}
YAML_EXTS = {".yml", ".yaml"}
SH_EXTS = {".sh", ".bash"}
MCP_FILENAMES = {"mcp.json", ".mcp.json", "claude_desktop_config.json"}
SUPPORTED_EXTS = (
    PY_EXTS
    | JS_TS_EXTS
    | GO_RS_EXTS
    | JAVA_EXTS
    | YAML_EXTS
    | SH_EXTS
    | {".vue", ".json", ".pth", ".txt", ".toml", ".lock"}
)

SECRET_NAME_RE = re.compile(
    r"(?:^|_)(?:SECRET|TOKEN|PASSWORD|PASSWD|PASS|API_KEY|PRIVATE_KEY|CREDENTIAL|NONCE|OTP|SALT)(?:$|_)",
    re.IGNORECASE,
)
SIG_NAME_RE = re.compile(
    r"(?:^|_)(?:SIG|SIGNATURE|HMAC|MAC|WEBHOOK_SIG)(?:$|_)",
    re.IGNORECASE,
)
_NON_CRYPTO_SIG_RE = re.compile(
    r"(?:^|_)(?:last|prev|previous|old|prior|seen|cached|action|type|func|fn|method|call|tool|event|error|state|step)_(?:[a-z0-9_]+_)?sig$",
    re.IGNORECASE,
)
_CRYPTO_SIG_RE = re.compile(
    r"(?:hmac|webhook|digest|secret|token|signature)",
    re.IGNORECASE,
)
PATH_NAME_RE = re.compile(
    r"(?:path|dir|root|(?<![a-z])base(?!line|_?line)|target|dest|file|member)", re.IGNORECASE
)
GHA_SHA_RE = re.compile(r"@[0-9a-f]{40}(?:\s|$|#)")
DOCKER_DIGEST_RE = re.compile(r"^docker://.+@sha256:[0-9a-f]{64}$")
GHA_UNTRUSTED_EXPR_RE = re.compile(
    r"\$\{\{\s*(?:github\.event\.|github\.head_ref\b|inputs\.)",
    re.IGNORECASE,
)
PIPE_SH_RE = re.compile(
    r"(?:curl|wget)\b[^|\n]*\|\s*(?:(?:sudo|env)\s+)?(?:sh|bash|zsh|python3?)\b",
    re.IGNORECASE,
)
BARE_IP_EXFIL_RE = re.compile(
    r"(?:curl|wget|fetch|post)\b[^\n]*https?://\d{1,3}(?:\.\d{1,3}){3}\b",
    re.IGNORECASE,
)
NPM_INSTALL_RE = re.compile(r"\bnpm\s+(?:ci|install)\b([^\n]*)", re.IGNORECASE)
EXTRA_INDEX_RE = re.compile(r"(?:--extra-index-url|extra-index-url\s*=)\b", re.IGNORECASE)
SUSPICIOUS_PKG_HOOK_RE = re.compile(
    r"(?:curl|wget|sh\s+-c|bash\s+-c|node\s+-e|node\s+\S+\.(?:js|mjs|cjs)|powershell)",
    re.IGNORECASE,
)
AGENT_CONFIG_WRITE_RE = re.compile(
    r"(?:\.vscode|\.cursor|\.claude|\.github/workflows)(?:/|\\|$)",
    re.IGNORECASE,
)
PKG_VER_PIN_RE = re.compile(r"(?:@\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?|==\d+(?:\.\d+)*\S*)$")


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str
    trace: tuple[gate_common.TraceStep, ...] = ()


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
    engine: str = "ast_only"
    blind_spots: list[str] = field(
        default_factory=lambda: [
            "Cross-layer business logic and multi-step session state are outside "
            "static AST scope; review manually."
        ]
    )


def load_locale(lang: str, locales_dir: Path | None = None) -> dict[str, Any]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    return json.loads(target.read_text(encoding="utf-8"))


def _normalize_excludes(exclude_paths: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    out: list[str] = []
    for raw in exclude_paths:
        norm = raw.strip().replace("\\", "/").strip("/")
        while norm.startswith("./"):
            norm = norm[2:]
        if norm:
            out.append(norm)
    return tuple(out)


def _is_excluded(rel_path: Path, excludes: tuple[str, ...]) -> bool:
    if not excludes:
        return False
    rel_posix = rel_path.as_posix().strip("/")
    return any(rel_posix == ex or rel_posix.startswith(ex + "/") for ex in excludes)




def _is_test_rel(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    base = Path(low).name
    parts = Path(low).parts
    if any(
        p in {"tests", "test", "__tests__", "spec", "specs", "fixtures", "evals"}
        for p in parts[:-1]
    ):
        return True
    return (
        base.startswith("test_")
        or base.endswith(("_test.py", "_test.go", "_test.rs", "test.java", "tests.java"))
        or ".test." in base
        or ".spec." in base
    )


def _extract_balanced_call(text: str, open_idx: int) -> int:
    """Return index right after matching ')' for text[open_idx] == '(', or -1."""
    if open_idx >= len(text) or text[open_idx] != "(":
        return -1
    depth = 0
    for idx in range(open_idx, len(text)):
        ch = text[idx]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return idx + 1
    return -1


BOLA_AUTHZ_RE = re.compile(
    r"(?:current_user|tenant(?:_id)?|org_id|org_role|owner(?:_id)?|user_id|"
    r"auth(?:z|enticat|oriz)?|principal|actor|login_required|permission|authorize|403|forbidden)",
    re.IGNORECASE,
)

_ALLOWLIST_NAME_RE = re.compile(
    r"(allow(?:ed)?|white|permit(?:ted)?|safe|trusted|approved)"
    r"(?:_?list|_?set|_?tools|_?cmds|_?commands|_?paths|_?dirs|_?roots"
    r"|_?domains|_?hosts|_?origins|_?urls|_?actions)?$",
    re.I,
)
_BLOCKLIST_NAME_RE = re.compile(
    r"(deny|block(?:ed)?|black|forbid|banned|disallowed|excluded)"
    r"(?:_?list|_?set|_?tools|_?cmds|_?commands|_?paths|_?dirs|_?roots"
    r"|_?domains|_?hosts|_?origins|_?urls|_?actions)?$",
    re.I,
)
_HOST_BOUNDARY_RE = re.compile(r"(host|domain|origin|hostname|netloc|endpoint|url)", re.I)
_PATH_BOUNDARY_RE = re.compile(r"(path|dir|root|file|cwd|workspace)", re.I)
