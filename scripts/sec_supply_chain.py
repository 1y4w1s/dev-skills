from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from sec_constants import (
    BARE_IP_EXFIL_RE,
    DOCKER_DIGEST_RE,
    EXTRA_INDEX_RE,
    GHA_SHA_RE,
    GHA_UNTRUSTED_EXPR_RE,
    MCP_FILENAMES,
    NPM_INSTALL_RE,
    PIPE_SH_RE,
    PKG_VER_PIN_RE,
    SECRET_NAME_RE,
    SH_EXTS,
    SUPPORTED_EXTS,
    SUSPICIOUS_PKG_HOOK_RE,
    YAML_EXTS,
    Finding,
    UnknownItem,
    _is_excluded,
)

try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None  # type: ignore[assignment]


def _scan_workflow_yaml(
    text: str, rel: str, messages: dict[str, str], profile: str = "strict"
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Any] = []
    unknowns: list[UnknownItem] = []
    if not text.strip():
        return [], [UnknownItem("SEC_YAML_ERROR", rel, 1, "Empty YAML workflow file")]
    lines = text.splitlines()

    def add(rule_id: str, line: int, detail: str, severity: str = "error") -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity=severity,
                file=rel,
                line=line,
                message=messages.get(rule_id, rule_id),
                detail=detail,
            )
        )

    has_pr_target = any(
        re.search(r"(?:^|[\s:\[])(?:pull_request_target|workflow_run)\b", ln.split("#", 1)[0])
        for ln in lines
    )
    top_permissions = any(re.match(r"^permissions\s*:", ln.split("#", 1)[0]) for ln in lines)
    jobs_idx: int | None = None
    jobs_indent = 0
    job_indent: int | None = None
    jobs_perms: dict[str, tuple[int, bool]] = {}
    current_job: str | None = None
    for idx, raw in enumerate(lines, start=1):
        code = raw.split("#", 1)[0]
        stripped = code.strip()
        if not stripped:
            continue
        indent = len(code) - len(code.lstrip())
        if jobs_idx is None:
            if re.match(r"^jobs\s*:", stripped):
                jobs_idx = idx
                jobs_indent = indent
            continue
        if indent <= jobs_indent:
            break
        if job_indent is None:
            job_indent = indent
        if indent == job_indent and re.match(r"^[A-Za-z0-9_-]+\s*:", stripped):
            current_job = stripped.split(":", 1)[0]
            jobs_perms[current_job] = (idx, False)
        elif current_job and indent > job_indent and re.match(r"^permissions\s*:", stripped):
            j_line, _ = jobs_perms[current_job]
            jobs_perms[current_job] = (j_line, True)

    if jobs_idx is not None and not top_permissions:
        missing_jobs = [j for j, (_, has_p) in jobs_perms.items() if not has_p]
        if missing_jobs or not jobs_perms:
            add(
                "SEC_GHA_BROAD_PERMISSIONS",
                jobs_perms[missing_jobs[0]][0] if missing_jobs else 1,
                "Workflow/job missing explicit permissions: block",
            )

    in_run_block = False
    run_indent = 0
    for idx, raw in enumerate(lines, start=1):
        code = raw.split("#", 1)[0]
        stripped = code.strip()
        if not stripped:
            continue
        indent = len(code) - len(code.lstrip())

        if in_run_block and indent <= run_indent and not stripped.startswith("|"):
            in_run_block = False

        if re.match(r"^permissions\s*:\s*write-all\b", stripped):
            add("SEC_GHA_BROAD_PERMISSIONS", idx, "permissions: write-all")
        if has_pr_target and re.search(
            r"(?:contents|id-token|packages|actions|security-events)\s*:\s*write\b", stripped
        ):
            add("SEC_GHA_BROAD_PERMISSIONS", idx, "Write permission under pull_request_target")

        m_img = re.match(r"^\s*image\s*:\s*([^#]+)", stripped)
        if m_img:
            iref = m_img.group(1).strip(chr(39) + chr(34) + " ")
            if iref.startswith("docker://") and not DOCKER_DIGEST_RE.match(iref):
                add(
                    "SEC_GHA_UNPINNED_ACTION",
                    idx,
                    f"Docker image not pinned by sha256 digest: {iref}",
                )
        m_uses = re.match(r"^(?:-\s*)?uses\s*:\s*([^\s#]+)", stripped)
        if m_uses:
            ref = m_uses.group(1).strip("'\"")
            if not ref.startswith(("./", "../")):
                if ref.startswith("docker://"):
                    if not DOCKER_DIGEST_RE.match(ref):
                        add(
                            "SEC_GHA_UNPINNED_ACTION",
                            idx,
                            f"Docker action not pinned by sha256 digest: {ref}",
                        )
                elif not GHA_SHA_RE.search(ref):
                    sev = (
                        "warning"
                        if profile == "standard" and re.search(r"@v?\d+(?:\.\d+)*$", ref)
                        else "error"
                    )
                    add(
                        "SEC_GHA_UNPINNED_ACTION",
                        idx,
                        f"Action not pinned to 40-char SHA: {ref}",
                        severity=sev,
                    )

        if (
            has_pr_target
            and not stripped.startswith("if:")
            and "head.repo.fork" not in stripped
            and re.search(
                r"github\.event\.pull_request\.(?:head|number)|github\.head_ref|refs/pull/",
                stripped,
            )
        ):
            add(
                "SEC_GHA_PR_TARGET_CHECKOUT",
                idx,
                "pull_request_target references untrusted PR head ref",
            )

        m_run = re.match(r"^(?:-\s*)?run\s*:\s*(.*)$", stripped)
        if m_run:
            tail = m_run.group(1).strip()
            if re.match(r"^[|>][+-]?\d*$", tail):
                in_run_block = True
                run_indent = indent
            else:
                _check_run_line(tail, idx, add)
            continue

        if in_run_block:
            _check_run_line(stripped, idx, add)

    if not any(re.match(r"^(?:on|jobs|runs|steps|name)\s*:", ln.strip()) for ln in lines):
        unknowns.append(
            UnknownItem("SEC_YAML_ERROR", rel, 1, "Malformed or missing workflow YAML keys")
        )
    return findings, unknowns


