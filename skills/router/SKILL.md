---
name: router
description: Master automatic router for dev-skills. Classifies engineering tasks by domain and signals, loading 1-2 active skills per phase.
---

# dev-skills Master Router

## Routing Rules
1. Classify by **domain** + **act**; load 1–2 `active` skills/phase (`prd -> ux-design -> arch -> frontend/backend -> testing -> docs`). Lookups load none.
2. **Planned-Domain Guard**: emit `PLANNED_DOMAIN_GAP: #<id> <slug>` + `| OQ-xx | <gap> | pending | Owner |`.
3. **Precedence**:
   - UI (`ux-design`+`frontend`): `Accessibility > Surface Mode > Frequency Tier > Visual Polish`.
   - `prd`+`arch`: `Data Integrity & Security > Scope > Arch` (`OQ-xx` on conflict).
   - Backend & Security: `Fail-Closed > Reliability > Subtraction`.
   - Testing: `Business Invariants > Fidelity > Determinism > Speed`.
   - Docs: `prd`/`arch` own content; `docs-orchestrator` `INDEX.md`; `docs-reviewer` L3c.

## Task Intake & Reflective Alignment (Before Any Edit)
1. **Probe First**: On any code, bug, or UI task (skip for pure Q&A), read target files, callers, and existing helpers before proposing or editing.
2. **3–5 Line Alignment Card** (before first edit):
   - **Goal & Pushback**: Paraphrase unstated intent in plain words; honestly push back if the approach risks rework or over-engineering.
   - **Boundary & 3-Way Triage**: Name files to touch and leave untouched; triage external feedback as `Real Defect`, `Intentional Design`, or `Owner Decision`.
   - **Risk & Mode**: Rate blast radius (`low`: minimal direct fix; `high`: online writes/schema/shared contracts → proactively surface concurrency, race, idempotency, compatibility, and callers) and mode (`rush`: critical-only + non-destructive hide; `surgical`: minimal diff; `overhaul`: drop old skeleton, preview first).
   - **Side-Scan Ledger**: Surface adjacent hazards found during probe even when left untouched.
3. **Green vs. Yellow/Red Gate**: Clear + `low` + `surgical`/`rush` → emit 3-line alignment card and proceed directly. Ambiguous OR `high` OR `overhaul` → pause and ask **1 decision at a time** (`A/B + recommendation + C: 30s jargon-free colleague alignment card`).

## Upper Funnel
| Workflow | Trigger Signals | Skill Entry |
|---|---|---|
| `systematic-debugging` | bug, crash, regression, flaky, traceback | `skills/systematic-debugging/SKILL.md` |
| `change-impact` | brownfield refactor, shared helper, API/schema callers | `skills/change-impact/SKILL.md` |
| `legacy-refactor` | spaghetti code, god module, high coupling, strangler | `skills/legacy-refactor/SKILL.md` |
| `rigor-audit` | 100x perf, delete half, property test, invariant/counterexample | `skills/rigor-audit/SKILL.md` |

## Domain Routing Table (11 Active Domains)
| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | PRD (`prd`) | `active` | `grill-me`, scope, Non-Goals, RBAC, `CAP-xx`/`PRD-xx` | `skills/prd/SKILL.md` |
| 2 | UX (`ux`) | `active` | Surface Mode, hierarchy, OKLCH, CJK type, anti-slop | `skills/ux-design/SKILL.md` |
| 3 | Arch (`arch`) | `active` | ADR, NFR/SLO, C4, single-writer, `BND-xx`, DR | `skills/arch/SKILL.md` |
| 4 | UI (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.vue`, 6-state, motion, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | API (`backend`) | `active` | API, RFC 9457, BOLA, locks, idempotency, SSRF, `be_gate.py` | `skills/backend/SKILL.md` |
| 6 | DB (`storage`) | `active` | SQL, Postgres, SQLite, indexes, PITR, migrations, `db_gate.py` | `skills/storage/SKILL.md` |
| 7 | AI (`ai`) | `active` | chunking, retrieval, context budget, evals, `ai_gate.py` | `skills/ai/SKILL.md` |
| 8 | Sec (`security`) | `active` | AppSec, OWASP, crypto, key, rotation, JWT/HMAC, CORS, SSRF, GHA pin, MCP, `sec_gate.py` | `skills/security/SKILL.md` |
| 9 | QA (`testing`) | `active` | unit/integration, fault injection, contract, `test_gate.py` | `skills/testing/SKILL.md` |
| 10 | Ops (`release`) | `active` | CI/CD, SemVer, CHANGELOG, SLSA, canary, `rel_gate.py` | `skills/release/SKILL.md` |
| 11 | Docs (`docs`) | `active` | `docs/**`, `README`, `SKILL.md`, drift, `doc_gate.py` | See `docs-*` below |

## `docs-*` Sub-Routing
| Need | Skill Entry |
|---|---|
| Bootstrap `docs/` | `skills/docs-init/SKILL.md` |
| Multi-doc / index sync / fast path | `skills/docs-orchestrator/SKILL.md` |
| Update one leaf doc | `skills/docs-worker/SKILL.md` |
| Read-only review (`Writer != Reviewer`) | `skills/docs-reviewer/SKILL.md` |
| Bidirectional drift audit | `skills/docs-audit/SKILL.md` |

## Guardrails
- Span >2 domains: load `skills/router/references/cross-domain-clusters.md`.
- **Precedence**: `User decision + Project rules > Skill templates`; mark unknowns `[UNKNOWN]`.
- **Scale-Matched**: Q&A or localized edit skips discovery/PRD/arch and `docs-orchestrator`+`reviewer`.
- **Opt-In Docs**: Never force `INDEX.md`, `failures.md`, or `doc_gate` without `docs/INDEX.md`.
- **Honest Claims**: Report `Verified` vs `Implemented` vs `Unverified`; `gate PASS != E2E verified`.
- **MVP Complexity Valve**: Validate core value with single-node primitives before distributed queues, sync engines, or multi-layer caches.
- **Visual Baseline Lock**: Reuse existing token matrix, surface hierarchy, and layout invariants; never restyle unrequested surfaces.
- **3-Way Feedback Triage**: Triage findings as `Real Defect` (fix), `Intentional Design` (preserve + doc), or `Owner Decision` (`OQ-xx`).
- **Authoritative Spec Lock**: Lock latest approved PRD/ADR/spec as single contract; reconcile conflicting drafts before coding.
- **Swarm File Ownership**: Partition concurrent agents by disjoint files/dirs; route shared files (`INDEX.md`, `registry.json`) via one coordinator.
