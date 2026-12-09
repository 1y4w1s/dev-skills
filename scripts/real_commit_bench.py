"""Benchmark deliver_gate across real historical git commits (read-only)."""

from __future__ import annotations

import argparse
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


def run_benchmark(
    repos: list[Path],
    commits_per_repo: int = 100,
    profile: str = "standard",
    anonymize: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    rule_counts: Counter[str] = Counter()
    total_commits = 0
    total_files = 0
    per_repo: list[dict[str, Any]] = []

    for idx, repo in enumerate(repos, start=1):
        rpath = repo.resolve()
        shas = _git_lines(rpath, ["rev-list", "--no-merges", f"-n{commits_per_repo}", "HEAD"])
        r_commits = 0
        r_files = 0
        r_rules: Counter[str] = Counter()
        r_t0 = time.perf_counter()
        for sha in shas:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                n_files = _extract_commit_files(rpath, sha, tmp_path)
                if n_files == 0:
                    continue
                r_commits += 1
                r_files += n_files
                rep = deliver_gate.run_deliver_gate(
                    tmp_path,
                    profile=profile,
                    no_baseline=True,
                    allow_skipped_engines=True,
                )
                for f in rep.get("findings", []):
                    rid = str(f.get("rule_id", "UNKNOWN"))
                    r_rules[rid] += 1
                    rule_counts[rid] += 1
        total_commits += r_commits
        total_files += r_files
        per_repo.append(
            {
                "repo": f"repo_{idx}" if anonymize else rpath.name,
                "commits_scanned": r_commits,
                "files_scanned": r_files,
                "elapsed_s": round(time.perf_counter() - r_t0, 2),
                "findings": sum(r_rules.values()),
                "top_rules": dict(r_rules.most_common(10)),
            }
        )

    return {
        "commits_scanned": total_commits,
        "files_scanned": total_files,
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
