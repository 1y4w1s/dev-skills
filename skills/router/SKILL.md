---
name: router
description: "Master router for dev-skills: classifies tasks by domain/signals, loading 1-2 active skills per phase."
---

# dev-skills Master Router

## Routing Rules
1. Classify **domain** + **act**; load 1–2 `active` skills/phase (`prd->ux-design->arch->frontend/backend->testing->docs`). Lookups load none.
2. **Planned-Domain Guard**: emit `PLANNED_DOMAIN_GAP: #<id> <slug>` + `| OQ-xx | <gap> | pending | Owner |`.
3. **Precedence**: UI: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`; `prd`+`arch`: `Data Integrity & Security > Scope > Arch`; Backend/Sec: `Fail-Closed > Reliability > Subtraction`; QA: `Business Invariants > Fidelity > Determinism > Speed`; Docs: `prd`/`arch` own content, `docs-orchestrator` `INDEX.md`, `docs-reviewer` L3c.

## Task Intake & Reflective Alignment
1. **Probe First**: on code/bug/UI tasks (not Q&A), read targets, callers, helpers before editing.
2. **Alignment Card** (3–5 lines pre-edit): **Goal/Pushback** (paraphrase intent; flag rework/over-engineering); **Boundary/Triage** (touch/untouched files; `Real Defect`/`Intentional Design`/`Owner Decision`); **Risk/Mode** (`low`: minimal fix; `high`: writes/schema/contracts→surface race, idempotency, compat, callers; `rush`/`surgical`/`overhaul`); **Side-Scan** (adjacent hazards).
3. **Gate**: clear+`low`+`surgical`/`rush`→emit 3-line card, proceed. Ambiguous/`high`/`overhaul`→pause, ask **1 decision at a time** (`A/B + rec + C: 30s jargon-free card`).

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
|1|PRD (`prd`)|`active`|`grill-me`, scope, Non-Goals, RBAC, `CAP-xx`/`PRD-xx`|`skills/prd/SKILL.md`|
|2|UX (`ux`)|`active`|Surface Mode, hierarchy, OKLCH, CJK type, anti-slop|`skills/ux-design/SKILL.md`|
|3|Arch (`arch`)|`active`|ADR, NFR/SLO, C4, single-writer, `BND-xx`, DR|`skills/arch/SKILL.md`|
|4|UI (`frontend`)|`active`|`.html`/`.css`/`.tsx`/`.vue`, 6-state, motion, `ui_gate.py`, `ui_runtime_probe.py`|`skills/frontend/SKILL.md`|
|5|API (`backend`)|`active`|API, RFC 9457, BOLA, locks, idempotency, SSRF, `be_gate.py`|`skills/backend/SKILL.md`|
|6|DB (`storage`)|`active`|SQL, Postgres, SQLite, indexes, PITR, migrations, `db_gate.py`|`skills/storage/SKILL.md`|
|7|AI (`ai`)|`active`|chunking, retrieval, context budget, evals, `ai_gate.py`|`skills/ai/SKILL.md`|
|8|Sec (`security`)|`active`|AppSec, OWASP, crypto, key, rotation, JWT/HMAC, CORS, SSRF, GHA pin, MCP, `sec_gate.py`|`skills/security/SKILL.md`|
|9|QA (`testing`)|`active`|unit/integration, fault injection, contract, `test_gate.py`|`skills/testing/SKILL.md`|
|10|Ops (`release`)|`active`|CI/CD, SemVer, CHANGELOG, SLSA, canary, `rel_gate.py`|`skills/release/SKILL.md`|
|11|Docs (`docs`)|`active`|`docs/**`, `README`, `SKILL.md`, drift, `doc_gate.py`|`docs-*` below|

## `docs-*` Sub-Routing (`skills/docs-*/SKILL.md`)
- `docs-init` (`docs/`), `docs-orchestrator` (multi-doc/`INDEX.md`), `docs-worker` (leaf), `docs-reviewer` (L3c), `docs-audit` (drift).

## Guardrails
- Span >2 domains: `skills/router/references/cross-domain-clusters.md`.
- **Precedence**: `User+Project rules > Skill templates`; unknowns `[UNKNOWN]`.
- **Scale-Matched**: Q&A/local edit skips discovery/PRD/arch and `docs-orchestrator`+`reviewer`.
- **Opt-In Docs**: no `INDEX.md`, `failures.md`, `doc_gate` without `docs/INDEX.md`.
- **Honest Claims**: `Verified`/`Implemented`/`Unverified`; `gate PASS != E2E verified`.
- **MVP Valve**: single-node primitives before queues, sync engines, multi-layer caches.
- **Visual Lock**: reuse existing tokens/hierarchy/layout; never restyle unrequested surfaces.
- **3-Way Triage**: `Real Defect` (fix), `Intentional Design` (preserve+doc), `Owner Decision` (`OQ-xx`).
- **Spec Lock**: lock latest approved PRD/ADR/spec; reconcile conflicts before coding.
- **Swarm Ownership**: disjoint paths per agent; shared files (`INDEX.md`, `registry.json`) via one coordinator.