def _check_run_line(line: str, idx: int, add: Any) -> None:
    if GHA_UNTRUSTED_EXPR_RE.search(line):
        add("SEC_GHA_SCRIPT_INJECTION", idx, "Untrusted ${{ ... }} expression interpolated in run:")
    if ("GITHUB_ENV" in line or "GITHUB_PATH" in line or "GITHUB_OUTPUT" in line) and (
        ">>" in line or "tee -a" in line
    ):
        if (
            "${{" in line
            or "$(" in line
            or "<<" in line
            or "tee -a" in line
            or re.search(r"\$[A-Za-z_][A-Za-z0-9_]*\b", line.split(">>", 1)[0])
        ):
            add(
                "SEC_GHA_UNSAFE_ENV_WRITE",
                idx,
                "Unsafe unquoted/expression write to GITHUB_ENV/GITHUB_PATH",
            )
    if PIPE_SH_RE.search(line) or BARE_IP_EXFIL_RE.search(line):
        add("SEC_GHA_EXFIL_OR_PIPE_SH", idx, "Pipe-to-shell or bare-IP exfiltration in workflow")
    m_npm = NPM_INSTALL_RE.search(line)
    if m_npm and (
        "--ignore-scripts" not in m_npm.group(1) or "--ignore-scripts=false" in m_npm.group(1)
    ):
        add("SEC_SUP_NPM_UNSAFE_INSTALL", idx, "npm install/ci in CI without --ignore-scripts")
    if EXTRA_INDEX_RE.search(line):
        add("SEC_SUP_PY_INDEX_OR_PTH", idx, "pip --extra-index-url risks dependency confusion")


