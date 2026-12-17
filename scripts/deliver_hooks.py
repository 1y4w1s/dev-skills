from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def _run_git(*args: Any, **kwargs: Any) -> Any:
    import deliver_gate

    return deliver_gate._run_git(*args, **kwargs)


def _norm_rel_file(file_str: str, root: Path) -> str:
    import deliver_gate

    return deliver_gate._norm_rel_file(file_str, root)


def _lookup_historical_failures(touched_file: Path, repo_root: Path, limit: int = 2) -> list[str]:
    try:
        rel = touched_file.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = touched_file.as_posix().replace("\\", "/")
    name = touched_file.name
    ledgers: list[Path] = []
    main_l = repo_root / "docs" / "failures.md"
    if main_l.is_file():
        ledgers.append(main_l)
    shard_dir = repo_root / "docs" / "failures"
    if shard_dir.is_dir():
        ledgers.extend(sorted(shard_dir.glob("*.md"))[:10])
    hits: list[str] = []
    for lfp in ledgers:
        try:
            for ln in lfp.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if not s or s.startswith(("# ", "|---", "| rule_id", "| Rule")):
                    continue
                if rel in s or (len(name) >= 5 and name in s):
                    hits.append(s[:120])
                    if len(hits) >= limit:
                        return hits
        except OSError:
            continue
    return hits


def _emit_hook_block(hook_event: str, reason: str, *, cursor_mode: bool = False) -> int:
    if cursor_mode:
        if hook_event == "PreToolUse":
            out: dict[str, Any] = {
                "permission": "deny",
                "user_message": reason,
                "agent_message": reason,
            }
            print(json.dumps(out))
            return 2
        out = {
            "continue": False,
            "followup_message": reason,
            "user_message": reason,
        }
        print(json.dumps(out))
        return 0 if hook_event in {"Stop", "SubagentStop"} else 2
    if hook_event == "PreToolUse":
        out = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    else:
        out = {"decision": "block", "reason": reason}
    print(json.dumps(out))
    return 2


HIGH_BLAST_PATH_MARKERS = (
    "migrations/",
    "alembic/",
    "prisma/",
    "schemas/",
    "/api/",
    ".github/workflows/",
)
HIGH_BLAST_FILENAMES = {"pyproject.toml", "package.json", "tsconfig.json"}


def _is_high_blast_path(cand: Path, repo_root: Path) -> bool:
    try:
        rel = cand.resolve().relative_to(repo_root.resolve()).as_posix().lower()
    except ValueError:
        rel = cand.as_posix().lower()
    if cand.name.lower() in HIGH_BLAST_FILENAMES:
        return True
    return any(
        marker in rel or rel.startswith(marker.lstrip("/")) for marker in HIGH_BLAST_PATH_MARKERS
    )


_SYMBOL_DEF_RE = re.compile(
    r"(?:^|\n)\s*(?:async\s+)?(?:def|class|export\s+(?:async\s+)?function|export\s+const)\s+([A-Za-z_]\w{2,})"
)


def _extract_probe_symbol(cand: Path, tool_input: dict[str, Any] | None) -> str | None:
    if isinstance(tool_input, dict):
        old_s = tool_input.get("old_string")
        if isinstance(old_s, str) and old_s.strip():
            m = _SYMBOL_DEF_RE.search(old_s)
            if m:
                return m.group(1)
    try:
        head = cand.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return None
    for m in _SYMBOL_DEF_RE.finditer(head):
        sym = m.group(1)
        if not sym.startswith("_"):
            return sym
    return None


def _find_cross_file_callers(cand: Path, repo_root: Path, symbol: str) -> list[str]:
    try:
        rel_self = cand.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel_self = cand.as_posix()
    try:
        proc = _run_git(
            ["git", "grep", "-l", "-F", symbol],
            cwd=repo_root,
            timeout=1.5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    hits = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and ln.strip() != rel_self]
    return hits[:8]


_BASH_BLOCK_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bprisma\s+migrate\s+reset\b", re.I),
        "BASH_DESTRUCTIVE_DB: prisma migrate reset is blocked; use an explicit forward migration",
    ),
    (
        re.compile(
            r"\bprisma\s+db\s+push\b[^\n;|&]*(?:--force-reset\b|--accept-data-loss\b)", re.I
        ),
        "BASH_DESTRUCTIVE_DB: prisma db push --force-reset/--accept-data-loss is blocked",
    ),
    (
        re.compile(r"\bdrizzle-kit\s+push\b[^\n;|&]*--force\b", re.I),
        "BASH_DESTRUCTIVE_DB: drizzle-kit push --force is blocked; use reviewed SQL migrations",
    ),
    (
        re.compile(r"\bterraform\s+destroy\b", re.I),
        "BASH_DESTRUCTIVE_INFRA: terraform destroy is blocked; require explicit human execution",
    ),
    (
        re.compile(
            r"\bdocker\s+(?:volume|system)\s+prune\b|\bdocker\s+volume\s+(?:rm|remove)\b", re.I
        ),
        "BASH_DESTRUCTIVE_INFRA: docker volume rm/prune is blocked to protect unowned volumes",
    ),
    (
        re.compile(
            r"\bgit\s+commit\b[^\n;|&]*(?:--no-verify\b|-n\b)"
            r"|\bgit\b[^\n;|&]*core\.hookspath\s*=",
            re.I,
        ),
        "BASH_GATE_BYPASS: git hook bypass (--no-verify/core.hooksPath) is blocked",
    ),
    (
        re.compile(r"(?:^|[;&|]\s*|cmd\s+/c\s+)(?:rd|rmdir)\b[^\n;|&]*/s\b", re.I),
        "BASH_UNSAFE_DELETE: recursive Windows rd/rmdir /s is blocked",
    ),
    (
        re.compile(r"\bgit\s+push\b[^\n;|&]*(?:--force(?!-with-lease)\b|(?<!\w)-f\b)", re.I),
        "BASH_DESTRUCTIVE_GIT: git push --force blocked; use --force-with-lease",
    ),
    (
        re.compile(r"\bgit\s+filter-repo\b", re.I),
        "BASH_DESTRUCTIVE_GIT: git filter-repo history rewrite is blocked",
    ),
    (
        re.compile(r"\b(?:DROP\s+DATABASE|TRUNCATE\s+TABLE)\b", re.I),
        "BASH_DESTRUCTIVE_DB: destructive DROP DATABASE / TRUNCATE TABLE statement is blocked",
    ),
)

