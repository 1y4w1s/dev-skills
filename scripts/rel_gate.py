from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import gate_common

NL = chr(10)

REL_RULE_IDS = (
    "REL_DOCKER_LATEST_OR_UNTAGGED",
    "REL_DOCKER_SHELL_CMD_ENTRYPOINT",
    "REL_COMPOSE_MUTABLE_IMAGE",
    "REL_K8S_MISSING_READINESS",
    "REL_GHA_SHALLOW_OR_MISSING_TOKEN",
    "REL_CHANGELOG_INVALID_FORMAT",
    "REL_HARDCODED_READY_OK",
    "REL_LOCKFILE_OUT_OF_SYNC",
    "REL_DECODE_ERROR",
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
}

CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx"}
VALID_CHANGELOG_SECTIONS = {
    "Added",
    "Changed",
    "Deprecated",
    "Removed",
    "Fixed",
    "Security",
    "Features",
    "New Features",
    "Bug Fixes",
    "Enhancements",
    "Breaking Changes",
    "Performance",
    "Dependencies",
    "Documentation",
    "Major Changes",
    "Minor Changes",
    "Patch Changes",
    "What's Changed",
    "Changes",
    "Performance Improvements",
    "Security Fixes",
    "Miscellaneous",
    "Code Refactoring",
    "Refactoring",
    "Chores",
    "Build System",
    "Continuous Integration",
    "Tests",
    "Reverts",
    "Styles",
}
_CHANGELOG_SKIP_PARTS = {"playground", "examples", "fixtures", "tests", "test", "__tests__", "docs"}
READY_CHECK_HINTS = re.compile(
    r"\b(db|conn|session|pool|redis|ping|execute|select|check|probe|health|client|503|HTTPException|JSONResponse|raise|await|query|throw|catch)\b",
    re.I,
)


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
        avail = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale {lang!r} not found in {base}. Available: {avail}")
    return json.loads(target.read_text(encoding="utf-8"))


def _is_dockerfile(path: Path) -> bool:
    name = path.name.lower()
    return name == "dockerfile" or name.startswith("dockerfile.") or name.endswith(".dockerfile")


def _is_compose(path: Path) -> bool:
    name = path.name.lower()
    return (
        name.startswith("docker-compose") or name.startswith("compose")
    ) and path.suffix.lower() in {".yml", ".yaml"}


def _is_gha_workflow(path: Path, rel_str: str) -> bool:
    norm = "/" + rel_str.replace("\\", "/").lower()
    return "/.github/workflows/" in norm and path.suffix.lower() in {".yml", ".yaml"}


def _is_scannable(path: Path, rel_str: str) -> bool:
    if _is_dockerfile(path) or _is_compose(path) or _is_gha_workflow(path, rel_str):
        return True
    if path.name.lower() == "changelog.md":
        return True
    if path.suffix.lower() in {".yml", ".yaml"} or path.suffix.lower() in CODE_EXTS:
        return True
    return False