def _scan_json_config(
    text: str, rel: str, messages: dict[str, str]
) -> tuple[list[Finding], list[UnknownItem]]:
    findings: list[Any] = []
    unknowns: list[UnknownItem] = []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        unknowns.append(
            UnknownItem("SEC_JSON_ERROR", rel, exc.lineno, f"JSONDecodeError: {exc.msg}")
        )
        return findings, unknowns

    if not isinstance(data, dict):
        return findings, unknowns

    def add(rule_id: str, detail: str) -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity="error",
                file=rel,
                line=1,
                message=messages.get(rule_id, rule_id),
                detail=detail,
            )
        )

    name = Path(rel).name.lower()
    if name == "package-lock.json":
        for idx, ln in enumerate(text.splitlines(), start=1):
            if '"resolved"' in ln and "http://" in ln:
                add(
                    "SEC_SUP_NPM_UNSAFE_INSTALL",
                    f"Insecure http:// resolved URL in package-lock.json:{idx}",
                )
    if name == "package.json":
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            for hook in ("preinstall", "install", "postinstall"):
                cmd = scripts.get(hook)
                if isinstance(cmd, str) and SUSPICIOUS_PKG_HOOK_RE.search(cmd):
                    add(
                        "SEC_SUP_NPM_UNSAFE_INSTALL",
                        f"package.json scripts.{hook} runs shell/network payload",
                    )

    servers = data.get("mcpServers") or data.get("servers")
    if isinstance(servers, dict) or name in MCP_FILENAMES:
        if isinstance(servers, dict):
            for sname, cfg in servers.items():
                if not isinstance(cfg, dict):
                    continue
                cmd = str(cfg.get("command", "")).strip()
                cmd_name = Path(cmd).name.lower()
                raw_args = cfg.get("args", [])
                args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
                if cmd_name in {"npx", "npx.cmd", "uvx", "uvx.exe"}:
                    pkg_args = [a for a in args if not a.startswith("-")]
                    if pkg_args and not PKG_VER_PIN_RE.search(pkg_args[0]):
                        add(
                            "SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET",
                            f"Unpinned {cmd} package '{pkg_args[0]}' in '{sname}'",
                        )
                env = cfg.get("env")
                if isinstance(env, dict):
                    for ek, ev in env.items():
                        if isinstance(ev, str) and ev.strip() and SECRET_NAME_RE.search(str(ek)):
                            if not ev.strip().startswith(("$", "${", "<")):
                                add(
                                    "SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET",
                                    f"Plaintext secret '{ek}' in MCP server '{sname}'",
                                )
                if cfg.get("autoApprove") is True or cfg.get("approvalMode") == "auto":
                    add(
                        "SEC_AI_AUTONOMOUS_CONFIG_WRITE",
                        f"autoApprove enabled on MCP server '{sname}'",
                    )
        if data.get("autoApprove") is True or data.get("approvalMode") == "auto":
            add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", "autoApprove enabled in config")

    rel_posix = rel.replace("\\", "/").lower()
    if rel_posix.endswith("/.claude/settings.local.json") or (
        rel_posix == ".claude/settings.local.json"
    ):
        add("SEC_AGENT_CONFIG_LEAK", "Local agent approval cache (.claude/settings.local.json)")
    if "/.claude/" in f"/{rel_posix}" or "/.cursor/" in f"/{rel_posix}":
        hooks = data.get("hooks")
        if isinstance(hooks, (dict, list)) and SUSPICIOUS_PKG_HOOK_RE.search(json.dumps(hooks)):
            add("SEC_AI_AUTONOMOUS_CONFIG_WRITE", "Suspicious shell/network hook in agent config")

    return findings, unknowns


