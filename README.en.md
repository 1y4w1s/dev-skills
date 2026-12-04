# dev-skills

[中文主页 (README.md)](README.md)

**Hourglass-shaped Agent Skills & zero-dependency Python quality gates** — pairing an anti-laziness upper funnel (`systematic-debugging`, `change-impact`) and 11 modular SDLC domains with deterministic AST/runtime verification and `<0.3s` host hooks.

> **External OSS Benchmarks ([report](docs/research/external-benchmark-v05.md))**: `fastapi/full-stack-fastapi-template` (737 files in **1.43s**, 0 FPs on `be_gate`/`contract_gate`/`db_gate`), `gin-gonic/gin` (99 Go files, **0 FPs**), `serde-rs/json` (72 Rust files in **0.12s**, skips `build.rs`/`#[cfg(test)]`).
>
> **Blind A/B Impact**: On a 26-task (52-arm) blind A/B eval, `with_skill` lifted pass rates from **46.2% -> 96.2%** static (**92.3%** with live Playwright DOM checks; subtle traps **0% -> 100%**). On a 9,550-file brownfield repo, `deliver_gate.py hook` runs in **0.27s–0.29s**.

---

## Architecture: The Hourglass Funnel

```text
User Request
   │
   ▼  Upper Funnel (Cross-Cutting Triage)
   ├─ systematic-debugging  ──► 2-failure PostToolUse stop-loss + root-cause protocol
   └─ change-impact         ──► PreToolUse high-blast hint + caller scan + domain fan-in
   │
   ▼  Middle Domain Tree (11 Active Domains · Lazy-Loaded References)
   ├─ prd · ux-design · arch · frontend · backend · storage
   └─ ai · security · testing · release · docs-{init,orchestrator,worker,reviewer,audit}
   │
   ▼  Lower Verification Funnel (deliver_gate.py)
   ├─ Tier 0: 9 zero-dep Python AST/lexer gates (104 declared rules in locales/: 13 docs + 14 UI + 17 Python backend + 21 security + 9 storage + 9 testing + 8 AI/RAG + 9 release + 4 contract)
   ├─ Tier 1: l3b_runner.py (semgrep, squawk, zizmor, actionlint, hadolint, tsc, golangci-lint, cargo clippy)
   └─ Tier 2: Playwright DOM probe (4 viewports) · SQLite migration replay · /readyz HTTP probe
```

---

## Quickstart (2 Minutes)

Requires **Python 3.10+** (zero mandatory third-party packages for core gates).

### 0. 30-Second Zero-Config Trial on Your Repo (Diff-Only)

```bash
# Run without cloning; only flags findings on lines changed relative to origin/main
uvx --from git+https://github.com/1y4w1s/dev-skills dev-skills-gate check . --diff-base origin/main --profile standard
```

Or add the composite GitHub Action to your PR workflow (emits SARIF 2.1.0):

```yaml
- uses: 1y4w1s/dev-skills@main
  with:
    diff-base: origin/${{ github.base_ref }}
    profile: standard
```

### 1. Sync Skills to Your Agent Host (with Pre-Audit)

`scripts/install_skills.py` runs `sec_gate.py` (`SEC_SKILL_INJECTION_OR_EXFIL`) before syncing to Claude Code, Codex, or Cursor:

```bash
python scripts/install_skills.py --host claude --dry-run
python scripts/install_skills.py --host claude   # or codex | cursor | --dest <dir>
```

### 2. Run Unified Quality Gates

```bash
# Fast static sweep (default --tier fast: Tier 0 static gates only)
python scripts/deliver_gate.py check . --exclude examples/ui-slop-before --exclude tests --tier fast

# Full sweep (adds Tier 1 external engines + SQLite replay, fail-closed by default; pass --allow-skipped-engines to permit PARTIAL_PASS when optional binaries are absent)
python scripts/deliver_gate.py check . --exclude examples/ui-slop-before --exclude tests --tier full

# Live Playwright DOM probe (returns explicit SKIPPED_MISSING_RUNTIME if Playwright is absent)
python scripts/ui_runtime_probe.py examples/ui-slop-after/index.html --format json

# Multi-language native linters (ruff / tsc / go vet / cargo clippy)
python scripts/native_lint.py check .
```

### 3. Validate Evals & Tests (35 held-out tasks)

```bash
python evals/run_eval.py validate
python evals/run_eval.py smoke
pytest -q
```

---

## Coverage Matrix (2 Upper-Funnel + 11 / 11 Active Lifecycle Domains)

- **Active (11)**: **1. Product & PRD** · **2. UI/UX Design** · **3. System Architecture** · **4. Frontend** · **5. Backend** · **6. Database & Storage** · **7. AI/RAG** · **8. Security** · **9. QA & Testing** · **10. DevOps & Release** · **11. Docs & Knowledge Ops**
- **Planned (0)**: None

| Layer / Domain | Skill Entry | Deterministic Gate / Probe |
|---|---|---|
| **Upper · Debugging** | `skills/systematic-debugging/` | `deliver_gate.py hook` (`STOP_LOSS_TRIGGERED` on 2+ consecutive failures) |
| **Upper · Blast Radius** | `skills/change-impact/` | `deliver_gate.py hook` (`CHANGE_IMPACT_HINT` on high-blast paths) |
| **1. Product & PRD** | `skills/prd/` | `doc_gate.py --profile prd` · `handoff_gate.py` |
| **2. UI / UX Design** | `skills/ux-design/` | `doc_gate.py --profile ux` · `ui_runtime_probe.py` |
| **3. System Architecture** | `skills/arch/` | `doc_gate.py --profile adr` · `handoff_gate.py` |
| **4. Frontend** | `skills/frontend/` | `scripts/ui_gate.py` (13 rules) · `scripts/ui_runtime_probe.py` (4 viewports) |
| **5. Backend & Concurrency** | `skills/backend/` | `scripts/be_gate.py` (17 rules, Python/JS/TS/Go/Rust) · `scripts/contract_gate.py` |
| **6. Database & Storage** | `skills/storage/` | `scripts/db_gate.py` (9 rules incl. RLS/`drop_all()`) · `scripts/l3b_runner.py` (SQLite replay, `squawk`) |
| **7. AI / RAG Engineering** | `skills/ai/` | `scripts/ai_gate.py` (8 rules) |
| **8. Security & AppSec** | `skills/security/` | `scripts/sec_gate.py` (20 rules incl. Skill/agent config leak audit) · `zizmor` · `semgrep` |
| **9. QA & Testing** | `skills/testing/` | `scripts/test_gate.py` (9 anti-cheating rules) · `deliver_gate.py --diff-base` |
| **10. DevOps & Release** | `skills/release/` | `scripts/rel_gate.py` (8 rules) · `hadolint` · `actionlint` · `/readyz` probe |
| **11. Docs & Knowledge Ops** | `skills/docs-*` | `scripts/doc_gate.py` (12 rules + `docs/failures.md` ledger) |

See [docs/INDEX.md](docs/INDEX.md) for the full architecture, ADRs, and v0.3 roadmap.