def _iter_docker_instructions(raw: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    buf: list[str] = []
    start_ln = 1
    for idx, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if not buf:
            if not s or s.startswith("#"):
                continue
            start_ln = idx
        if s.endswith("\\"):
            buf.append(s[:-1].strip())
        else:
            buf.append(s)
            out.append((start_ln, " ".join(p for p in buf if p)))
            buf.clear()
    if buf:
        out.append((start_ln, " ".join(p for p in buf if p)))
    return out


def _scan_dockerfile(raw: str, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    stage_aliases: set[str] = set()
    for ln, stmt in _iter_docker_instructions(raw):
        m_from = re.match(
            r"^FROM\s+(?:--\S+\s+)*([^\s]+)(?:\s+AS\s+([A-Za-z0-9._-]+))?", stmt, re.I
        )
        if m_from:
            img = m_from.group(1)
            alias = m_from.group(2)
            if alias:
                stage_aliases.add(alias.lower())
            low = img.lower()
            if low == "scratch" or low in stage_aliases or img.startswith("$"):
                continue
            tail = img.rsplit("/", 1)[-1]
            if tail.lower().endswith(":latest") or (":" not in tail and "@sha256:" not in low):
                findings.append(
                    Finding(
                        "REL_DOCKER_LATEST_OR_UNTAGGED",
                        "error",
                        rel_str,
                        ln,
                        msgs["REL_DOCKER_LATEST_OR_UNTAGGED"],
                        img,
                    )
                )
            continue
        m_cmd = re.match(r"^(CMD|ENTRYPOINT)\s+(.+)$", stmt, re.I)
        if m_cmd:
            rest = m_cmd.group(2).strip()
            if not rest.startswith("["):
                findings.append(
                    Finding(
                        "REL_DOCKER_SHELL_CMD_ENTRYPOINT",
                        "error",
                        rel_str,
                        ln,
                        msgs["REL_DOCKER_SHELL_CMD_ENTRYPOINT"],
                        stmt[:60],
                    )
                )
    return findings


def _scan_compose(raw: str, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    for idx, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^(?:-\s*)?image\s*:\s*['\x22]?([^'\x22#\s]+)['\x22]?", s)
        if not m:
            continue
        img = m.group(1).strip()
        if img.startswith("$") and ":latest" not in img.lower():
            continue
        tail = img.rsplit("/", 1)[-1]
        if tail.lower().endswith(":latest") or (":" not in tail and "@sha256:" not in img.lower()):
            findings.append(
                Finding(
                    "REL_COMPOSE_MUTABLE_IMAGE",
                    "error",
                    rel_str,
                    idx,
                    msgs["REL_COMPOSE_MUTABLE_IMAGE"],
                    img,
                )
            )
    return findings


def _scan_k8s(raw: str, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    lines = raw.splitlines()
    docs: list[tuple[int, list[str]]] = []
    cur_start = 1
    cur: list[str] = []
    for idx, line in enumerate(lines, 1):
        if line.strip() == "---":
            if cur:
                docs.append((cur_start, cur))
            cur_start = idx + 1
            cur = []
        else:
            cur.append(line)
    if cur:
        docs.append((cur_start, cur))
    for start_ln, doc_lines in docs:
        doc = NL.join(doc_lines)
        m_kind = re.search(
            r"^\s*kind\s*:\s*(Deployment|StatefulSet|DaemonSet|Rollout)\b", doc, re.M
        )
        if m_kind and "containers:" in doc:
            c_idx = doc.find("containers:")
            c_part = doc[c_idx:]
            blocks = re.split(r"(?m)^\s*-\s+name\s*:", c_part)[1:]
            if blocks:
                for b_idx, blk in enumerate(blocks):
                    if "readinessProbe:" not in blk:
                        kind_ln = start_ln + doc[: m_kind.start()].count(NL)
                        findings.append(
                            Finding(
                                "REL_K8S_MISSING_READINESS",
                                "error",
                                rel_str,
                                kind_ln,
                                msgs["REL_K8S_MISSING_READINESS"],
                                f"{m_kind.group(1)} container#{b_idx + 1}",
                            )
                        )
                        break
            elif "readinessProbe:" not in doc:
                kind_ln = start_ln + doc[: m_kind.start()].count(NL)
                findings.append(
                    Finding(
                        "REL_K8S_MISSING_READINESS",
                        "error",
                        rel_str,
                        kind_ln,
                        msgs["REL_K8S_MISSING_READINESS"],
                        m_kind.group(1),
                    )
                )
    return findings


def _extract_gha_working_dirs(raw: str) -> list[tuple[int, str, str | None]]:
    lines = raw.splitlines()
    step_wds: dict[int, str | None] = {}

    def _clean_wd(val: str) -> str | None:
        v = val.strip()
        if "#" in v:
            v = v.split("#", 1)[0].strip()
        v = v.strip("'\"")
        if not v or "${{" in v:
            return None
        v = v.replace("\\", "/")
        while v.startswith("./"):
            v = v[2:]
        return v.strip("/") or None

    i = 0
    while i < len(lines):
        m_step = re.match(r"^(\s*)-\s+(?:\S|$)", lines[i])
        if m_step:
            s_ind = len(m_step.group(1))
            found_wd: str | None = None
            j = i
            while j < len(lines):
                raw_j = lines[j]
                if j > i:
                    stripped_j = raw_j.strip()
                    if stripped_j and not stripped_j.startswith("#"):
                        ind_j = len(raw_j) - len(raw_j.lstrip())
                        if ind_j < s_ind or (
                            ind_j == s_ind and re.match(r"^\s*-\s+", raw_j)
                        ):
                            break
                m_wd = re.match(r"^\s*(?:-\s+)?working-directory\s*:\s*(.+)$", raw_j)
                if m_wd:
                    found_wd = _clean_wd(m_wd.group(1))
                j += 1
            for k in range(i, j):
                step_wds[k] = found_wd
            i = j
        else:
            i += 1

    results: list[tuple[int, str, str | None]] = []
    in_jobs = False
    jobs_indent = -1
    job_indent: int | None = None
    job_wd: str | None = None
    in_job_defaults = False
    defaults_indent = -1
    in_job_defaults_run = False
    defaults_run_indent = -1

    for idx, ln in enumerate(lines, 1):
        stripped = ln.strip()
        if stripped and not stripped.startswith("#"):
            indent = len(ln) - len(ln.lstrip())
            if re.match(r"^jobs\s*:", stripped) and indent == 0:
                in_jobs = True
                jobs_indent = indent
                job_indent = None
                job_wd = None
                in_job_defaults = False
                in_job_defaults_run = False
            elif in_jobs:
                if indent <= jobs_indent and not stripped.startswith("-"):
                    in_jobs = False
                    job_indent = None
                    job_wd = None
                elif job_indent is None or (
                    indent == job_indent and not stripped.startswith("-") and ":" in stripped
                ):
                    job_indent = indent
                    job_wd = None
                    in_job_defaults = False
                    in_job_defaults_run = False
                elif job_indent is not None and indent > job_indent:
                    if in_job_defaults_run:
                        if indent <= defaults_run_indent:
                            in_job_defaults_run = False
                        else:
                            m_wd = re.match(r"^working-directory\s*:\s*(.+)$", stripped)
                            if m_wd:
                                job_wd = _clean_wd(m_wd.group(1))
                    if in_job_defaults and not in_job_defaults_run:
                        if indent <= defaults_indent:
                            in_job_defaults = False
                        elif re.match(r"^run\s*:", stripped):
                            in_job_defaults_run = True
                            defaults_run_indent = indent
                    if (
                        not in_job_defaults
                        and indent > job_indent
                        and re.match(r"^defaults\s*:", stripped)
                    ):
                        in_job_defaults = True
                        defaults_indent = indent
                        in_job_defaults_run = False
        eff_wd = step_wds.get(idx - 1) or job_wd
        results.append((idx, ln, eff_wd))
    return results


def _scan_gha(
    raw: str, rel_str: str, msgs: dict[str, str], repo_root: Path | None = None
) -> list[Finding]:
    findings: list[Finding] = []
    if repo_root is not None and repo_root.is_dir():
        for idx, ln, eff_wd in _extract_gha_working_dirs(raw):
            if ln.lstrip().startswith("#"):
                continue
            work_dir = (repo_root / eff_wd) if eff_wd else repo_root
            m_pfx = re.search(r"\bnpm\s+--prefix\s+([^\s]+)\s+ci\b", ln)
            m_cd = re.search(r"\bcd\s+([^\s;&|]+)\s*&&[^\n]*\bnpm\s+ci\b", ln)
            npm_dir = work_dir
            if m_pfx:
                npm_dir = work_dir / m_pfx.group(1).strip("'\"")
            elif m_cd:
                npm_dir = work_dir / m_cd.group(1).strip("'\"")
            has_npm_lock = (
                (npm_dir / "package-lock.json").is_file()
                or (npm_dir / "npm-shrinkwrap.json").is_file()
            )
            if re.search(r"\bnpm\s+ci\b", ln) and not has_npm_lock:
                findings.append(
                    Finding(
                        "REL_LOCKFILE_OUT_OF_SYNC",
                        "error",
                        rel_str,
                        idx,
                        msgs.get(
                            "REL_LOCKFILE_OUT_OF_SYNC",
                            "Missing package-lock.json for npm ci",
                        ),
                        "npm ci without package-lock.json or npm-shrinkwrap.json",
                    )
                )
            if (
                re.search(r"\buv\s+sync\b[^\n]*--frozen\b", ln)
                and not (work_dir / "uv.lock").is_file()
            ):
                findings.append(
                    Finding(
                        "REL_LOCKFILE_OUT_OF_SYNC",
                        "error",
                        rel_str,
                        idx,
                        msgs.get(
                            "REL_LOCKFILE_OUT_OF_SYNC",
                            "Missing uv.lock for uv sync --frozen",
                        ),
                        "uv sync --frozen without uv.lock",
                    )
                )
    is_release_wf = bool(
        re.search(r"^\s*(?:tags|release)\s*:", raw, re.M)
        or re.search(
            r"(?:git\s+describe|goreleaser|semantic-release|gh\s+release\s+create|cosign\s+sign)",
            raw,
        )
    )
    if not is_release_wf:
        return findings
    for m_co in re.finditer(r"uses:\s*actions/checkout@[^\n]+", raw):
        tail = raw[m_co.end() :]
        m_next = re.search(r"(?m)^\s*-\s+(?:uses|run|name)\s*:", tail)
        step_blk = tail[: m_next.start()] if m_next else tail
        if not re.search(r"fetch-depth\s*:\s*[\x27\x22]?0[\x27\x22]?", step_blk):
            ln = 1 + raw[: m_co.start()].count(NL)
            findings.append(
                Finding(
                    "REL_GHA_SHALLOW_OR_MISSING_TOKEN",
                    "error",
                    rel_str,
                    ln,
                    msgs["REL_GHA_SHALLOW_OR_MISSING_TOKEN"],
                    "actions/checkout missing fetch-depth: 0 in release workflow",
                )
            )
    m_pub = re.search(r"(?:cosign\s+sign|gh\s+release\s+create)", raw)
    if m_pub and not re.search(
        r"permissions\s*:[\s\S]{0,200}?(?:id-token|contents)\s*:\s*write", raw
    ):
        ln = 1 + raw[: m_pub.start()].count(NL)
        findings.append(
            Finding(
                "REL_GHA_SHALLOW_OR_MISSING_TOKEN",
                "error",
                rel_str,
                ln,
                msgs["REL_GHA_SHALLOW_OR_MISSING_TOKEN"],
                "missing id-token: write or contents: write permission",
            )
        )
    return findings


def _scan_changelog(raw: str, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    has_ver = False
    seen_secs: set[str] = set()
    valid_secs = {s.lower() for s in VALID_CHANGELOG_SECTIONS}
    for idx, line in enumerate(raw.splitlines(), 1):
        if re.match(r"^#{1,2}\s+\\?\[", line) or re.match(r"^#{1,2}\s+\d+\.\d+\.\d+\b", line):
            has_ver = True
            seen_secs.clear()
            if re.match(r"^##\s+\[v\d", line, re.I):
                findings.append(
                    Finding(
                        "REL_CHANGELOG_INVALID_FORMAT",
                        "error",
                        rel_str,
                        idx,
                        msgs["REL_CHANGELOG_INVALID_FORMAT"],
                        line.strip()[:60],
                    )
                )
            continue
        m_sec = re.match(r"^###\s+(.+?)\s*$", line)
        if m_sec and has_ver:
            sec = m_sec.group(1)
            sec_key = re.sub(r"^[^\w\s]+\s*", "", sec).strip().lower()
            if sec_key not in valid_secs or sec_key in seen_secs:
                findings.append(
                    Finding(
                        "REL_CHANGELOG_INVALID_FORMAT",
                        "error",
                        rel_str,
                        idx,
                        msgs["REL_CHANGELOG_INVALID_FORMAT"],
                        sec,
                    )
                )
            seen_secs.add(sec_key)
    if not has_ver:
        findings.append(
            Finding(
                "REL_CHANGELOG_INVALID_FORMAT",
                "error",
                rel_str,
                1,
                msgs["REL_CHANGELOG_INVALID_FORMAT"],
                "missing Keep a Changelog version heading",
            )
        )
    return findings


def _is_ready_decorator(dec: ast.AST) -> bool:
    if isinstance(dec, ast.Call):
        for arg in dec.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if arg.value.rstrip("/") in {"/ready", "/readyz"}:
                    return True
    return False


def _scan_py(raw: str, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    tree = gate_common.parse_python_ast(raw, filename=rel_str)
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(_is_ready_decorator(d) for d in node.decorator_list):
                body_src = ast.unparse(ast.Module(body=node.body, type_ignores=[]))
                if not READY_CHECK_HINTS.search(body_src):
                    findings.append(
                        Finding(
                            "REL_HARDCODED_READY_OK",
                            "error",
                            rel_str,
                            node.lineno,
                            msgs["REL_HARDCODED_READY_OK"],
                            node.name,
                        )
                    )
    return findings


def _scan_js(raw: str, rel_str: str, msgs: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    pat = re.compile(
        r"\.(?:get|all|use)\s*\(\s*['\x22`]/readyz?['\x22`]\s*,\s*(?:async\s*)?\([^)]*\)\s*=>\s*\{([^}]{1,300})\}"
    )
    for m in pat.finditer(raw):
        if not READY_CHECK_HINTS.search(m.group(1)):
            ln = 1 + raw[: m.start()].count(NL)
            findings.append(
                Finding(
                    "REL_HARDCODED_READY_OK",
                    "error",
                    rel_str,
                    ln,
                    msgs["REL_HARDCODED_READY_OK"],
                    "/readyz",
                )
            )
    return findings


def _norm_rel_prefix(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.strip("/")


def _collect_files(
    target: Path, exclude_paths: list[str] | tuple[str, ...] = ()
) -> list[tuple[Path, Path]]:
    excludes = [_norm_rel_prefix(p) for p in exclude_paths if p and p.strip()]
    if target.is_file():
        return [(target, Path(target.name))] if _is_scannable(target, target.name) else []
    files: list[tuple[Path, Path]] = []
    for p in gate_common.walk_files_pruned(target, SKIP_DIRS):
        if not p.is_file():
            continue
        rel = p.relative_to(target)
        rel_str = rel.as_posix()
        if not _is_scannable(p, rel_str):
            continue
        norm = _norm_rel_prefix(rel_str)
        if any(norm == pref or norm.startswith(pref + "/") for pref in excludes):
            continue
        files.append((p, rel))
    return files


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    baseline_path: Path | None = None,
    no_suppress: bool = False,
) -> GateReport:
    target = target.resolve()
    locale = load_locale(lang, locales_dir=locales_dir)
    messages: dict[str, str] = locale["messages"]
    if not target.exists():
        return GateReport(
            status="ERROR",
            passed=False,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem("REL_TARGET_NOT_FOUND", target.as_posix(), 0, "target not found")
            ],
        )
    files = _collect_files(target, exclude_paths=exclude_paths)
    if not files:
        return GateReport(
            status="UNKNOWN",
            passed=None,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem(
                    "REL_NO_SCANNED_FILES",
                    target.as_posix(),
                    0,
                    "no scannable release/infra files found",
                )
            ],
        )
    all_findings: list[Finding] = []
    all_unknowns: list[UnknownItem] = []
    for fp, rel in files:
        rel_str = rel.as_posix()
        try:
            raw = fp.read_text(encoding="utf-8-sig")
            if _is_dockerfile(fp):
                all_findings.extend(_scan_dockerfile(raw, rel_str, messages))
            elif _is_compose(fp):
                all_findings.extend(_scan_compose(raw, rel_str, messages))
            elif _is_gha_workflow(fp, rel_str):
                all_findings.extend(
                    _scan_gha(
                        raw, rel_str, messages,
                        repo_root=(target if target.is_dir() else None),
                    )
                )
            elif fp.name.lower() == "changelog.md":
                if not ({p.lower() for p in fp.parts} & _CHANGELOG_SKIP_PARTS):
                    all_findings.extend(_scan_changelog(raw, rel_str, messages))
            elif fp.suffix.lower() in {".yml", ".yaml"}:
                all_findings.extend(_scan_k8s(raw, rel_str, messages))
            elif fp.suffix.lower() == ".py":
                all_findings.extend(_scan_py(raw, rel_str, messages))
            elif fp.suffix.lower() in CODE_EXTS:
                all_findings.extend(_scan_js(raw, rel_str, messages))
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            all_unknowns.append(
                UnknownItem(
                    "REL_DECODE_ERROR",
                    rel_str,
                    getattr(exc, "lineno", 1) or 1,
                    messages.get("REL_DECODE_ERROR", str(exc)[:120]),
                )
            )
    all_findings, _ = gate_common.filter_suppressed_findings(
        all_findings, target, is_single_file=target.is_file(), no_suppress=no_suppress
    )
    if baseline_path is not None:
        all_findings, _ = gate_common.filter_baseline(
            all_findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    all_findings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    all_unknowns.sort(key=lambda x: (x.file, x.line, x.code))
    status = "FAIL" if all_findings else ("UNKNOWN" if all_unknowns else "PASS")
    return GateReport(
        status=status,
        passed=(True if status == "PASS" else (None if status == "UNKNOWN" else False)),
        scanned_files=len(files),
        findings=all_findings,
        unknowns=all_unknowns,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rel_gate", description="Zero-dependency static gate for DevOps & Release invariants."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser(
        "check", help="Scan Docker/Compose/K8s/GHA/CHANGELOG/probes for release invariants."
    )
    chk.add_argument("target", nargs="?", default=".")
    chk.add_argument("--lang", default="zh-CN")
    chk.add_argument("--strict-unknown", action="store_true")
    chk.add_argument("--format", choices=["text", "json"], default="text")
    chk.add_argument("--exclude", action="append", default=[])
    chk.add_argument("--no-suppress", action="store_true")
    chk.add_argument("--baseline", type=Path, default=None)
    chk.add_argument("--write-baseline", type=Path, default=None)
    sub.add_parser("self-test", help="Run embedded negative/positive self-tests.")
    return parser


def run_self_test(lang: str = "zh-CN") -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bad = base / "Dockerfile"
        bad.write_text("FROM python:latest" + NL + "CMD python app.py" + NL, encoding="utf-8")
        good = base / "clean.Dockerfile"
        good.write_text(
            "FROM python:3.12-slim AS builder"
            + NL
            + "FROM scratch"
            + NL
            + "CMD ["
            + chr(34)
            + "/app"
            + chr(34)
            + "]"
            + NL,
            encoding="utf-8",
        )
        ok = (
            check_path_report(bad, lang=lang).status == "FAIL"
            and check_path_report(good, lang=lang).status == "PASS"
        )
        print("[PASS] rel_gate self-test OK" if ok else "[FAIL] rel_gate self-test failed")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.command == "self-test":
        return run_self_test()
    if args.command == "check":
        try:
            report = check_path_report(
                Path(args.target),
                lang=args.lang,
                exclude_paths=args.exclude,
                baseline_path=args.baseline,
                no_suppress=args.no_suppress,
            )
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        if args.write_baseline is not None:
            if report.status == "ERROR":
                for u in report.unknowns:
                    print(f"[ERROR] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
                return 2
            if report.status == "UNKNOWN":
                for u in report.unknowns:
                    print(f"[UNKNOWN] {u.code} {u.file}:{u.line} - {u.detail}", file=sys.stderr)
                return 1
            written = gate_common.write_baseline(
                args.write_baseline, report.findings, root_id=Path(args.target).resolve().name
            )
            print(f"[PASS] wrote {written} baseline finding(s) to {args.write_baseline}")
            return 0
        eff_pass = False if (report.status == "UNKNOWN" and args.strict_unknown) else report.passed
        payload = {
            "status": report.status,
            "passed": eff_pass,
            "scanned_files": report.scanned_files,
            "count": len(report.findings),
            "unknown_count": len(report.unknowns),
            "findings": [asdict(f) for f in report.findings],
            "unknowns": [asdict(u) for u in report.unknowns],
        }
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            if report.status == "PASS":
                print(f"[PASS] rel gate clean ({args.lang}, {report.scanned_files} file(s))")
            else:
                for f in report.findings:
                    print(f"[FAIL] {f.rule_id} {f.file}:{f.line} - {f.message} ({f.detail})")
                for u in report.unknowns:
                    tag = "ERROR" if report.status == "ERROR" else "UNKNOWN"
                    print(f"[{tag}] {u.code} {u.file}:{u.line} - {u.detail}")
                if report.findings:
                    print(f"Total findings: {len(report.findings)}")
        if report.status == "ERROR":
            return 2
        if report.status == "FAIL" or (report.status == "UNKNOWN" and args.strict_unknown):
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