_UNSAFE_RM_RE = re.compile(
    r"\brm\b[^\n;|&]*(?:-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r|--recursive)[^\n;|&]*(?:\$[{(]?[A-Za-z0-9_]+|/(?:\*|mnt/|etc/|usr/|var/|home/|root\b)|~(?:/|\s|$)|[A-Za-z]:\\|\.\.)",
    re.I,
)
_UNSAFE_PS_RM_RE = re.compile(
    r"\bRemove-Item\b[^\n;|&]*-Recurse[^\n;|&]*(?:\$env:|\$[A-Za-z_]|~|[A-Za-z]:\\|\.\.)",
    re.I,
)
_ENV_READ_RE = re.compile(
    r"\b(?:cat|head|tail|less|more|type|Get-Content|gc)\s+[^\n;|&]*\.env(?!(?:\.example|\.sample|\.template)\b)(?:\.[A-Za-z0-9_-]+)?\b",
    re.I,
)
_BARE_PRINTENV_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:printenv|Get-ChildItem\s+Env:)\s*(?:$|[;&|])", re.I
)
_SAFE_ENV_MASK_RE = re.compile(r"\bcut\s+-d\s*=\s*-f\s*1\b|\bawk\s+-F\s*=\s*", re.I)


def _known_local_packages(repo_root: Path) -> set[str]:
    known: set[str] = set()
    pkg_json = repo_root / "package.json"
    if pkg_json.is_file():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="replace"))
            for sec in ("dependencies", "devDependencies", "peerDependencies"):
                deps = data.get(sec)
                if isinstance(deps, dict):
                    known.update(str(k).lower() for k in deps)
        except (OSError, ValueError):
            pass
    for req in repo_root.glob("requirements*.txt"):
        try:
            for ln in req.read_text(encoding="utf-8", errors="replace").splitlines():
                s_ln = ln.strip()
                if s_ln and not s_ln.startswith(("#", "-")):
                    name = re.split(r"[=<>!~\s\[]", s_ln, maxsplit=1)[0].lower()
                    if name:
                        known.add(name)
        except OSError:
            pass
    return known


