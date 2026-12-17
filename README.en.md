# dev-skills

[中文说明 (README.md)](README.md)

**Catch silent exception swallowing, fake tests, table-locking migrations, and SSRF bugs before AI-written code gets committed.**

Zero-dependency local static gates (`deliver-gate`) and lazy-loaded engineering skills for **Claude Code / Codex / Cursor** (Python 3.10+). Prompt-only skills only *ask* your agent to be careful; `dev-skills` enforces deterministic checks on your `--diff-base` changed lines without taking over your workflow unless you opt into hooks.

## What It Catches (and Zero-FP Benchmarks)

Sample CLI interception output (`deliver-gate check evals/canaries/ui-slop-before --profile lite`):

```text
[FAIL] ui_gate: 7 finding(s), 0 unknown(s) [UI_TRANSITION_ALL@index.html:26, UI_REFLOW_ANIMATION@index.html:29, UI_SCALE_ZERO@index.html:32]
  - UI_IMG_MISSING_ALT (1): index.html:53
  - UI_OFF_SCALE_SPACING (1): index.html:46
  - UI_REFLOW_ANIMATION (1): index.html:29
  - UI_SCALE_ZERO (1): index.html:32
  - UI_TRANSITION_ALL (2): index.html:26, index.html:51
  - UI_UNSAFE_NOWRAP (1): index.html:35
```

| Common AI Failure Mode | How `dev-skills` Blocks It | Controlled A/B Proof (`Bare` vs. `With-Skill`) |
|---|---|---|
| **Silent error swallowing** (`.catch(() => {})`, `except: pass`) | `be_gate.py` blocks `BE_BARE_OR_SILENT_EXCEPT` before handoff | `S-02` async backend task: Bare failed, With-Skill caught & fixed |
| **Unsafe forms / IME misfires** (missing `aria-busy`, CJK Enter submit) | `ui_gate.py` + `ui_runtime_probe.py` 4-viewport probe | `S-01`/`S-04` frontend UI: Bare missed guards, With-Skill passed |
| **Multi-tenant & locking migrations** (missing `tenant_id`, no `CONCURRENTLY`) | `db_gate.py` + `l3b_runner.py` local migration replay | `S-03` SQL migration: Bare stalled, With-Skill passed with composite PK |
| **Security & fake tests** (SSRF redirects, tautology asserts, `shell=True`) | `sec_gate.py` / `test_gate.py` cross-language rules | 6-task isolated A/B suite: Bare **2/6** PASS, With-Skill **6/6** PASS |

> **Low false-positive rate**: **0 findings** across full scans of `fastapi/full-stack-fastapi-template` (737 files in **1.43s**), `gin-gonic/gin` (99 Go files), and `serde-rs/json` (72 Rust files in **0.12s**); **0.27s–0.29s** per incremental hook on a 9,550-file repo. See [docs/research/external-benchmark-v05.md](docs/research/external-benchmark-v05.md).

## 30-Second Non-Intrusive Trial

Run directly on any repository without cloning or modifying host configs (checks only lines changed relative to your default branch):

```bash
# 1) Zero-config diff-only check (scales down automatically on small repos)
uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate check . --diff-base auto --profile auto
# Or without uv, using pipx:
# pipx run --spec git+https://github.com/1y4w1s/dev-skills deliver-gate check . --diff-base auto --profile auto

# 2) Optional: install local hooks and seal existing legacy warnings into a baseline
uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate init .
# Refresh only .dev-skills-baseline.json after file renames/refactors (keeps hooks intact):
# uvx --from git+https://github.com/1y4w1s/dev-skills deliver-gate init . --refresh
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

## Optional: Hook Automation (`deliver-gate init`)

Rules are split by domain under `skills/` instead of relying on a single bloated `CLAUDE.md`. If you opt into local hooks, `deliver_gate.py` enforces checkpoints at intake, before file edits, and at handoff:

| Stage | Trigger | What Happens |
|---|---|---|
| Prompt Intake | `UserPromptSubmit` hook | Injects matching `SKILL.md` files by intent and mode keywords (`normal` / `rush` / `strict` / `overhaul`); short confirmations pass aligned tasks directly |
| Semantic Triage | `deliver-gate intake` | Records task risk level (`low` / `high`), mode, and touched domains to decide whether to edit directly or pause for alignment |
| Pre-Edit Guard | `PreToolUse` hook | Scans only the target file; forces a runtime risk prompt if a low-risk task touches `.sql`, migrations, auth, payments, orders, or locks; reminds preview-first in `overhaul` mode before editing frontend production files without an `.html` preview |
| Handoff / CI | `Stop` hook · `check` | Runs gates against `--diff-base`; `rush` mode blocks only `critical` findings and queues non-fatal items for replay when switching back to `normal` |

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

Pre-triage workflows (`systematic-debugging` 2-failure stop-loss, `change-impact` blast-radius hints) feed 11 lazy-loaded engineering domains, backed by 9 zero-dependency Python gates (sharing `lang_lexer` comment/string masking, `code_ir` intra-/cross-file taint & sanitizer summaries, and `repo_index` caching; 127 declared rules in locales/: 13 docs + 24 UI + 22 Python backend + 24 security + 12 storage + 9 testing + 9 AI/RAG + 9 release + 5 contract) and optional Tier 1/2 probes.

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

---

## Badge

If you run `dev-skills` in your repo or CI, add a badge to your README:

```markdown
[![Protected by dev-skills](https://img.shields.io/badge/protected%20by-dev--skills-111827?style=flat-square)](https://github.com/1y4w1s/dev-skills)
```
