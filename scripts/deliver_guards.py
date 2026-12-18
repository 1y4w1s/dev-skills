from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent


def _ensure_gate(name: str) -> Any:
    import deliver_gate

    return deliver_gate._ensure_gate(name)


def _run_auto_target_regressions(
    root: Path,
    changed_rel_files: list[str],
    *,
    require_runtime: bool,
    checked: list[str],
    failures: list[str],
    switch_phase: Any = None,
) -> None:
    gate_changed = any(
        r.startswith("scripts/") and r.endswith("_gate.py") for r in changed_rel_files
    )
    eval_script = root / "scripts" / "eval_corpus.py"
    if gate_changed and eval_script.is_file():
        if switch_phase is not None:
            switch_phase("auto_eval_corpus_gt")
        checked.append("auto_eval_corpus_gt")
        try:
            proc = subprocess.run(
                [sys.executable, str(eval_script), "--mode", "ground-truth", "--json"],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,
            )
            data = json.loads(proc.stdout) if proc.stdout.strip() else {}
            gt = data.get("ground_truth", {}) if isinstance(data, dict) else {}
            passes_floor = bool(gt.get("passes_precision_floor"))
            fp = int(gt.get("fp", 0))
            fn = int(gt.get("fn", 0))
            if proc.returncode != 0 or not passes_floor or fp > 0 or fn > 0:
                failures.append(
                    f"auto_eval_corpus_gt: rc={proc.returncode} fp={fp} fn={fn} "
                    f"passes_floor={passes_floor}"
                )
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            failures.append(f"auto_eval_corpus_gt: ERROR ({exc})")

    if require_runtime:
        return
    html_targets: list[Path] = []
    seen_html: set[Path] = set()
    for rel in changed_rel_files:
        if (
            rel.startswith("examples/")
            and rel.endswith((".html", ".htm"))
            and "ui-slop-before" not in rel
        ):
            hp = (root / rel).resolve()
            if hp.is_file() and hp not in seen_html:
                seen_html.add(hp)
                html_targets.append(hp)
    if "scripts/ui_runtime_probe.py" in changed_rel_files and not html_targets:
        for hp in sorted((root / "examples").glob("tier3-*/index.html")):
            rp = hp.resolve()
            if rp.is_file() and rp not in seen_html:
                seen_html.add(rp)
                html_targets.append(rp)
    if not html_targets:
        return
    if switch_phase is not None:
        switch_phase("auto_ui_runtime_probe")
    checked.append("auto_ui_runtime_probe")
    ui_runtime_probe = _ensure_gate("ui_runtime_probe")
    for hp in html_targets:
        try:
            rel_lbl = hp.relative_to(root).as_posix()
        except ValueError:
            rel_lbl = hp.name
        try:
            pr = ui_runtime_probe.probe_target(
                str(hp), require_runtime=False, interact=True, stress=True
            )
        except OSError as exc:
            failures.append(f"auto_ui_runtime_probe({rel_lbl}): ERROR ({exc})")
            continue
        status = pr.get("status")
        if status == "SKIPPED_MISSING_RUNTIME":
            continue
        if not pr.get("passed"):
            failures.append(f"auto_ui_runtime_probe({rel_lbl}): {status}")


_VIBECHECK_RULE_ALIASES: dict[str, frozenset[str]] = {
    "VC_ENV_NOT_IGNORED": frozenset({"SEC_AGENT_CONFIG_LEAK"}),
    "VC_CREDENTIAL_FILE_NOT_IGNORED": frozenset({"SEC_AGENT_CONFIG_LEAK"}),
    "VC_CLIENT_SECRET_EXPOSURE": frozenset({"SEC_CLIENT_BUNDLE_SECRET", "SEC_SECRET_LITERAL"}),
    "VC_UNSAFE_YAML_LOAD": frozenset({"SEC_APP_UNSAFE_DESER_OR_EVAL"}),
    "VC_WILDCARD_CORS_CREDENTIALS": frozenset({"SEC_APP_CRYPTO_JWT_CORS"}),
    "VC_GHA_BROAD_PERMISSIONS": frozenset({"SEC_GHA_BROAD_PERMISSIONS"}),
    "VC_UNSAFE_RLS": frozenset({"DB_UNSAFE_RLS_OR_DROP_ALL"}),
    "VC_DB_PROD_TRAP": frozenset({"DB_GLOBAL_IDEMPOTENCY_KEY", "DB_NULLABLE_UNIQUE"}),
    "VC_ERROR_LEAK": frozenset({"BE_RAW_ERROR_LEAK"}),
    "VC_DEPLOY_BLINDSPOT": frozenset(
        {"SEC_DOCKER_COPY_NO_IGNORE", "BE_PROD_LOCALHOST_OR_LOOPBACK"}
    ),
}


