---
name: router
description: "Master router for dev-skills: classifies tasks by domain/signals, loading 1-2 active skills per phase."
---

# dev-skills Master Router

## Dual-Twin
- **`dev-skills` (Pre)**: invariants, impact, debug, UX/arch.
- **`vibecheck`+gates (Post)**: static/guards (`deliver_gate.py check --with-vibecheck --with-project-guards`); no dup checklists.

## Routing Rules
1. Classify **domain**+**act**; load 1-2 `skills/<name>/SKILL.md` (`references/` on demand). **Skip**: lookups, Q&A, decided micro-edits.
2. **Fast Path**: single-file/`Light` overrides sub-skill rituals—**1** skill, skip Alignment Cards/indexes/re-interviews, inherit decisions.
3. **Planned-Domain Guard**: emit `PLANNED_DOMAIN_GAP: #<id> <slug>` + `| OQ-xx | <gap> | pending | Owner |`.
4. **Precedence**: UI `A11y→Surface→Freq→Polish`; `prd+arch` `Sec→Scope→Arch`; BE `Fail-Closed→Reliability→Sub`; QA `Inv→Fidelity→Det→Speed`; Docs `prd/arch, INDEX, L3c`.

## Intake
- **Project-First**: read `AGENTS.md`/`CLAUDE.md`; keep `Reality Ledger`+`Live Topology` in `ss` (`references/reality-and-host-interop.md`).
- **Guide**: set **Scope** (`Surgical|Tidy|Overhaul`)+**Rigor** (`Light|Production`), inherit decisions, flag branch/deploy cost, 1 confirm.

## Upper Funnel
|Workflow|Signals|Entry|
|---|---|---|
|`systematic-debugging`|bug, crash, regression, flaky, traceback|`skills/systematic-debugging/SKILL.md`|
|`change-impact`|brownfield refactor, shared helper, API/schema callers|`skills/change-impact/SKILL.md`|
|`legacy-refactor`|spaghetti, god module, high coupling, strangler|`skills/legacy-refactor/SKILL.md`|
|`rigor-audit`|100x perf, delete half, property test, counterexample|`skills/rigor-audit/SKILL.md`|

## Domains (11)
|#|Domain|Status|Signals|Entry|
|---|---|---|---|---|
|1|PRD (`prd`)|`active`|`grill-me`, scope, Non-Goals, RBAC, `CAP-xx`/`PRD-xx`|`skills/prd/SKILL.md`|
|2|UX (`ux`)|`active`|Surface Mode, hierarchy, OKLCH, CJK type, anti-slop|`skills/ux-design/SKILL.md`|
|3|Arch (`arch`)|`active`|ADR, NFR/SLO, C4, single-writer, `BND-xx`, DR|`skills/arch/SKILL.md`|
|4|FE (`frontend`)|`active`|`.html`/`.css`/`.tsx`/`.vue`, 6-state, motion, `ui_gate.py`|`skills/frontend/SKILL.md`|
|5|BE (`backend`)|`active`|API, RFC 9457, BOLA, locks, idempotency, SSRF, `be_gate.py`|`skills/backend/SKILL.md`|
|6|DB (`storage`)|`active`|SQL, Postgres, SQLite, indexes, PITR, migrations, `db_gate.py`|`skills/storage/SKILL.md`|
|7|AI (`ai`)|`active`|chunking, retrieval, context budget, evals, `ai_gate.py`|`skills/ai/SKILL.md`|
|8|Sec (`security`)|`active`|AppSec, OWASP, crypto, key, JWT/HMAC, CORS, SSRF, `sec_gate.py`|`skills/security/SKILL.md`|
|9|QA (`testing`)|`active`|unit/integration, fault injection, contract, `test_gate.py`|`skills/testing/SKILL.md`|
|10|Rel (`release`)|`active`|CI/CD, SemVer, CHANGELOG, SLSA, canary, `rel_gate.py`|`skills/release/SKILL.md`|
|11|Docs (`docs`)|`active`|`docs/**`, `README`, `SKILL.md`, drift, `doc_gate.py`|`docs-*` below|

## `docs-*` & Guardrails
- `docs-*`: `docs-init`, `docs-orchestrator` (`INDEX.md`), `docs-worker` (leaf), `docs-reviewer` (L3c), `docs-audit` (drift).
- ≥3 domains: `references/cross-domain-clusters.md`. `User+Project ≥ Skill`; `[UNKNOWN]`; reuse host gates once; skip `doc_gate` without `docs/INDEX.md`.
- Claims: mock/build PASS = `NOT_VERIFIED: bridge/runtime` without real-route check; unrendered UI = `Static Inference`; fixes list covered/uncovered entries; metrics cite report+time. Run `scripts/deliver_gate.py check <path>`; report **Changed**/**NOT_VERIFIED**/**Tradeoffs**; `Writer != Reviewer` on `Production`/`--review`.
- Floor: keep tokens/layout, a11y/IME, fail-closed auth/money/data, zero-fabrication; swarm uses disjoint paths+literal contracts.
