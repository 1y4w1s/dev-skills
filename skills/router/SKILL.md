---
name: router
description: "Master router for dev-skills: classifies tasks by domain/signals, loading 1-2 active skills per phase."
---

# dev-skills Master Router

## Routing Rules
1. Classify **domain** + **act**; read 1-2 needed `skills/<name>/SKILL.md` files (pull `references/*.md` only if needed). Lookups load none.
2. **Fast Path**: isolated single file, no manifest → load **1** skill, skip Alignment Cards, fast syntax checks only.
3. **Planned-Domain Guard**: emit `PLANNED_DOMAIN_GAP: #<id> <slug>` + `| OQ-xx | <gap> | pending | Owner |`.
4. **Precedence**: UI `Accessibility → Surface → Frequency → Polish`; `prd`+`arch` `Integrity/Sec → Scope → Arch`; BE/Sec `Fail-Closed → Reliability → Subtraction`; QA `Invariants → Fidelity → Determinism → Speed`; Docs `prd`/`arch`, `INDEX.md`, L3c.

## Task Intake, Guidance & Pushback
- **Probe First & Reality Ledger**: read targets/callers AND runtime context (logs, DB row counts, built artifacts, versions, scale) before editing; keep a Reality Evidence Ledger (`Fact | Evidence | Surface | [UNKNOWN]`) + task-scoped Live Topology (`entries → deploy branches → APIs → built workers → lock/state edges`) across compaction. Classify as **Live-Observed**, **Code-Deterministic** (with trigger threshold), or **Empirical/Scale-Assumed** (cut speculative hardening without real scale proof). Reference covered ledger items before editing; report each parallel task immediately on completion. Flag missing env/creds upfront.
- **Diagnose & Guide**: summarize state, recommend **Scope** (`Surgical`|`Tidy`|`Overhaul`) + **Rigor** (`Light`|`Production`), note **Sacred Seams** + **Autonomy**, ask **1** confirmation.
- **Pushback**: flag regression/mixed-branch risk and emit a paste-ready handoff brief.

## Upper Funnel
| Workflow | Signals | Entry |
|---|---|---|
| `systematic-debugging` | bug, crash, regression, flaky, traceback | `skills/systematic-debugging/SKILL.md` |
| `change-impact` | brownfield refactor, shared helper, API/schema callers | `skills/change-impact/SKILL.md` |
| `legacy-refactor` | spaghetti, god module, high coupling, strangler | `skills/legacy-refactor/SKILL.md` |
| `rigor-audit` | 100x perf, delete half, property test, counterexample | `skills/rigor-audit/SKILL.md` |

## Domain Routing (11 Active)
|#|Domain|Status|Signals|Entry|
|---|---|---|---|---|
|1|Product (`prd`)|`active`|`grill-me`, scope, Non-Goals, RBAC, `CAP-xx`/`PRD-xx`|`skills/prd/SKILL.md`|
|2|UX (`ux`)|`active`|Surface Mode, hierarchy, OKLCH, CJK type, anti-slop|`skills/ux-design/SKILL.md`|
|3|Arch (`arch`)|`active`|ADR, NFR/SLO, C4, single-writer, `BND-xx`, DR|`skills/arch/SKILL.md`|
|4|Frontend (`frontend`)|`active`|`.html`/`.css`/`.tsx`/`.vue`, 6-state, motion, `ui_gate.py`|`skills/frontend/SKILL.md`|
|5|Backend (`backend`)|`active`|API, RFC 9457, BOLA, locks, idempotency, SSRF, `be_gate.py`|`skills/backend/SKILL.md`|
|6|Storage (`storage`)|`active`|SQL, Postgres, SQLite, indexes, PITR, migrations, `db_gate.py`|`skills/storage/SKILL.md`|
|7|AI (`ai`)|`active`|chunking, retrieval, context budget, evals, `ai_gate.py`|`skills/ai/SKILL.md`|
|8|Security (`security`)|`active`|AppSec, OWASP, crypto, key, JWT/HMAC, CORS, SSRF, `sec_gate.py`|`skills/security/SKILL.md`|
|9|Testing (`testing`)|`active`|unit/integration, fault injection, contract, `test_gate.py`|`skills/testing/SKILL.md`|
|10|Release (`release`)|`active`|CI/CD, SemVer, CHANGELOG, SLSA, canary, `rel_gate.py`|`skills/release/SKILL.md`|
|11|Docs (`docs`)|`active`|`docs/**`, `README`, `SKILL.md`, drift, `doc_gate.py`|`docs-*` below|

## `docs-*` Sub-Routing
`docs-init` (`docs/`), `docs-orchestrator` (multi-doc/`INDEX.md`), `docs-worker` (leaf), `docs-reviewer` (L3c), `docs-audit` (drift).

## Guardrails
- Multi-domain (≥3): `skills/router/references/cross-domain-clusters.md`. `User+Project ≥ Skill`; unknowns `[UNKNOWN]`.
- Scale-matched: Q&A/local edit skips discovery/PRD/arch/docs-review. Opt-in docs: no `doc_gate` without `docs/INDEX.md`.
- Honest claims: `Verified`/`Implemented`/`NOT_VERIFIED`; `gate PASS != E2E`. Run `scripts/deliver_gate.py check <path>`; report 3-line exit (**Changed**, **NOT_VERIFIED**, **Tradeoffs**); `Writer != Reviewer` on `Production`/`--review`. MVP valve: single-node first.
- Silent floor: preserve tokens/layout, a11y/IME, fail-closed auth/money/data, zero-fabrication. Swarm: disjoint paths; shared files via 1 coordinator.
