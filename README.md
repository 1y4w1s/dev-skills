# dev-skills

[中文说明 (README.zh-CN.md)](README.zh-CN.md)

**Modular, auto-routed Agent Skills + zero-dependency Python deterministic quality gates (11-domain engineering roadmap; 11 domains active today: PRD, UI/UX Design, System Architecture, Frontend, Backend, Database & Storage, AI/RAG, Security, QA & Testing, DevOps & Release, Docs).**

> **Distribution**: Repo-first — clone or reference `skills/` and `scripts/` directly in your project/agent harness (not packaged as a PyPI library).

## Core Architecture

- **Automatic Task Router (`skills/router/SKILL.md`)**: Loads only the 1–2 active domain skills matching the current task phase (with `docs-*` sub-routing, cross-domain precedence, and conflict escalation) so rules stay sharp and never conflict.
- **Zero-Dependency Deterministic Gates (`scripts/doc_gate.py`, `scripts/ui_gate.py`, `scripts/be_gate.py`, `scripts/db_gate.py`, `scripts/sec_gate.py`, `scripts/test_gate.py`, `scripts/ai_gate.py`, `scripts/rel_gate.py`)**: Parser/lexer/AST-based Python 3.10+ stdlib checks with bilingual rule packs (`locales/zh-CN.json`, `locales/en.json`, 81 declared rules: 74 static invariants + 7 decode-error rules — 12 docs + 13 UI + 7 Python backend + 17 security + 8 storage + 8 testing + 8 AI/RAG + 8 release). All four gates support `--write-baseline <file>`, `--baseline <file>` (occurrence-counted & root-bound), and inline `gate-ignore: <RULE_ID>` suppression. `ui_gate.py` also supports `--doctrine` for static `anti-slop.md` warnings (`html/css/scss/vue` plus `.tsx`/`.jsx` class-token checks; full visual/inline-style review stays in L3c); a clean `ui_gate.py` run is syntax-only, not visual approval, so L3c review remains required. `doc_gate.py` also supports `--profile` (`general`/`prd`/`adr`/`architecture`/`ux`), `--frontmatter-mode`, `--tracked-only`, `--ignore-link-prefix`, affected-doc resolution (`affected`), an executable retry circuit breaker (`record-failure --max-retries 2`, exit `2` when tripped), and a single-writer event-preserving deduplicated failure ledger (`docs/failures.md`).
- **Optional Live DOM Probe (`scripts/ui_runtime_probe.py`)**: 4-state contract (`PASS` / `FAIL` / `SKIPPED_MISSING_RUNTIME` / `ERROR`) inspecting desktop (`1440x900`), half-screen (`820x900`), mobile (`375x812`, `320x568`), `data-non-tabular` opt-out, and `prefers-reduced-motion: reduce` via Playwright; page crashes return `ERROR` (exit `1`), while missing Playwright/Chromium returns `SKIPPED_MISSING_RUNTIME` (meaning L3b did not run and must be disclosed in L3c; exit `3` with `--require-runtime`).
- **Multi-Language Native Linter Aggregator (`scripts/native_lint.py`)**: Detects Python/TS/Go/Rust files and aggregates native linters (`ruff`, `tsc --noEmit`, `go vet`, `cargo clippy`), explicitly reporting `SKIPPED_MISSING_RUNTIME` when a toolchain binary is absent (`--require-runtime` exits `3`).
- **Cross-Stage Contract & Staleness Gate (`scripts/handoff_gate.py`)**: Verifies `PRD -> Arch -> Impl` (`--impl`, `--manifest`) handoff integrity (`CAP-xx`, `BND-xx`, unresolved `OQ-xx` blockers) and SHA256 `stamp` manifest freshness across stages.
- **Unified Delivery Gate & Harness Hook (`scripts/deliver_gate.py`)**: Single `check` / `hook` entry point supporting `--exclude <prefix>` (path-prefix exclusion across `doc_gate`/`ui_gate`/`be_gate`/`sec_gate`), `stop_hook_active`, `Stop` (`decision: block`), and `PreToolUse` (`hookSpecificOutput.permissionDecision: deny`, skipping read-only tools like `Read`/`Glob`/`Grep`); runs `doc_gate` (when `docs/` exists), `ui_gate`, `be_gate`, and `sec_gate` (plus `handoff_gate` with `--prd`/`--arch` and `ui_runtime_probe` with `--require-runtime --html`, plus `scripts/l3b_runner.py` in `--tier full` for optional `semgrep`/`squawk`/`zizmor`/`actionlint`/`hadolint`, SQLite migration replay, and `/readyz` HTTP fault-injection probes).
- **Blind A/B Eval Runner (`evals/run_eval.py`, `evals/tasks.json`)**: 26 held-out tasks across all 11 active domains (`validate`, `prepare --blind`, `grade --require-runtime --out --min-with-skill`) to measure `bare` vs `with_skill` pass rates with strict `UNKNOWN` rejection by default (`grade` exits `1` unless every task passes, or `--min-with-skill` / `--allow-fail` / `--allow-unknown` is set).

