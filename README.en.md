# dev-skills

[中文说明 (README.md)](README.md)

Engineering skills and local static gates for **Claude Code / Codex / Cursor** (Python 3.10+, zero third-party dependencies for core gates).

Rules are split by domain under `skills/` instead of relying on a single bloated `CLAUDE.md`. Local hooks and `deliver_gate.py` enforce checkpoints at intake, before file edits, and at handoff—defaulting to `--diff-base` to check only your changed lines and `--profile auto` to scale down checks for small projects.

## How It Works

| Stage | Trigger | What Happens |
|---|---|---|
| Prompt Intake | `UserPromptSubmit` hook | Injects matching `SKILL.md` files by intent and mode keywords (`normal` / `rush` / `strict` / `overhaul`); short confirmations pass aligned tasks directly |
| Semantic Triage | `deliver-gate intake` | Records task risk level (`low` / `high`), mode, and touched domains to decide whether to edit directly or pause for alignment |
| Pre-Edit Guard | `PreToolUse` hook | Scans only the target file; forces a runtime risk prompt if a low-risk task touches `.sql`, migrations, auth, payments, orders, or locks; reminds preview-first in `overhaul` mode before editing frontend production files without an `.html` preview |
| Handoff / CI | `Stop` hook · `check` | Runs gates against `--diff-base`; `rush` mode blocks only `critical` findings and queues non-fatal items for replay when switching back to `normal` |

## 30-Second Quickstart

Run directly on any repository without cloning (checks only lines changed relative to `origin/main`):

```bash
# 1) One-command setup (writes host hooks, .dev-skills.json, and seals legacy baseline)
uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate init .
# Refresh only .dev-skills-baseline.json after file renames/refactors (keeps hooks intact):
# uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate init . --refresh
# Or without uv, using pipx:
# pipx run --spec git+https://github.com/1y4w1s/dev-skills deliver-gate init .

# 2) Or run zero-config diff-only check right away
uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate check . --diff-base auto --profile auto
```

Or wire the composite GitHub Action into PRs (emits SARIF 2.1.0 annotations):

```yaml
- uses: 1y4w1s/dev-skills@0.9.0 # Pin to a 40-char commit SHA in production CI
  with:
    diff-base: origin/${{ github.base_ref }}
    profile: standard
```

Sync skills to your local host (automatically runs `sec_gate.py` against prompt injection and credential leaks first):

```bash
python scripts/install_skills.py --host claude --dry-run
python scripts/install_skills.py --host claude   # supports claude | codex | cursor | --dest <dir>
```

---

## Profiles by Project Scale

| Profile | Best For | What Runs |
|---|---|---|
| `auto` | Local repos of unknown size | Resolves to `lite` when `< 40` code files and no CI / `docs/INDEX.md`; otherwise `standard` |
| `lite` | Scripts, prototypes, solo apps | Core safety & code checks only (`sec_gate`, `be_gate`, `ui_gate`, plus `db_gate` if SQL/migrations exist); skips doc/release/contract ceremony |
| `standard` | Team repos and PR diff gates | All static gates; `unknown` items do not block |
| `strict` | Pre-release checks (CLI default) | All gates; fails on unresolved `unknown` items |

Common local commands:

```bash
# Fast sweep (Tier 0 static gates + SQLite migration replay)
python scripts/deliver_gate.py check . --exclude evals/canaries/ui-slop-before --exclude tests --tier fast

# Full sweep (adds Tier 1 external engines; pass --allow-skipped-engines for PARTIAL_PASS when optional binaries are missing)
python scripts/deliver_gate.py check . --exclude evals/canaries/ui-slop-before --exclude tests --tier full

# Playwright 4-viewport DOM probe (supports --interact / --urls / --save / --compare; reports SKIPPED_MISSING_RUNTIME if Playwright is absent)
python scripts/ui_runtime_probe.py tests/fixtures/ui-slop-after/index.html --format json

# Localhost incremental daemon (reuses mtime fingerprint cache after cold scan)
python scripts/deliver_gate.py serve --port 18765
python scripts/deliver_gate.py check . --daemon-port 18765

# Self-checks and regression suite (35 internal task checks + synthetic negative/metamorphic regression)
python evals/run_eval.py validate && python evals/run_eval.py smoke && python scripts/eval_corpus.py --mode negatives && pytest -q
```

---

## External Scan Records

A passing gate means static rules and probes found no violations—it does not replace business E2E tests or human-labeled precision benchmarks. Full scan logs: [docs/research/external-benchmark-v05.md](docs/research/external-benchmark-v05.md).

| Target | Scope | Measured Result |
|---|---|---|
| `fastapi/full-stack-fastapi-template` | 737 files, full scan | **1.43s**, 0 findings on `be_gate` / `contract_gate` / `db_gate` |
| `gin-gonic/gin` | 99 Go files | **0 findings** (`be_gate`) |
| `serde-rs/json` | 72 Rust files | **0.12s**, skips `build.rs` and `#[cfg(test)]` |
| 9,550-file brownfield repo | `deliver_gate.py hook` | **0.27s–0.29s** per incremental check |

---

## Skills & Gates Inventory (11 / 11 Active)

- **Active (11)**: **1. Product & PRD** · **2. UI/UX Design** · **3. System Architecture** · **4. Frontend** · **5. Backend** · **6. Database & Storage** · **7. AI/RAG** · **8. Security** · **9. QA & Testing** · **10. DevOps & Release** · **11. Docs & Knowledge Ops**
- **Planned (0)**: None

Pre-triage workflows (`systematic-debugging` 2-failure stop-loss, `change-impact` blast-radius hints) feed 11 lazy-loaded engineering domains, backed by 9 zero-dependency Python gates (123 declared rules in locales/: 13 docs + 23 UI + 22 Python backend + 23 security + 10 storage + 9 testing + 9 AI/RAG + 9 release + 5 contract) and optional Tier 1/2 probes.

| Domain | Skill Path | Gate / Probe (Rules) |
|---|---|---|
| Debugging / Change Impact | `skills/systematic-debugging/`, `skills/change-impact/` | `deliver_gate.py hook` |
| Product & PRD | `skills/prd/` | `doc_gate.py --profile prd` · `handoff_gate.py` |
| UI / UX Design | `skills/ux-design/` | `doc_gate.py --profile ux` · `ui_runtime_probe.py` |
| System Architecture | `skills/arch/` | `doc_gate.py --profile adr` · `handoff_gate.py` |
| Frontend | `skills/frontend/` | `scripts/ui_gate.py` (19) · `scripts/ui_runtime_probe.py` |
| Backend & Contracts | `skills/backend/` | `scripts/be_gate.py` (17) · `scripts/contract_gate.py` (5) |
| Database & Storage | `skills/storage/` | `scripts/db_gate.py` (9) · `scripts/l3b_runner.py` (SQLite / `squawk`) |
| AI / RAG | `skills/ai/` | `scripts/ai_gate.py` (8) |
| Security & AppSec | `skills/security/` | `scripts/sec_gate.py` (23) · `semgrep` · `zizmor` |
| QA & Testing | `skills/testing/` | `scripts/test_gate.py` (9) · `--diff-base` |
| DevOps & Release | `skills/release/` | `scripts/rel_gate.py` (9) · `hadolint` · `actionlint` |
| Docs & Drift Audit | `skills/docs-{init,orchestrator,worker,reviewer,audit}/` | `scripts/doc_gate.py` (13) |

Full architecture and index: [docs/INDEX.md](docs/INDEX.md).