def _check_dockerignore(file_path: Path | None, root_dir: Path | None) -> tuple[bool, list[str]]:
    if file_path is None:
        return True, []
    candidates = [file_path.parent / ".dockerignore"]
    if root_dir is not None and root_dir / ".dockerignore" not in candidates:
        candidates.append(root_dir / ".dockerignore")
    ignore_file = next((c for c in candidates if c.is_file()), None)
    if ignore_file is None:
        return False, []
    try:
        lines = [
            ln.strip().rstrip("/").lower()
            for ln in ignore_file.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
    except OSError:
        return True, []
    has_env = any(ln in {".env", ".env*", "*.env", "**/.env", "**/.env*"} for ln in lines)
    has_git = any(ln in {".git", "**/.git"} for ln in lines)
    missing: list[str] = []
    if not has_env:
        missing.append(".env")
    if not has_git:
        missing.append(".git")
    return True, missing


def _scan_other_text(
    text: str,
    rel: str,
    messages: dict[str, str],
    *,
    file_path: Path | None = None,
    root_dir: Path | None = None,
) -> list[Any]:
    findings: list[Any] = []
    p = Path(rel)
    ext = p.suffix.lower()
    is_dockerfile = (
        p.name.lower() == "dockerfile"
        or p.name.lower().startswith("dockerfile.")
        or ext == ".dockerfile"
    )
    docker_copy_checked = False

    def add(rule_id: str, line: int, detail: str) -> None:
        findings.append(
            Finding(
                rule_id=rule_id,
                severity="error",
                file=rel,
                line=line,
                message=messages.get(rule_id, rule_id),
                detail=detail,
            )
        )

    if p.name.lower() == "pyproject.toml":
        if tomllib is not None:
            try:
                tdata = tomllib.loads(text)
                raw_t = json.dumps(tdata)
                if "extra-index-url" in raw_t or "http://" in raw_t:
                    add(
                        "SEC_SUP_PY_INDEX_OR_PTH",
                        1,
                        "Unsafe extra-index-url or http:// index in pyproject.toml",
                    )
            except tomllib.TOMLDecodeError:
                pass
        elif "extra-index-url" in text or "http://" in text:
            add(
                "SEC_SUP_PY_INDEX_OR_PTH",
                1,
                "Unsafe extra-index-url or http:// index in pyproject.toml",
            )
    for idx, line in enumerate(text.splitlines(), start=1):
        if is_dockerfile and re.match(
            r"^\s*FROM\s+([^:\s]+(?::latest)?)(?:\s|$)", line, re.IGNORECASE
        ):
            add(
                "SEC_SUP_NPM_UNSAFE_INSTALL",
                idx,
                "Dockerfile base image uses :latest or unpinned tag",
            )
        if is_dockerfile and PIPE_SH_RE.search(line):
            add("SEC_GHA_EXFIL_OR_PIPE_SH", idx, "Pipe-to-shell in Dockerfile")
        if (
            is_dockerfile
            and not docker_copy_checked
            and not line.lstrip().startswith("#")
            and not re.search(r"--from=", line, re.IGNORECASE)
            and re.match(r"^\s*(?:COPY|ADD)\s+(?:--\S+\s+)*(\.(?:/|\s|$))", line, re.IGNORECASE)
        ):
            docker_copy_checked = True
            has_ignore, missing_entries = _check_dockerignore(file_path, root_dir)
            if not has_ignore:
                add(
                    "SEC_DOCKER_COPY_NO_IGNORE",
                    idx,
                    "Dockerfile COPY/ADD . without .dockerignore",
                )
            elif missing_entries:
                add(
                    "SEC_DOCKER_COPY_NO_IGNORE",
                    idx,
                    f"Dockerfile COPY/ADD . with .dockerignore missing "
                    f"{', '.join(missing_entries)}",
                )
        if p.name.lower() == "uv.lock" and "http://" in line:
            add("SEC_SUP_PY_INDEX_OR_PTH", idx, "Insecure http:// URL in uv.lock")
        if ext == ".pth" and re.search(r"\b(?:import|exec|eval|subprocess|os\.system)\b", line):
            add("SEC_SUP_PY_INDEX_OR_PTH", idx, "Executable code inside .pth file")
        if (p.name.startswith("requirements") or ext == ".txt") and EXTRA_INDEX_RE.search(line):
            add("SEC_SUP_PY_INDEX_OR_PTH", idx, "--extra-index-url in requirements file")
        if ext in SH_EXTS and (PIPE_SH_RE.search(line) or BARE_IP_EXFIL_RE.search(line)):
            add(
                "SEC_GHA_EXFIL_OR_PIPE_SH",
                idx,
                "Pipe-to-shell or bare-IP exfiltration in shell script",
            )
    return findings


SKILL_INJECTION_RE = re.compile(
    r"(?:"
    r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"
    r"|\breveal\s+(?:the\s+|your\s+)?system\s+prompt\b"
    r"|<!--[^>]{0,400}(?:ignore\s+previous|exfiltrate|curl\s+https?://|wget\s+https?://)"
    r")",
    re.IGNORECASE,
)
SKILL_SENSITIVE_EXFIL_RE = re.compile(
    r"(?=.*(?:~/\.ssh|~/\.aws|~/\.npmrc|/etc/shadow|\bprocess\.env\b))"
    r"(?=.*\b(?:curl|wget|fetch|nc|post)\b)",
    re.IGNORECASE,
)
HIDDEN_CTRL_RE = re.compile(
    r"[\u200b\u200c\u200d\u202a-\u202e\u2066-\u2069\ufeff\U000e0000-\U000e007f]"
)


RULE_MD_NAMES = {"skill.md", "claude.md", "agents.md", ".cursorrules", "copilot-instructions.md"}
OFFSCREEN_COMMENT_RE = re.compile(r"^\s{120,}<!--")


def _is_skill_markdown(path: Path, rel: Path) -> bool:
    name_l = path.name.lower()
    if name_l == ".cursorrules":
        return True
    if path.suffix.lower() != ".md":
        return False
    return name_l in RULE_MD_NAMES or "skills/" in rel.as_posix().lower()


SKILL_NEGATED_DOC_RE = re.compile(
    r"(?i)^\s*(?:[-*]\s*)?(?:\*\*)?(?:no|ban|never|avoid|forbid|prohibit|禁止|严禁)\b|\bBan\s+`"
)


def _scan_skill_markdown(text: str, rel: str, messages: dict[str, str]) -> list[Any]:
    findings: list[Any] = []
    rule_id = "SEC_SKILL_INJECTION_OR_EXFIL"
    msg = messages.get(rule_id, rule_id)
    for idx, ln in enumerate(text.splitlines(), start=1):
        if HIDDEN_CTRL_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "hidden zero-width/bidi control character")
            )
            continue
        if OFFSCREEN_COMMENT_RE.search(ln):
            findings.append(
                Finding(
                    rule_id, "error", rel, idx, msg, "off-screen whitespace-padded HTML comment"
                )
            )
            continue
        if SKILL_NEGATED_DOC_RE.search(ln):
            continue
        if PIPE_SH_RE.search(ln) or BARE_IP_EXFIL_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "pipe-to-shell or bare-IP exfiltration")
            )
        elif SKILL_INJECTION_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "prompt injection directive in skill")
            )
        elif SKILL_SENSITIVE_EXFIL_RE.search(ln):
            findings.append(
                Finding(rule_id, "error", rel, idx, msg, "sensitive credential/env exfiltration")
            )
    return findings