## 11-Domain Lifecycle Status (11 / 11 Active)

| Status | Domains |
|---|---|
| **Active (11)** | **1. Product & PRD** (`skills/prd/`) · **2. UI/UX Design** (`skills/ux-design/`) · **3. System Architecture** (`skills/arch/`) · **4. Frontend** (`skills/frontend/`, `scripts/ui_gate.py`, `scripts/ui_runtime_probe.py`, `examples/ui-slop-before\|after/`) · **5. Backend & Concurrency** (`skills/backend/`, `scripts/be_gate.py`) · **6. Database & Storage** (`skills/storage/`, `scripts/db_gate.py`) · **7. AI/RAG** (`skills/ai/`, `scripts/ai_gate.py`, `scripts/rel_gate.py`) · **8. Security & AppSec** (`skills/security/`, `scripts/sec_gate.py`) · **9. QA & Testing** (`skills/testing/`, `scripts/test_gate.py`) · **10. DevOps & Release** (`skills/release/`, `scripts/rel_gate.py`) · **11. Docs & Knowledge Ops** (`skills/docs-*`, `scripts/doc_gate.py`) |
| **Planned (0)** | None |

## Use in Another Project (2 Steps)

1. **Load skills in your AI harness**: Clone this repo and copy/symlink `skills/` into your harness skill directory (e.g., `~/.claude/skills/` or `<your-repo>/.claude/skills/`), pointing your project instructions at `skills/router/SKILL.md`.
2. **Run deterministic gates on your repo**: Copy `scripts/` and `locales/` into your project (or invoke them directly from your local clone: `python /path/to/dev-skills/scripts/doc_gate.py check . --lang zh-CN`). Requires Python 3.10+ only.

## Quickstart

```bash
# Deterministic docs gate (zh-CN and en)
python scripts/doc_gate.py check . --lang zh-CN
python scripts/doc_gate.py self-test
python scripts/doc_gate.py check . --lang en --format json

# Deterministic UI static gate (red on before, green on after)
python scripts/ui_gate.py check examples/ui-slop-before --lang zh-CN
python scripts/ui_gate.py check examples/ui-slop-after --lang zh-CN --doctrine

# Unified delivery gate (excluding intentional negative-control fixtures)
python scripts/deliver_gate.py check . --exclude examples/ui-slop-before
python scripts/ui_gate.py self-test

# Live DOM runtime probe (explicit SKIPPED_MISSING_RUNTIME if Playwright is absent; --require-runtime exits 3)
python scripts/ui_runtime_probe.py examples/ui-slop-after/index.html --format json

# Deterministic Python backend AST gate
python scripts/be_gate.py check scripts --lang zh-CN --strict-unknown
python scripts/be_gate.py self-test

# Multi-language native linter aggregator & cross-stage handoff gate
python scripts/native_lint.py check .
python scripts/handoff_gate.py self-test

# Blind A/B eval suite validation & workspace preparation
python evals/run_eval.py validate
python evals/run_eval.py prepare --out .evals_run1

# Run full unit test suite (zero external dependencies)
python -m unittest discover -s tests -v
```

See [docs/INDEX.md](docs/INDEX.md) for the complete documentation map.