def _extract_install_targets(command: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for seg in re.split(r"(?:&&|\|\||;|\|)", command):
        tokens = seg.strip().split()
        if len(tokens) < 3:
            continue
        reg = ""
        start_idx = 0
        if tokens[0] in {"pip", "pip3"} and tokens[1] == "install":
            reg, start_idx = "pypi", 2
        elif (
            tokens[0] == "uv"
            and len(tokens) >= 3
            and (tokens[1] == "add" or (tokens[1] == "pip" and tokens[2] == "install"))
        ):
            reg = "pypi"
            start_idx = 2 if tokens[1] == "add" else 3
        elif tokens[0] in {"npm", "pnpm"} and tokens[1] in {"install", "i", "add"}:
            reg, start_idx = "npm", 2
        if not reg:
            continue
        skip_next = False
        for tok in tokens[start_idx:]:
            if skip_next:
                skip_next = False
                continue
            if tok in {
                "-r",
                "--requirement",
                "-c",
                "--constraint",
                "-e",
                "--editable",
                "--target",
                "-t",
                "--prefix",
            }:
                skip_next = True
                continue
            if tok.startswith("-") or tok.startswith(
                (".", "/", "~", "git+", "http://", "https://", "file:")
            ):
                continue
            pkg = tok
            if reg == "pypi":
                pkg = re.split(r"[=<>!~\[]", pkg, maxsplit=1)[0]
            else:
                if pkg.startswith("@") and "@" in pkg[1:]:
                    pkg = "@" + pkg[1:].split("@", 1)[0]
                elif "@" in pkg and not pkg.startswith("@"):
                    pkg = pkg.split("@", 1)[0]
            if pkg:
                found.append((reg, pkg))
    return found


def _registry_package_exists(registry: str, pkg: str) -> bool | None:
    if not re.fullmatch(r"[A-Za-z0-9._/@-]+", pkg):
        return False
    import http.client

    host = "pypi.org" if registry == "pypi" else "registry.npmjs.org"
    path = f"/pypi/{pkg}/json" if registry == "pypi" else f"/{pkg}"
    conn = http.client.HTTPSConnection(host, timeout=1.2)  # nosemgrep
    try:
        conn.request("HEAD", path, headers={"User-Agent": "dev-skills-pkg-check/0.4"})
        status = conn.getresponse().status
        if status == 404:
            return False
        return status < 400
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        conn.close()


_PLAN_OR_PRD_PATH_RE = re.compile(
    r"(?:^|[\s\"'=/])(?:docs/plans?|\.claude/plans)/|(?:/docs/[^/]*(?:prd|plan)[^/]*\.md\b)",
    re.I,
)
_PSEUDO_PLAN_TEXT_RE = re.compile(
    r"(?:^|\n)#{1,3}\s*(?:实施计划|行动计划|执行计划|Implementation\s+Plan|Execution\s+Plan)\b"
    r"|(?:^|\n)(?:Step|Phase)\s+1\b",
    re.I,
)


def _load_codeowners(root: Path) -> list[tuple[str, list[str]]]:
    for rel in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
        fp = root / rel
        if not fp.is_file():
            continue
        rules: list[tuple[str, list[str]]] = []
        try:
            for raw in fp.read_text(encoding="utf-8-sig").splitlines():
                ln = raw.split("#", 1)[0].strip()
                if not ln:
                    continue
                toks = ln.split()
                if len(toks) >= 2:
                    rules.append((toks[0], toks[1:]))
        except OSError:
            return []
        return rules
    return []


def _match_codeowner(rel_file: str, rules: list[tuple[str, list[str]]]) -> list[str]:
    norm = rel_file.replace("\\", "/").lstrip("./")
    matched: list[str] = []
    for pat, owners in rules:
        p = pat.lstrip("/")
        if p.endswith("/"):
            hit = norm.startswith(p) or f"/{p}" in f"/{norm}"
        elif "/" in p:
            hit = fnmatch.fnmatch(norm, p)
        else:
            hit = fnmatch.fnmatch(Path(norm).name, p) or fnmatch.fnmatch(norm, p)
        if hit:
            matched = owners
    return matched


def _read_grill_lock(repo_root: Path, session_key: str = "") -> dict[str, Any] | None:
    cands: list[Path] = []
    if session_key:
        dig = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
        cands.append(repo_root / ".claude" / "grill-locks" / f"{dig}.json")
    cands.append(repo_root / ".claude" / ".grill-lock.json")
    for lock_fp in cands:
        if not lock_fp.is_file():
            continue
        data = _load_json_dict(lock_fp)
        if str(data.get("status", "")).lower() == "open":
            return data
    return None


def _is_plan_or_prd_path(cand_fp: Path, repo_root: Path) -> bool:
    try:
        rel = cand_fp.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = cand_fp.as_posix().replace("\\", "/")
    norm = f"/{rel.lstrip('/')}"
    return bool(_PLAN_OR_PRD_PATH_RE.search(norm))


def _inspect_tool_path(
    cand_fp: Path,
    repo_root: Path,
    tool_name: str,
    tool_input: dict[str, Any] | None = None,
    session_key: str = "",
) -> str | None:
    if tool_name.lower() not in {
        "edit",
        "write",
        "multiedit",
        "aki__edit_file",
        "aki__write_file",
        "aki__move_file",
        "aki__delete_file",
        "delete",
        "move_file",
        "rename_file",
    }:
        return None
    _PROTECTED_FILES = (
        ".claude/settings.json",
        ".codex/hooks.json",
        ".cursor/hooks.json",
        ".dev-skills.json",
        "scripts/deliver_gate.py",
        "scripts/sec_gate.py",
        "scripts/gate_common.py",
        "scripts/heavy_sandbox.py",
        "scripts/semantic_providers.py",
        "scripts/deliver_daemon.py",
    )
    _PROTECTED_DIR_PREFIXES = (
        ".git/hooks/",
        ".claude/hooks/",
        ".claude/rules/",
    )
    _PROTECTED_EXACT_DIRS = (
        "scripts",
        ".claude",
        ".claude/hooks",
        ".claude/rules",
        ".git",
        ".git/hooks",
        ".codex",
        ".cursor",
    )
    try:
        resolved_cand = cand_fp.resolve()
    except OSError:
        resolved_cand = Path(os.path.normpath(str(cand_fp)))
    posix = resolved_cand.as_posix().lower()
    try:
        rel_posix = resolved_cand.relative_to(repo_root.resolve()).as_posix().lower()
    except (OSError, ValueError):
        rel_posix = _norm_rel_file(posix, repo_root).lower()
    if posix.endswith("/.claude/settings.local.json") or rel_posix == ".claude/settings.local.json":
        return (
            "AGENT_LOCAL_SECRET_CONFIG: autonomous edit to .claude/settings.local.json is blocked"
        )
    if (
        any(posix.endswith(f"/{h}") or rel_posix == h for h in _PROTECTED_FILES)
        or posix.endswith("-baseline.json")
        or posix.endswith("/baseline.json")
        or rel_posix == "baseline.json"
    ):
        return f"AGENT_HOOK_TAMPER: autonomous edit to protected gate/config {rel_posix} is blocked"
    if any(pfx in f"/{posix}" or rel_posix.startswith(pfx) for pfx in _PROTECTED_DIR_PREFIXES):
        return (
            f"AGENT_HOOK_TAMPER: autonomous edit inside protected guardrail dir "
            f"{rel_posix} is blocked"
        )
    if tool_name.lower() in {
        "aki__move_file",
        "aki__delete_file",
        "delete",
        "move_file",
        "rename_file",
    } and (
        rel_posix in _PROTECTED_EXACT_DIRS
        or any(posix.endswith(f"/{d}") for d in _PROTECTED_EXACT_DIRS)
    ):
        return (
            f"AGENT_HOOK_TAMPER: autonomous {tool_name} on protected guardrail dir "
            f"{rel_posix} is blocked"
        )
    if posix.endswith("/.claude/.grill-lock.json") or rel_posix == ".claude/.grill-lock.json":
        if _read_grill_lock(repo_root) is not None:
            new_txt = str(
                (tool_input or {}).get("content") or (tool_input or {}).get("new_string") or ""
            )
            if re.search(r'"status"\s*:\s*"(?:resolved|deferred)"', new_txt, re.I) and not (
                re.search(r'"owner_confirmation"\s*:\s*"[^"]{2,}"', new_txt)
            ):
                return (
                    "GRILL_LOCK_TAMPER: unlocking .claude/.grill-lock.json requires "
                    "non-empty owner_confirmation field"
                )
    grill_lock = _read_grill_lock(repo_root, session_key)
    if grill_lock is not None and _is_plan_or_prd_path(resolved_cand, repo_root):
        scopes = grill_lock.get("scope_paths")
        in_scope = True
        if isinstance(scopes, list) and scopes:
            in_scope = any(
                rel_posix.startswith(_norm_rel_file(str(sp), repo_root).lower())
                for sp in scopes
                if isinstance(sp, str)
            )
        if not in_scope:
            return None
        if session_key and _get_session_mode(session_key) == "rush":
            _record_rush_deferred(session_key, f"GRILL_LOCK_DEFERRED ({rel_posix})")
            return None
        qs = grill_lock.get("blocking_questions") or []
        count_note = f" ({len(qs)} unresolved)" if isinstance(qs, list) and qs else ""
        return (
            f"GRILL_LOCK_ACTIVE: cannot write plan/PRD{count_note} while "
            ".claude/.grill-lock.json is open; finish interview-grill first"
        )
    try:
        if not resolved_cand.is_relative_to(repo_root.resolve()):
            return "PATH_OUTSIDE_WORKSPACE: write/edit outside repo root is blocked"
    except OSError:
        return None
    return None


_BASH_PROTECTED_TARGET_RE = re.compile(
    r"(?:\.claude/settings(?:\.local)?\.json|\.claude/\.grill-lock\.json"
    r"|\.claude/(?:hooks|rules)(?:/|\b)|\.git/hooks/|\.codex/hooks\.json|\.cursor/hooks\.json"
    r"|\.dev-skills\.json|baseline\.json|deliver_gate\.py\b|sec_gate\.py\b"
    r"|gate_common\.py\b|heavy_sandbox\.py\b|semantic_providers\.py\b|deliver_daemon\.py\b)",
    re.I,
)
_BASH_PROTECTED_DIR_RE = re.compile(
    r"(?:^|[\s\"'=;])(?:scripts|\.claude(?:/(?:hooks|rules))?|\.git(?:/hooks)?|\.codex|\.cursor)(?:/|(?=$|[\s\"'|;&]))",
    re.I,
)
_BASH_REDIRECT_TO_PROTECTED_RE = re.compile(
    r"(?:^|[\s;|&])(?:1?>>?)\s*[\"']?[^\s\"'|;&]*(?:"
    r"\.claude/settings(?:\.local)?\.json|\.claude/\.grill-lock\.json"
    r"|\.claude/(?:hooks|rules)(?:/|\b)|\.git(?:/hooks)?(?:/|\b)|\.codex(?:/hooks\.json)?|\.cursor(?:/hooks\.json)?"
    r"|\.dev-skills\.json|baseline\.json|deliver_gate\.py\b|sec_gate\.py\b"
    r"|gate_common\.py\b|heavy_sandbox\.py\b|semantic_providers\.py\b|deliver_daemon\.py\b|scripts/"
    r")",
    re.I,
)
_BASH_WRITE_REDIRECT_RE = re.compile(
    r"(?:^|[\s;|&])(?:1?>>?)\s*[^&\s]",
)
_BASH_MUTATE_OR_FORCE_RE = re.compile(
    r"(?:\b(?:sed|rm|del|rmdir|rd|mv|cp|chmod|chown|tee|truncate"
    r"|Set-Content|Out-File|Remove-Item|Move-Item|Copy-Item)\b"
    r"|\bgit\s+(?:add\s+[^\n;|&]*(?:-f|--force)|checkout|restore|clean)\b"
    r"|\b(?:python\S*|py)\s+(?:-[A-Za-z]+\s+)*-c\b|\bnode\s+-e\b)",
    re.I,
)
_BASH_OBFUSCATED_EXEC_RE = re.compile(
    r"\bbase64\s+(?:-d|--decode)\b[^|\n]*\|\s*(?:sh|bash|zsh|python[3]?|node)\b"
    r"|\bprintf\b[^|\n]*\|\s*(?:sh|bash|zsh)\b"
    r"|\beval\s+[\"\'\$\(]",
    re.I,
)
_SECRET_FILE_PATH_RE = re.compile(
    r"(?:^|/)(?:\.env(?!(?:\.example|\.sample|\.template)$)(?:\.[A-Za-z0-9_.-]+)?|id_rsa|id_ed25519|\.npmrc|\.pypirc|credentials\.json|\.claude/settings\.local\.json)$"
    r"|\.(?:pem|key)$",
    re.I,
)
_TEST_CMD_RE = re.compile(
    r"\b(?:pytest|py\.test|python[3]?\s+-m\s+(?:pytest|unittest)|(?:npm|pnpm|yarn)\s+test|cargo\s+test|go\s+test)\b",
    re.I,
)
_CLAIM_ALL_TESTS_RE = re.compile(
    r"(?:\ball\s+tests?\s+pass(?:ed)?\b|\btests?\s+all\s+green\b|全部测试通过|测试全部通过|全量测试通过)",
    re.I,
)


def _inspect_bash_command(
    command: str,
    repo_root: Path,
    *,
    check_registry: bool | None = None,
) -> str | None:
    if _BASH_OBFUSCATED_EXEC_RE.search(command):
        return (
            "BASH_OBFUSCATED_EXEC: obfuscated/dynamic shell execution "
            "(base64/printf/eval) is blocked"
        )
    norm_cmd = command.replace("\\", "/")
    while "/./" in norm_cmd:
        norm_cmd = norm_cmd.replace("/./", "/")
    norm_cmd = re.sub(r"(^|[\s\"'=;])(?:\./)+", r"\1", norm_cmd)
    if (
        (
            (_BASH_PROTECTED_TARGET_RE.search(norm_cmd) or _BASH_PROTECTED_DIR_RE.search(norm_cmd))
            and _BASH_MUTATE_OR_FORCE_RE.search(norm_cmd)
        )
        or _BASH_REDIRECT_TO_PROTECTED_RE.search(norm_cmd)
    ):
        return "BASH_GATE_BYPASS: mutating or force-staging protected hook/agent config is blocked"
    if (
        _read_grill_lock(repo_root) is not None
        and _PLAN_OR_PRD_PATH_RE.search(norm_cmd)
        and (_BASH_MUTATE_OR_FORCE_RE.search(norm_cmd) or _BASH_WRITE_REDIRECT_RE.search(norm_cmd))
    ):
        return (
            "GRILL_LOCK_ACTIVE: mutating plan/PRD via Bash while "
            ".claude/.grill-lock.json is open is blocked"
        )
    for pat, msg in _BASH_BLOCK_PATTERNS:
        if pat.search(command):
            return msg
    if _UNSAFE_RM_RE.search(command) or _UNSAFE_PS_RM_RE.search(command):
        return (
            "BASH_UNSAFE_DELETE: recursive delete with unbound variable "
            "or out-of-workspace path is blocked"
        )
    if (_ENV_READ_RE.search(command) or _BARE_PRINTENV_RE.search(command)) and not (
        _SAFE_ENV_MASK_RE.search(command)
    ):
        return "BASH_SECRET_EXPOSURE: plaintext .env / env dump blocked; use cut -d= -f1"
    do_reg = (
        check_registry
        if check_registry is not None
        else os.environ.get("DEV_SKILLS_PKG_CHECK") == "1"
    )
    if do_reg:
        local_known = _known_local_packages(repo_root)
        stdlib = getattr(sys, "stdlib_module_names", frozenset())
        for reg, pkg in _extract_install_targets(command):
            if pkg.lower() in local_known or (reg == "pypi" and pkg in stdlib):
                continue
            dg_mod = sys.modules.get("deliver_gate")
            reg_fn = getattr(dg_mod, "_registry_package_exists", _registry_package_exists)
            exists = reg_fn(reg, pkg)
            if exists is False:
                return (
                    f"SLOPSQUAT_PACKAGE_NOT_FOUND: {pkg!r} returned 404 on {reg}; "
                    "verify package name before installing"
                )
    return None


def _hook_state_dir() -> Path:
    env_dir = os.environ.get("DEV_SKILLS_HOOK_STATE_DIR")
    if env_dir:
        return Path(env_dir)
    import tempfile

    return Path(tempfile.gettempdir()) / "devskills_hook_state"


def _update_stop_loss_count(session_key: str, file_path: Path, passed: bool) -> int:
    state_root = _hook_state_dir()
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    state_file = state_root / f"{digest}.json"
    file_key = str(file_path.resolve())
    raw_data: dict[str, Any] = {}
    try:
        if state_file.is_file():
            loaded = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_data = loaded
    except (OSError, ValueError, json.JSONDecodeError):
        raw_data = {}
    prev_val = raw_data.get(file_key, 0)
    count = 0 if passed else (int(prev_val) if isinstance(prev_val, int) else 0) + 1
    raw_data[file_key] = count
    try:
        _save_json_dict(state_root, state_file, raw_data)
    except OSError:
        pass
    return count


def _update_doom_loop_state(
    session_key: str,
    tool_name: str,
    tool_input: dict[str, Any] | None,
) -> int:
    state_root = _hook_state_dir()
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    state_file = state_root / f"{digest}.json"
    raw_data: dict[str, Any] = {}
    try:
        if state_file.is_file():
            loaded = json.loads(state_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_data = loaded
    except (OSError, ValueError, json.JSONDecodeError):
        raw_data = {}
    payload_txt = json.dumps({"tool": tool_name, "input": tool_input or {}}, sort_keys=True)
    call_id = hashlib.sha256(payload_txt.encode("utf-8")).hexdigest()[:12]
    hist = raw_data.get("__tool_history__", [])
    if not isinstance(hist, list):
        hist = []
    hist = [str(x) for x in hist[-4:]] + [call_id]
    raw_data["__tool_history__"] = hist
    try:
        _save_json_dict(state_root, state_file, raw_data)
    except OSError:
        pass
    return hist.count(call_id)


_DEV_SKILLS_HOME = Path(__file__).resolve().parent.parent
_COMPACT_INVARIANTS = (
    "DEV-SKILLS INVARIANTS: 1) Run deliver_gate.py --tier full before final handoff; "
    "2) Keep scripts/skills/locales/README/overview SSoT in sync; "
    "3) Never bypass hooks, leak secrets, or run destructive DDL; "
    "4) Run preflight_probe.py before brownfield edits; verify runtime/tests on targets."
)
_RUSH_COMPACT_INVARIANTS = (
    "DEV-SKILLS RUSH MODE: Red-line invariants only (no secrets, injection, or destructive DDL). "
    "Skip PRD/docs/ceremony; use non-destructive hide for unfinished entries; "
    "non-critical findings are deferred until returning to normal mode."
)
_VALID_SESSION_MODES = {"normal", "rush", "strict", "overhaul"}
_MODE_SWITCH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "normal",
        re.compile(
            r"(?:^|\s)/normal\b|恢复正常|正常流程|退出赶工|取消赶工|\bnormal\s*mode\b",
            re.IGNORECASE,
        ),
    ),
    (
        "strict",
        re.compile(
            r"(?:^|\s)/strict\b|严查|深度审计|严格模式|全面审计|\bfull\s*audit\b|\bstrict\s*mode\b",
            re.IGNORECASE,
        ),
    ),
    (
        "overhaul",
        re.compile(
            r"(?:^|\s)/overhaul\b|大刀阔斧|推倒重来|推倒重塑|彻底重做|整体重塑|重做\s*ui"
            r"|\boverhaul\b|\bfull\s+redesign\b",
            re.IGNORECASE,
        ),
    ),
    (
        "rush",
        re.compile(
            r"(?:^|\s)/rush\b|赶工|紧急|先跑通|先上线|跳过完整流程|别走流程|先不管流程"
            r"|\bhotfix\b|\bquick\s*fix\b|\brush\s*mode\b",
            re.IGNORECASE,
        ),
    ),
)
_DOC_ONLY_PROMPT_RE = re.compile(
    r"(?:readme|\.md\b|文档|说明文档|旧说明).*(?:删|改|更新|补充|精简|重写|edit|update|remove|delete)"
    r"|(?:删|改|更新|补充|精简|重写|edit|update|remove|delete).*(?:readme|\.md\b|文档|说明)",
    re.IGNORECASE,
)
_DOC_ONLY_CODE_EXEC_RE = re.compile(
    r"(?:写代码|实现接口|改代码|建表|执行迁移|部署到|发版上线|修复\s*bug)",
    re.IGNORECASE,
)
_SHORT_CONFIRM_RE = re.compile(
    r"^\s*(?:好|好的|行|可以|确认|同意|干吧|改吧|开干|继续|选\s*[a-cA-C]|按推荐来"
    r"|ok|okay|yes|yep|go|lgtm|proceed|confirm(?:ed)?|option\s*[a-cA-C])"
    r"(?:[，,、\s]*(?:好|好的|行|可以|干吧|改吧|开干|继续|go|ok))?[！!。.,，\s]*$",
    re.IGNORECASE,
)
_HIGH_RISK_CONCURRENCY_PATH_RE = re.compile(
    r"(?:\.sql$|/(?:migrations?|alembic|prisma|auth|oauth|rbac|payment|billing|order|orders"
    r"|wallet|ledger|inventory|checkout|lock|webhook)/"
    r"|(?:^|/)(?:pay|payment|billing|order|balance|wallet|auth|lock|checkout)[^/]*"
    r"\.(?:py|ts|js|go|rs|java|kt|rb|php)$)",
    re.IGNORECASE,
)
_FRONTEND_PROD_EXTS = {".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".sass", ".less"}
_SKILL_ROUTE_TABLE: tuple[dict[str, Any], ...] = (
    {
        "domain": "security",
        "skill_rel": "skills/security/SKILL.md",
        "prompt_re": re.compile(
            r"(?:安全|鉴权|权限|注入|漏洞|xss|csrf|ssrf|oauth|jwt|rbac|secret|crypto|auth|security)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:/(?:\.github/workflows|auth|oauth|rbac|acl|crypto|security)/|(?:^|/)dockerfile$)",
            re.IGNORECASE,
        ),
        "redline": "No hardcoded secrets, SQLi/XSS/SSRF/cmd-injection, or broken authz checks.",
    },
    {
        "domain": "storage",
        "skill_rel": "skills/storage/SKILL.md",
        "prompt_re": re.compile(
            r"(?:数据库|建表|迁移|索引|慢查询|schema|migration|sql|postgres|mysql|sqlite|redis|orm|prisma|alembic)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:\.sql$|/(?:migrations?|alembic|prisma|schema|models|db|storage)/)",
            re.IGNORECASE,
        ),
        "redline": (
            "Parameterized queries only; no destructive DDL/DROP without explicit backup."
        ),
    },
    {
        "domain": "frontend",
        "skill_rel": "skills/frontend/SKILL.md",
        "prompt_re": re.compile(
            r"(?:前端|页面|组件|样式|布局|响应式|css|html|react|vue|svelte|tailwind|tsx|jsx|ui\b)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:\.(?:tsx|jsx|vue|svelte|css|scss|sass|less|html)$|/(?:components|pages|views|styles|frontend)/)",
            re.IGNORECASE,
        ),
        "redline": (
            "No raw innerHTML XSS, broken layout overflow, or unhandled async UI errors."
        ),
    },
    {
        "domain": "ux-design",
        "skill_rel": "skills/ux-design/SKILL.md",
        "prompt_re": re.compile(
            r"(?:交互|用户体验|原型|线框|信息架构|可用性|design\s*system|wireframe|ux\b|usability|a11y|accessibility)",
            re.IGNORECASE,
        ),
        "path_re": None,
        "redline": (
            "Keep primary action clear, feedback immediate, and destructive actions confirmable."
        ),
    },
    {
        "domain": "testing",
        "skill_rel": "skills/testing/SKILL.md",
        "prompt_re": re.compile(
            r"(?:单测|测试|覆盖率|回归|fixture|mock|pytest|jest|vitest|playwright|e2e|unit\s*test)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:(?:^|/)(?:tests?|__tests__|spec)/|\.(?:test|spec)\.[a-z0-9]+$|_test\.(?:py|go|rs|ts|js)$|(?:^|/)test_[^/]+\.py$)",
            re.IGNORECASE,
        ),
        "redline": (
            "No flaky sleeps, real external side effects, or vacuous assertions."
        ),
    },
    {
        "domain": "ai",
        "skill_rel": "skills/ai/SKILL.md",
        "prompt_re": re.compile(
            r"(?:大模型|提示词|智能体|工作流|rag\b|llm\b|prompt|agent|mcp\b|embedding|vector|tool\s*call)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:/(?:prompts?|agents?|llm|mcp|rag)/|(?:^|/)(?:prompt|agent|llm|mcp)[^/]*\.(?:py|ts|js)$)",
            re.IGNORECASE,
        ),
        "redline": (
            "Delimit untrusted user input from system prompts; bound tool loops and budgets."
        ),
    },
    {
        "domain": "release",
        "skill_rel": "skills/release/SKILL.md",
        "prompt_re": re.compile(
            r"(?:发布|上线|发版|回滚|版本|changelog|release|deploy|rollback|ci/cd|github\s*actions|semver)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:^|/)(?:changelog\.md|pyproject\.toml|package\.json|cargo\.toml|release[^/]*|ci\.ya?ml)$",
            re.IGNORECASE,
        ),
        "redline": (
            "Confirm rollback path and green critical checks before any tag, push, or deploy."
        ),
    },
    {
        "domain": "backend",
        "skill_rel": "skills/backend/SKILL.md",
        "prompt_re": re.compile(
            r"(?:后端|接口|服务|并发|事务|幂等|限流|队列|api\b|endpoint|service|controller|handler|worker|grpc|fastapi|django|flask|express)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(
            r"(?:\.(?:py|go|rs|java|kt|rb|php)$|/(?:api|routes?|controllers?|services?|handlers?|server|backend)/)",
            re.IGNORECASE,
        ),
        "redline": (
            "Validate inputs at boundary, set outbound I/O timeouts, never swallow errors."
        ),
    },
    {
        "domain": "systematic-debugging",
        "skill_rel": "skills/systematic-debugging/SKILL.md",
        "prompt_re": re.compile(
            r"(?:报错|排查|根因|定位|崩溃|卡死|traceback|stack\s*trace|debug|crash|root\s*cause|bug\b)",
            re.IGNORECASE,
        ),
        "path_re": None,
        "redline": (
            "Reproduce and read primary error/stack trace before patching; stop after 2 tries."
        ),
    },
    {
        "domain": "change-impact",
        "skill_rel": "skills/change-impact/SKILL.md",
        "prompt_re": re.compile(
            r"(?:重构|影响面|改接口|破坏性|兼容|refactor|breaking\s*change|blast\s*radius|callers?)",
            re.IGNORECASE,
        ),
        "path_re": None,
        "redline": (
            "Preserve public caller contracts and check cross-file references before edits."
        ),
    },
    {
        "domain": "docs-worker",
        "skill_rel": "skills/docs-worker/SKILL.md",
        "prompt_re": re.compile(
            r"(?:文档|readme|架构图|说明文档|docs?\b|architecture\s*doc|adr\b)",
            re.IGNORECASE,
        ),
        "path_re": re.compile(r"(?:\.md$|/docs/)", re.IGNORECASE),
        "redline": (
            "Keep docs aligned with actual code paths and symbols; no invented counts or APIs."
        ),
    },
)
_SKILL_ROUTE_BY_DOMAIN: dict[str, dict[str, Any]] = {
    entry["domain"]: entry for entry in _SKILL_ROUTE_TABLE
}


def _detect_session_mode_change(prompt_text: str) -> str | None:
    for mode, pattern in _MODE_SWITCH_PATTERNS:
        if pattern.search(prompt_text):
            return mode
    return None


def _get_session_mode(session_key: str) -> str:
    if not session_key:
        return "normal"
    _, state_file = _hook_state_file(session_key)
    mode = str(_load_json_dict(state_file).get("__session_mode__", "normal")).lower()
    return mode if mode in _VALID_SESSION_MODES else "normal"


def _record_rush_deferred(session_key: str, item: str) -> None:
    if not session_key or not item.strip():
        return
    state_root, state_file = _hook_state_file(session_key)
    data = _load_json_dict(state_file)
    deferred = [str(x) for x in (data.get("__rush_deferred__") or []) if isinstance(x, str)]
    entry = item.strip()[:180]
    if entry not in deferred:
        deferred.append(entry)
        data["__rush_deferred__"] = deferred[-20:]
        _save_json_dict(state_root, state_file, data)


def _resolve_skill_file(repo_root: Path, skill_rel: str) -> Path | None:
    for base in (repo_root, _DEV_SKILLS_HOME):
        cand = base / skill_rel
        if cand.is_file():
            return cand
    return None


def _match_skills_for_prompt(prompt_text: str, *, limit: int = 2) -> list[str]:
    if _DOC_ONLY_PROMPT_RE.search(prompt_text) and not _DOC_ONLY_CODE_EXEC_RE.search(prompt_text):
        return ["docs-worker"]
    matched: list[str] = []
    for entry in _SKILL_ROUTE_TABLE:
        pat = entry["prompt_re"]
        if pat is not None and pat.search(prompt_text):
            matched.append(str(entry["domain"]))
            if len(matched) >= limit:
                break
    return matched


def _build_runtime_risk_guard(
    file_path: Path,
    repo_root: Path,
    session_mode: str,
    state_root: Path,
    state_file: Path,
    st_data: dict[str, Any],
) -> list[str]:
    try:
        rel = file_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = file_path.as_posix().replace("\\", "/")
    norm = f"/{rel.lstrip('/')}"
    hints: list[str] = []
    intake = st_data.get("__task_intake__")
    intake_risk = str(intake.get("risk", "")).lower() if isinstance(intake, dict) else ""
    if _HIGH_RISK_CONCURRENCY_PATH_RE.search(norm) and intake_risk != "high":
        hints.append(
            f"HIGH_RISK_RUNTIME_GUARD ({file_path.name}): high-risk write/schema/auth path "
            "detected while task intake risk is not marked high; verify concurrency/race safety, "
            "idempotency/retries, backward/old-data compatibility, and cross-file callers."
        )
    if session_mode == "overhaul":
        ext = file_path.suffix.lower()
        if ext == ".html":
            if not st_data.get("__overhaul_preview_seen__"):
                st_data["__overhaul_preview_seen__"] = True
                _save_json_dict(state_root, state_file, st_data)
        elif ext in _FRONTEND_PROD_EXTS and not st_data.get("__overhaul_preview_seen__"):
            hints.append(
                f"OVERHAUL_PREVIEW_REMINDER ({file_path.name}): overhaul mode active without a "
                "standalone real-data HTML preview yet; confirm Before/After visual direction "
                "(ban AI-slop left color bars, neon gradients, static pulsing dots, repeated "
                "headings) before broad production UI edits."
            )
    return hints


def _match_skills_for_path(file_path: Path, repo_root: Path, *, limit: int = 2) -> list[str]:
    try:
        rel = file_path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = file_path.as_posix().replace("\\", "/")
    norm = f"/{rel.lstrip('/')}"
    matched: list[str] = []
    for entry in _SKILL_ROUTE_TABLE:
        pat = entry["path_re"]
        domain = str(entry["domain"])
        if pat is None:
            continue
        if domain == "backend" and "testing" in matched:
            continue
        if domain == "docs-worker" and "release" in matched:
            continue
        if pat.search(norm):
            matched.append(domain)
            if len(matched) >= limit:
                break
    return matched


def _format_skill_injection(domain: str, mode: str, repo_root: Path) -> str:
    entry = _SKILL_ROUTE_BY_DOMAIN.get(domain)
    if entry is None:
        return ""
    redline = str(entry["redline"])
    if mode == "rush":
        return f"[SKILL_REDLINE:{domain}] {redline}"
    skill_rel = str(entry["skill_rel"])
    fp = _resolve_skill_file(repo_root, skill_rel)
    if fp is None:
        return f"[SKILL_REDLINE:{domain}] {redline}"
    try:
        raw = fp.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return f"[SKILL_REDLINE:{domain}] {redline}"
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            raw = parts[2].strip()
    if len(raw) > 3500:
        raw = raw[:3500].rstrip() + "\n...[truncated]"
    return f"[AUTO_SKILL:{domain} ({skill_rel})]\n{raw}"


def _inject_skills_for_domains(
    domains: list[str],
    mode: str,
    state_root: Path,
    state_file: Path,
    data: dict[str, Any],
    repo_root: Path,
) -> list[str]:
    if not domains:
        return []
    raw_injected = data.get("__injected_skills__")
    injected: dict[str, str] = {}
    if isinstance(raw_injected, dict):
        injected = {str(k): str(v) for k, v in raw_injected.items()}
    elif isinstance(raw_injected, list):
        injected = {str(k): "normal" for k in raw_injected}
    blocks: list[str] = []
    changed = False
    for domain in domains:
        prev_mode = injected.get(domain)
        if prev_mode is not None and not (prev_mode == "rush" and mode != "rush"):
            continue
        rendered = _format_skill_injection(domain, mode, repo_root)
        if rendered:
            blocks.append(rendered)
            injected[domain] = mode
            changed = True
    if changed:
        data["__injected_skills__"] = injected
        _save_json_dict(state_root, state_file, data)
    return blocks
_CONSTRAINT_CUE_RE = re.compile(
    r"(?:不要|不能|不可|禁止|别|必须|务必|只能|只改|只看|记住|保留|确保|先.{0,8}再"
    r"|don't|do not|must|never|always|only|avoid|keep|ensure|without)",
    re.IGNORECASE,
)


def _extract_user_constraints(prompt_text: str) -> list[str]:
    extracted: list[str] = []
    for raw_line in re.split(r"[\r\n]+|[。；;]+", prompt_text):
        clause = re.sub(r"\s+", " ", raw_line).strip()
        if len(clause) < 4:
            continue
        if _CONSTRAINT_CUE_RE.search(clause):
            extracted.append(clause[:180])
    return extracted


_SCENARIO_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "debugging",
        re.compile(
            r"(?:报错|失败|卡住|异常|traceback|error|bug|crash|debug|fix)",
            re.IGNORECASE,
        ),
        "SCENARIO_HINT [debugging]: Trace root cause & read primary error/code before patching.",
    ),
    (
        "decision",
        re.compile(
            r"(?:选型|权衡|对比|该不该|方案|tradeoff|which option|should we|compare)",
            re.IGNORECASE,
        ),
        "SCENARIO_HINT [decision]: Compare concrete tradeoffs and reversible steps before acting.",
    ),
    (
        "subtraction",
        re.compile(
            r"(?:精简|冗余|清理|死代码|dead code|bloat|simplify|cleanup|subtract)",
            re.IGNORECASE,
        ),
        "SCENARIO_HINT [subtraction]: Check consumers/failures read-only before deleting code.",
    ),
)