def _norm_rel_finding_path(raw_path: str, root: Path) -> str:
    norm = str(raw_path or "").replace("\\", "/").strip()
    if norm.startswith("./"):
        norm = norm[2:]
    if not norm:
        return ""
    try:
        p = Path(norm)
        if p.is_absolute():
            return p.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        pass
    return norm


def _resolve_vibecheck_cmd() -> list[str] | None:
    import shutil

    exe = shutil.which("vibecheck")
    if exe:
        return [exe]
    sibling_src = SCRIPTS_DIR.parent.parent / "vibecheck" / "src"
    if (sibling_src / "vibecheck" / "cli.py").is_file():
        runner_code = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from vibecheck.cli import main; raise SystemExit(main(sys.argv[2:]))"
        )
        return [
            sys.executable,
            "-c",
            runner_code,
            str(sibling_src),
        ]
    return None


def _run_vibecheck_preflight(
    root: Path,
    *,
    profile: str = "fast",
    changed_only: bool = False,
    diff_base: str | None = None,
) -> dict[str, Any] | None:
    base_cmd = _resolve_vibecheck_cmd()
    if not base_cmd:
        return {"_error": "vibecheck CLI not found"}
    vc_profile = "strict" if profile == "strict" else "fast"
    cmd = [*base_cmd, str(root), "--format", "json", "--no-html", "--profile", vc_profile]
    base_spec = (diff_base or "").strip()
    if base_spec:
        cmd.extend(["--base", base_spec])
    elif changed_only:
        cmd.append("--changed")
    run_cwd = root.parent if root.is_file() else root
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(run_cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"_error": f"vibecheck execution failed: {exc}"}
    if not proc.stdout.strip():
        err_tail = (proc.stderr or "").strip()[:200]
        suffix = f": {err_tail}" if err_tail else ""
        return {"_error": f"vibecheck produced no JSON output (exit {proc.returncode}{suffix})"}
    try:
        parsed = json.loads(proc.stdout)
        if not isinstance(parsed, dict):
            return {"_error": "vibecheck returned non-object JSON"}
        return parsed
    except ValueError as exc:
        return {"_error": f"vibecheck invalid JSON: {exc}"}


_CI_LINT_CMD_RE = re.compile(
    r'^(?:'
    r'(?:python(?:3)?\s+-m\s+)?ruff\s+(?:check|format\s+--check)\b'
    r'|(?:python(?:3)?\s+-m\s+)?mypy\b'
    r'|(?:npx\s+)?(?:eslint|tsc\s+--noEmit)\b'
    r'|(?:npm|pnpm)\s+(?:--prefix\s+\S+\s+)?run\s+(?:check|lint|typecheck)(?::\S+)?\b'
    r'|cargo\s+(?:check|clippy)\b'
    r'|bash\s+-n\b'
    r')'
)