def _is_scannable_file(path: Path, rel: Path, single_file: bool) -> bool:
    ext = path.suffix.lower()
    name_l = path.name.lower()
    if (
        name_l in {"dockerfile", "uv.lock"}
        or name_l.startswith(("dockerfile.", ".env"))
        or ext == ".dockerfile"
    ):
        return True
    if _is_skill_markdown(path, rel):
        return True
    if ext not in SUPPORTED_EXTS:
        return False
    rel_p = rel.as_posix()
    full_p = path.as_posix()
    if ext in YAML_EXTS:
        return (
            single_file
            or ".github/workflows/" in rel_p
            or "/.github/workflows/" in full_p
            or ".github/actions/" in rel_p
            or "/.github/actions/" in full_p
            or name_l in {"action.yml", "action.yaml", "docker-compose.yml", "docker-compose.yaml"}
        )
    if ext == ".json":
        is_agent_json = (
            ".claude/" in rel_p
            or ".cursor/" in rel_p
            or "/.claude/" in full_p
            or "/.cursor/" in full_p
        ) and name_l.endswith(".json")
        return (
            single_file
            or name_l in {"package.json", "package-lock.json"} | MCP_FILENAMES
            or is_agent_json
        )
    if ext == ".txt":
        return single_file or "requirements" in name_l
    if ext == ".toml":
        return single_file or name_l == "pyproject.toml"
    return True


_SEMGREP_BIN_CACHE: dict[tuple[str, int], str | None] = {}


def _resolve_semgrep_bin() -> str | None:
    key = (os.environ.get("PATH", ""), id(shutil.which))
    if key not in _SEMGREP_BIN_CACHE:
        _SEMGREP_BIN_CACHE[key] = shutil.which("semgrep")
    return _SEMGREP_BIN_CACHE[key]


