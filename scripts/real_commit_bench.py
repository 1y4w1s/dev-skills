"""Benchmark deliver_gate across real historical git commits (read-only)."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import deliver_gate  # noqa: E402


def _git_lines(repo: Path, args: list[str]) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return []
    return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]


def _extract_commit_files(repo: Path, sha: str, dst: Path) -> int:
    files = _git_lines(
        repo,
        ["diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "--diff-filter=AM", sha],
    )
    written = 0
    for rel in files[:40]:
        proc = subprocess.run(
            ["git", "-C", str(repo), "show", f"{sha}:{rel}"],
            capture_output=True,
        )
        if proc.returncode != 0:
            continue
        out_fp = (dst / rel).resolve()
        if not out_fp.is_relative_to(dst.resolve()):
            continue
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        out_fp.write_bytes(proc.stdout)
        written += 1
    return written


def _scan_commit_item(task: tuple[int, Path, str, str]) -> tuple[int, int, list[dict[str, Any]]]:
    idx, rpath, sha, profile = task
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        n_files = _extract_commit_files(rpath, sha, tmp_path)
        if n_files == 0:
            return idx, 0, []
        rep = deliver_gate.run_deliver_gate(
            tmp_path,
            profile=profile,
            no_baseline=True,
            allow_skipped_engines=True,
        )
        return idx, n_files, list(rep.get("findings", []))


def run_benchmark(
    repos: list[Path],
    commits_per_repo: int = 100,
    profile: str = "standard",
    anonymize: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    tasks: list[tuple[int, Path, str, str]] = []
    repo_names: dict[int, str] = {}
    for idx, repo in enumerate(repos, start=1):
        rpath = repo.resolve()
        repo_names[idx] = f"repo_{idx}" if anonymize else rpath.name
        for sha in _git_lines(rpath, ["rev-list", "--no-merges", f"-n{commits_per_repo}", "HEAD"]):
            tasks.append((idx, rpath, sha, profile))

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        scanned = list(pool.map(_scan_commit_item, tasks))

    rule_counts: Counter[str] = Counter()
    repo_commits: Counter[int] = Counter()
    repo_files: Counter[int] = Counter()
    repo_rules: dict[int, Counter[str]] = {idx: Counter() for idx in repo_names}
    for idx, n_files, findings in scanned:
        if n_files == 0:
            continue
        repo_commits[idx] += 1
        repo_files[idx] += n_files
        for f in findings:
            rid = str(f.get("rule_id", "UNKNOWN"))
            repo_rules[idx][rid] += 1
            rule_counts[rid] += 1

    per_repo = [
        {
            "repo": repo_names[idx],
            "commits_scanned": repo_commits[idx],
            "files_scanned": repo_files[idx],
            "findings": sum(repo_rules[idx].values()),
            "top_rules": dict(repo_rules[idx].most_common(10)),
        }
        for idx in sorted(repo_names)
    ]

    return {
        "commits_scanned": sum(repo_commits.values()),
        "files_scanned": sum(repo_files.values()),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "total_findings": sum(rule_counts.values()),
        "top_rules": dict(rule_counts.most_common(20)),
        "per_repo": per_repo,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark deliver_gate on real git commits.")
    parser.add_argument("--repo", type=Path, action="append", required=True)
    parser.add_argument("--commits", type=int, default=100)
    parser.add_argument("--profile", choices=["lite", "standard", "strict"], default="standard")
    parser.add_argument("--no-anonymize", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    res = run_benchmark(
        args.repo,
        commits_per_repo=args.commits,
        profile=args.profile,
        anonymize=not args.no_anonymize,
    )
    out = json.dumps(res, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out, encoding="utf-8")
    print(out, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