def _detect_scenario_hints(prompt_text: str) -> list[str]:
    hints: list[str] = []
    for _name, pattern, msg in _SCENARIO_RULES:
        if pattern.search(prompt_text):
            hints.append(msg)
    return hints


def _hook_state_file(session_key: str) -> tuple[Path, Path]:
    state_root = _hook_state_dir()
    digest = hashlib.sha256(session_key.encode("utf-8")).hexdigest()[:16]
    return state_root, state_root / f"{digest}.json"


def _load_json_dict(path: Path) -> dict[str, Any]:
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return {}


def _save_json_dict(state_root: Path, path: Path, data: dict[str, Any]) -> None:
    import tempfile

    try:
        state_root.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".hook_", suffix=".tmp", dir=str(state_root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(data))
            os.replace(tmp_name, path)
        except OSError:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    except OSError:
        pass


def _handle_lifecycle_context_hook(
    hook_event: str, payload: dict[str, Any], session_key: str, repo_root: Path
) -> int:
    source = str(payload.get("source", "")).lower()
    state_root, state_file = _hook_state_file(session_key)
    data = _load_json_dict(state_file)
    state_dirty = False
    if source == "compact":
        data["__injected_skills__"] = {}
        state_dirty = True
    current_mode = str(data.get("__session_mode__", "normal")).lower()
    if current_mode not in _VALID_SESSION_MODES:
        current_mode = "normal"
    mode_notes: list[str] = []
    skill_blocks: list[str] = []
    latched: list[str] = [
        str(x) for x in (data.get("__user_constraints__") or []) if isinstance(x, str) and x.strip()
    ]
    prompt_raw = (
        payload.get("prompt") or payload.get("user_prompt") or payload.get("message") or ""
    )
    prompt_text = prompt_raw if isinstance(prompt_raw, str) else ""
    skip_prompt_route = False
    if hook_event == "UserPromptSubmit" and prompt_text.strip():
        intake_rec = data.get("__task_intake__")
        if (
            isinstance(intake_rec, dict)
            and intake_rec.get("awaiting_confirm") is True
            and _SHORT_CONFIRM_RE.match(prompt_text)
        ):
            intake_rec["awaiting_confirm"] = False
            data["__task_intake__"] = intake_rec
            _save_json_dict(state_root, state_file, data)
            mode_notes.append(
                "INTAKE_CONFIRMED: proceeding with aligned scope, risk, and mode."
            )
            skip_prompt_route = True
        new_mode = None if skip_prompt_route else _detect_session_mode_change(prompt_text)
        if new_mode is not None and new_mode != current_mode:
            prev_mode = current_mode
            current_mode = new_mode
            data["__session_mode__"] = current_mode
            if current_mode == "overhaul":
                data["__overhaul_preview_seen__"] = False
            state_dirty = True
            if current_mode == "rush":
                mode_notes.append(
                    "SESSION_MODE [rush]: red-line-only guardrails active; "
                    "PRD/docs/ceremony skipped; use non-destructive hide for unfinished entries; "
                    "gates softened to fail_on=critical (non-critical findings deferred)."
                )
            elif current_mode == "strict":
                mode_notes.append(
                    "SESSION_MODE [strict]: full audit guardrails active (fail_on=all)."
                )
            elif current_mode == "overhaul":
                mode_notes.append(
                    "SESSION_MODE [overhaul]: minimal-diff restraint lifted; extract data/action "
                    "inventory first, build a standalone real-data HTML Before/After preview for "
                    "UI overhauls (ban AI-slop tells), and wait for visual sign-off before "
                    "editing production files."
                )
            else:
                mode_notes.append(
                    "SESSION_MODE [normal]: standard workflow and full skill guardrails restored."
                )
            if prev_mode == "rush" and current_mode != "rush":
                raw_inj = data.get("__injected_skills__")
                if isinstance(raw_inj, dict):
                    data["__injected_skills__"] = {
                        str(k): str(v) for k, v in raw_inj.items() if str(v) != "rush"
                    }
                deferred = [
                    str(x)
                    for x in (data.get("__rush_deferred__") or [])
                    if isinstance(x, str) and x.strip()
                ]
                if deferred:
                    mode_notes.append(
                        f"RUSH_DEFERRED_CLEANUP ({len(deferred)} item(s)): "
                        + " | ".join(deferred)
                    )
                    data["__rush_deferred__"] = []
        new_items = _extract_user_constraints(prompt_text)
        if not new_items and not latched and len(prompt_text.strip()) >= 8:
            new_items = ["GOAL: " + re.sub(r"\s+", " ", prompt_text.strip())[:180]]
        for item in new_items:
            if item not in latched:
                latched.append(item)
                state_dirty = True
        if len(latched) > 10:
            latched = latched[-10:]
            state_dirty = True
        if state_dirty:
            data["__user_constraints__"] = latched
            _save_json_dict(state_root, state_file, data)
            state_dirty = False
        if not skip_prompt_route:
            prompt_domains = _match_skills_for_prompt(prompt_text)
            skill_blocks = _inject_skills_for_domains(
                prompt_domains, current_mode, state_root, state_file, data, repo_root
            )
    elif state_dirty:
        _save_json_dict(state_root, state_file, data)
    already = bool(data.get("__invariants_injected__"))
    scenario_hints: list[str] = []
    if hook_event == "UserPromptSubmit" and prompt_text.strip():
        scenario_hints = _detect_scenario_hints(prompt_text)
    if hook_event == "SessionStart" or source == "compact" or not already:
        data["__invariants_injected__"] = True
        _save_json_dict(state_root, state_file, data)
        parts = [_RUSH_COMPACT_INVARIANTS if current_mode == "rush" else _COMPACT_INVARIANTS]
        if latched:
            parts.append("USER CONSTRAINTS (AUTO-LATCHED): " + " | ".join(latched))
        grill_lock = _read_grill_lock(repo_root)
        if grill_lock is not None and current_mode != "rush":
            qs = grill_lock.get("blocking_questions") or []
            parts.append(f"ACTIVE GRILL LOCK ({len(qs)} unresolved): {qs[:5]}")
        failures_md = repo_root / "docs" / "failures.md"
        if failures_md.is_file() and current_mode != "rush":
            try:
                f_rows = [
                    ln
                    for ln in failures_md.read_text(encoding="utf-8", errors="replace").splitlines()
                    if ln.startswith("| `")
                ]
                if f_rows:
                    parts.append(
                        f"ACTIVE FAILURE LEDGER: {len(f_rows)} item(s) in docs/failures.md."
                    )
            except OSError:
                pass
        try:
            st = _run_git(
                ["git", "status", "--porcelain"],
                cwd=repo_root,
                timeout=1.0,
            )
            if st.returncode == 0 and st.stdout.strip():
                dirty = [ln[3:].strip() for ln in st.stdout.splitlines() if len(ln) > 3]
                parts.append(f"DIRTY WORKING TREE ({len(dirty)} file(s)): {', '.join(dirty[:5])}")
        except (OSError, subprocess.TimeoutExpired):
            pass
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": hook_event,
                        "additionalContext": "\n".join(
                            parts + mode_notes + skill_blocks + scenario_hints
                        ),
                    }
                },
                ensure_ascii=False,
            )
        )
    elif mode_notes or skill_blocks or scenario_hints:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": hook_event,
                        "additionalContext": "\n".join(mode_notes + skill_blocks + scenario_hints),
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0