def _detect_ci_lint_commands(root: Path) -> list[dict[str, str]]:
    wf_dir = root / '.github' / 'workflows'
    if not wf_dir.is_dir():
        return []
    guards: list[dict[str, str]] = []
    seen: set[str] = set()
    for wf in sorted(wf_dir.iterdir()):
        if wf.suffix.lower() not in {'.yml', '.yaml'} or not wf.is_file():
            continue
        try:
            wf_text = wf.read_text(encoding='utf-8-sig', errors='replace')
        except OSError:
            continue
        cmds: list[str] = []
        for raw in wf_text.splitlines():
            m = re.match(r'^\s*(?:-\s*)?run\s*:\s*(.+?)\s*$', raw)
            if not m:
                continue
            cmd = m.group(1).strip()
            if not cmd or cmd in {'|', '>', '|-', '>-'}:
                continue
            if len(cmd) >= 2 and cmd[0] == cmd[-1] and cmd[0] in ('"', "'"):
                cmd = cmd[1:-1].strip()
            if any(tok in cmd for tok in ('${{', '$', '&&', '||', ';', '|', '>', '<', '`')):
                continue
            is_py_gate = bool(
                re.match(r'^python(?:3)?\s+\S+\.py\b', cmd)
                and any(flag in cmd.split() for flag in ('--doctor', '--ci'))
            )
            if not (_CI_LINT_CMD_RE.match(cmd) or is_py_gate):
                continue
            if cmd not in seen:
                seen.add(cmd)
                cmds.append(cmd)
        for idx, cmd in enumerate(cmds, start=1):
            g_name = f'ci-lint:{wf.stem}' if len(cmds) == 1 else f'ci-lint:{wf.stem}:{idx}'
            guards.append({'name': g_name, 'command': cmd})
    return guards


def _run_ci_lint_guards(
    root: Path, guards: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    import importlib.util
    import shlex
    import shutil

    results: list[dict[str, Any]] = []
    warnings: list[str] = []
    for entry in guards:
        cmd = str(entry.get('command') or '').strip()
        name = str(entry.get('name') or 'ci-lint')
        if not cmd:
            continue
        try:
            argv = shlex.split(cmd)
        except ValueError:
            continue
        if not argv:
            continue
        bin_name = argv[0]
        if bin_name in {'python', 'python3'}:
            argv[0] = sys.executable
        else:
            resolved = shutil.which(bin_name)
            if resolved:
                argv[0] = resolved
            elif bin_name == 'ruff' and importlib.util.find_spec('ruff') is not None:
                argv = [sys.executable, '-m', 'ruff', *argv[1:]]
            else:
                warnings.append(f'ci-lint skipped: {cmd} ({bin_name} not found)')
                continue
        try:
            proc = subprocess.run(
                argv,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            results.append(
                {
                    'name': name,
                    'command': cmd,
                    'passed': proc.returncode == 0,
                    'exit_code': proc.returncode,
                    'output_tail': (proc.stdout + '\n' + proc.stderr).strip()[-400:],
                }
            )
        except (OSError, subprocess.SubprocessError) as exc:
            warnings.append(f'ci-lint skipped: {cmd} ({exc})')
    return results, warnings


def _run_configured_project_guards(
    root: Path, repo_cfg: dict[str, Any]
) -> list[dict[str, Any]]:
    import shlex
    import shutil

    raw_guards = repo_cfg.get("project_guards")
    if not isinstance(raw_guards, list):
        return []
    results: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_guards, start=1):
        if isinstance(entry, str) and entry.strip():
            name, cmd = f"guard-{idx}", entry.strip()
            argv = shlex.split(cmd)
        elif isinstance(entry, dict) and isinstance(entry.get("command"), (str, list)):
            raw_cmd = entry["command"]
            if isinstance(raw_cmd, list):
                argv = [str(x) for x in raw_cmd if str(x).strip()]
                cmd = " ".join(argv)
            else:
                cmd = raw_cmd.strip()
                argv = shlex.split(cmd)
            if not argv:
                continue
            name = str(entry.get("name") or f"guard-{idx}")
        else:
            continue
        if not argv:
            continue
        resolved = shutil.which(argv[0])
        if resolved:
            argv[0] = resolved
        try:
            proc = subprocess.run(
                argv,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            results.append(
                {
                    "name": name,
                    "command": cmd,
                    "passed": proc.returncode == 0,
                    "exit_code": proc.returncode,
                    "output_tail": (proc.stdout + "\n" + proc.stderr).strip()[-400:],
                }
            )
        except (OSError, subprocess.SubprocessError) as exc:
            results.append(
                {
                    "name": name,
                    "command": cmd,
                    "passed": False,
                    "exit_code": 1,
                    "output_tail": str(exc),
                }
            )
    return results