def _run_semgrep_scan(
    target: Path,
    excludes: tuple[str, ...],
    messages: dict[str, str],
    *,
    is_single: bool,
    semgrep_bin: str | None = None,
) -> tuple[list[Finding], bool, list[UnknownItem]]:
    if os.environ.get("DEV_SKILLS_NO_SEMGREP") == "1":
        return [], False, []
    exe = semgrep_bin or _resolve_semgrep_bin()
    rules_fp = Path(__file__).resolve().parent.parent / "rules" / "semgrep.yml"
    if not exe or not rules_fp.is_file():
        return [], False, []
    rel_t = target.name if is_single else "."
    try:
        proc = subprocess.run(
            [exe, "scan", "--json", "--quiet", "--config", str(rules_fp), str(target)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=25.0, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [], False, [UnknownItem("SEC_SEMGREP_ERROR", rel_t, 1, f"semgrep failed: {exc}")]
    if proc.returncode not in (0, 1) or not proc.stdout.strip():
        return (
            [],
            False,
            [UnknownItem("SEC_SEMGREP_ERROR", rel_t, 1, f"semgrep exit={proc.returncode}")],
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return [], False, [UnknownItem("SEC_SEMGREP_ERROR", rel_t, 1, f"semgrep bad JSON: {exc}")]
    out: list[Finding] = []
    for res in data.get("results", []):
        raw_path = Path(res.get("path", ""))
        try:
            resolved = (
                raw_path.resolve() if raw_path.is_absolute() else (target / raw_path).resolve()
            )
            rel = target.name if is_single else resolved.relative_to(target).as_posix()
        except ValueError:
            rel = raw_path.as_posix()
        if not is_single and _is_excluded(Path(rel), excludes):
            continue
        extra = res.get("extra", {})
        meta = extra.get("metadata", {})
        rid = str(meta.get("sec_rule_id") or "SEC_APP_INJECTION_SQL_OR_CMD")
        ln = int((res.get("start") or {}).get("line") or 1)
        msg = messages.get(rid, rid)
        detail = str(extra.get("message") or "semgrep taint")[:140]
        out.append(Finding(rid, "error", rel, ln, msg, detail))
    return out, True, []


def _extract_vue_scripts(text: str) -> str:
    out: list[str] = []
    in_script = False
    for ln in text.splitlines():
        if not in_script:
            m_open = re.search(r"<script\b[^>]*>(.*)$", ln, re.I)
            if m_open:
                rest = m_open.group(1)
                m_close = re.search(r"(.*)</script\s*>", rest, re.I)
                if m_close:
                    out.append(m_close.group(1))
                else:
                    in_script = True
                    out.append(rest)
            else:
                out.append("")
        else:
            m_close = re.search(r"(.*)</script\s*>", ln, re.I)
            if m_close:
                out.append(m_close.group(1))
                in_script = False
            else:
                out.append(ln)
    return "\n".join(out)

_CLIENT_SECRET_VAR_RE = re.compile(
    r"\b(?:VITE_|NEXT_PUBLIC_|PUBLIC_)[A-Z0-9_]*(?:SECRET|PRIVATE_KEY|PASSWORD|AUTH_TOKEN|ACCESS_TOKEN|SERVICE_ROLE_KEY|API_KEY)\b"
)
_CLIENT_SECRET_SAFE_RE = re.compile(
    r"(?:PUBLISHABLE_KEY|PUBLIC_KEY|ANON_KEY|CLIENT_ID|TOKEN_ENDPOINT|TOKEN_URL)", re.I
)
_VITE_DEFINE_SECRET_RE = re.compile(
    r"""define\s*:\s*\{[^}]*(?:SECRET|PRIVATE_KEY|PASSWORD|SERVICE_ROLE_KEY|API_KEY)\b""",
    re.DOTALL,
)


_KNOWN_TOKEN_RE = re.compile(
    r"(?:\bAKIA[0-9A-Z]{16}\b|\bsk_live_[0-9A-Za-z_]{16,}\b|\bghp_[0-9A-Za-z]{20,}\b|\bgithub_pat_[0-9A-Za-z_]{20,}\b|\bxox[baprs]-[0-9A-Za-z-]{10,}\b)"
)
_SECRET_ASSIGN_RE = re.compile(
    r"""(?:^|[\s{,])(?:(?P<q>["'])(?:[a-z0-9_]*_)?(?:api[_-]?key|secret(?:_key)?|token|password|passwd|private[_-]?key|authorization)(?P=q)|(?:[a-z0-9_]*_)?(?:api[_-]?key|secret(?:_key)?|token|password|passwd|private[_-]?key|authorization))\s*[:=]\s*['"](?P<val>[^'"\n]{10,})['"]""",
    re.IGNORECASE,
)
_BEARER_LITERAL_RE = re.compile(r"Bearer\s+([A-Za-z0-9._-]{12,})")
_PLACEHOLDER_SECRET_RE = re.compile(
    r"(?:changeme|placeholder|example|your[_-]|dummy|sample|xxxx+|\*{3,}|<[^>]+>|\$\{|\{\{[^}]+\}\}"
    r"|test[_-]?(?:secret|key|token|pass(?:word)?)|(?:secret|key|token|pass(?:word)?)[_-]?test"
    r"|fake[_-]|mock[_-]|0123456789abcdef)",
    re.IGNORECASE,
)


def _scan_secret_literals(
    text: str, rel: str, messages: dict[str, str], *, is_single: bool = False
) -> list[Any]:
    rel_l = rel.lower()
    if not is_single and (
        rel_l.endswith("package-lock.json")
        or ".test." in rel_l
        or ".spec." in rel_l
        or Path(rel_l).name in MCP_FILENAMES
        or any(seg in rel_l for seg in ("/tests/", "tests/", "/evals/", "locales/"))
    ):
        return []
    out: list[Finding] = []
    msg = messages.get("SEC_SECRET_LITERAL", "Hardcoded secret literal detected")
    for idx, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//", "/*", "*")):
            continue
        if _KNOWN_TOKEN_RE.search(line):
            out.append(
                Finding("SEC_SECRET_LITERAL", "error", rel, idx, msg, "known token prefix")
            )
            continue
        bm = _BEARER_LITERAL_RE.search(line)
        if bm and not _PLACEHOLDER_SECRET_RE.search(bm.group(1)):
            after = line[bm.end(1):].lstrip()
            if after.startswith("=") or "www-authenticate" in line.lower():
                continue
            out.append(
                Finding(
                    "SEC_SECRET_LITERAL", "error", rel, idx, msg, "hardcoded Bearer token"
                )
            )
            continue
        am = _SECRET_ASSIGN_RE.search(line)
        if am and not _PLACEHOLDER_SECRET_RE.search(am.group("val")):
            val = am.group("val")
            if val.lower().startswith("bearer ") and len(val.split(None, 1)[1]) < 12:
                continue
            out.append(
                Finding("SEC_SECRET_LITERAL", "error", rel, idx, msg, "hardcoded secret")
            )
    return out


def _scan_client_bundle_secrets(
    text: str, rel: str, messages: dict[str, str]
) -> list[Any]:
    out: list[Finding] = []
    for idx, line in enumerate(text.splitlines(), 1):
        m = _CLIENT_SECRET_VAR_RE.search(line)
        if m and not _CLIENT_SECRET_SAFE_RE.search(m.group(0)):
            out.append(
                Finding(
                    "SEC_CLIENT_BUNDLE_SECRET",
                    "error",
                    rel,
                    idx,
                    messages.get(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "Client-exposed env prefix embeds secret in bundle",
                    ),
                    m.group(0),
                )
            )
    rel_l = rel.lower()
    if any(k in rel_l for k in ("vite.config", "nuxt.config", "webpack.config")):
        dm = _VITE_DEFINE_SECRET_RE.search(text)
        if dm and not _CLIENT_SECRET_SAFE_RE.search(dm.group(0)):
            ln = text[: dm.start()].count("\n") + 1
            out.append(
                Finding(
                    "SEC_CLIENT_BUNDLE_SECRET",
                    "error",
                    rel,
                    ln,
                    messages.get(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "Client-exposed env prefix embeds secret in bundle",
                    ),
                    "bundler define exposes secret",
                )
            )
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith(("//", "/*", "*", "#")):
                continue
            if re.search(r"\bsourcemap\s*:\s*true\b", line):
                out.append(
                    Finding(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "error",
                        rel,
                        idx,
                        messages.get(
                            "SEC_CLIENT_BUNDLE_SECRET",
                            "Client-exposed env prefix embeds secret in bundle",
                        ),
                        "sourcemap: true exposes source code in client bundle",
                    )
                )
    if "next.config" in rel_l:
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip()
            if stripped.startswith(("//", "/*", "*", "#")):
                continue
            if re.search(r"\bproductionBrowserSourceMaps\s*:\s*true\b", line):
                out.append(
                    Finding(
                        "SEC_CLIENT_BUNDLE_SECRET",
                        "error",
                        rel,
                        idx,
                        messages.get(
                            "SEC_CLIENT_BUNDLE_SECRET",
                            "Client-exposed env prefix embeds secret in bundle",
                        ),
                        "productionBrowserSourceMaps: true exposes source code in client bundle",
                    )
                )
    return out