def _check_concurrent_writer_warning(
    session_key: str, touched_file: Path, repo_root: Path
) -> str | None:
    state_root = _hook_state_dir()
    repo_digest = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:16]
    writers_file = state_root / f"writers_{repo_digest}.json"
    data = _load_json_dict(writers_file)
    fkey = str(touched_file.resolve())
    now = time.time()
    warn: str | None = None
    prev = data.get(fkey)
    if isinstance(prev, dict):
        prev_sid = str(prev.get("session_id", ""))
        prev_ts = prev.get("ts")
        if prev_sid and prev_sid != session_key and isinstance(prev_ts, (int, float)):
            age = int(max(0, now - float(prev_ts)))
            if age <= 120:
                warn = (
                    f"CONCURRENT_SESSION_WARNING ({touched_file.name}): "
                    f"another session wrote this file {age}s ago; re-read before editing."
                )
    data = {
        k: v
        for k, v in data.items()
        if isinstance(v, dict)
        and isinstance(v.get("ts"), (int, float))
        and now - float(v["ts"]) <= 3600
    }
    data[fkey] = {"session_id": session_key, "ts": now}
    _save_json_dict(state_root, writers_file, data)
    return warn


def _run_diff_bound_stop_tests(repo_root: Path, session_key: str) -> str | None:
    try:
        st_proc = _run_git(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            timeout=2.0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if st_proc.returncode != 0 or not st_proc.stdout.strip():
        return None
    matched: list[str] = []
    seen: set[str] = set()
    for ln in st_proc.stdout.splitlines():
        if len(ln) < 4:
            continue
        rel_str = ln[3:].strip().split(" -> ")[-1].strip().strip('"')
        p = Path(rel_str)
        if p.suffix.lower() != ".py":
            continue
        if p.parts and p.parts[0] in {"tests", "test"} and p.name.startswith("test_"):
            cand = (repo_root / p).resolve()
        else:
            cand = (repo_root / "tests" / f"test_{p.stem}.py").resolve()
        if cand.is_file():
            try:
                rel_cand = cand.relative_to(repo_root.resolve()).as_posix()
            except ValueError:
                rel_cand = str(cand)
            if rel_cand not in seen:
                seen.add(rel_cand)
                matched.append(rel_cand)
    if not matched:
        return None
    try:
        df_proc = _run_git(
            ["git", "diff", "HEAD"],
            cwd=repo_root,
            timeout=2.0,
        )
        diff_blob = df_proc.stdout if df_proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        diff_blob = ""
    untracked_parts = []
    for ln in st_proc.stdout.splitlines():
        if ln.startswith("?? "):
            up = repo_root / ln[3:].strip().strip(chr(34))
            if up.is_file() and up.suffix.lower() == ".py":
                untracked_parts.append(
                    up.name + ":" + hashlib.sha256(up.read_bytes()).hexdigest()[:12]
                )
    diff_hash = hashlib.sha256(
        (st_proc.stdout + "\n" + diff_blob + "\n" + "|".join(untracked_parts)).encode("utf-8")
    ).hexdigest()[:16]
    state_root, state_file = _hook_state_file(session_key)
    data = _load_json_dict(state_file)
    if data.get("__stop_tests_passed_hash__") == diff_hash:
        return None
    try:
        t_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *matched],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8.0,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"STOP_ASSOCIATED_TESTS_FAILED ({len(matched)} file(s)): pytest timed out after 8s"
    except OSError as exc:
        return f"STOP_ASSOCIATED_TESTS_FAILED ({len(matched)} file(s)): {exc}"
    if t_proc.returncode != 0:
        tail = (t_proc.stdout or t_proc.stderr or "").strip().splitlines()
        summary = tail[-1][:180] if tail else f"exit {t_proc.returncode}"
        return f"STOP_ASSOCIATED_TESTS_FAILED ({', '.join(matched)}): {summary}"
    data["__stop_tests_passed_hash__"] = diff_hash
    _save_json_dict(state_root, state_file, data)
    return None


