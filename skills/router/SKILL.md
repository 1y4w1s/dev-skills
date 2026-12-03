---
name: router
description: Master automatic router for dev-skills. Classifies engineering tasks by domain and signals, loading 1-2 active skills per phase.
---

# dev-skills Master Router

## How Routing Works
1. Classify request by **domain** and **act** (design, implement, harden, test, document, release).
2. Load 1–2 `active` skills per phase (`prd -> ux-design -> arch -> frontend/backend -> testing -> docs`).
3. Read-only lookups load no domain skill.
4. **Planned-Domain Guard**: If any `planned` domain appears, emit `PLANNED_DOMAIN_GAP: #<id> <slug>` and `| OQ-xx | <gap> | pending | Owner |`.
5. **Cross-Domain Precedence (SSoT)**:
   - **UI (`ux-design` + `frontend`)**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish` (`ux-design` designs; `frontend` executes).
   - **Product & Arch (`prd` + `arch`)**: `Data Integrity & Security > Scope > Arch` (`CAP-xx`/`PRD-xx` vs ADRs/C4/`BND-xx`; escalate via `OQ-xx`).
   - **Backend & Security (`backend` + `security`)**: `Fail-Closed > Reliability > Subtraction`.
   - **Testing (`testing`)**: `Business Invariants > Fidelity > Determinism > Speed` (trace `PRD-xx`/`BND-xx`).
   - **Docs (`docs` + `prd`/`arch`)**: `prd`/`arch` own content; `docs-orchestrator` owns `docs/INDEX.md`; `docs-reviewer` owns L3c.

## Upper Funnel (Pre-Domain Triage)
Bypass for read-only lookups or isolated new files; run **before** domain skills:

| Workflow | Trigger Signals | Skill Entry |
|---|---|---|
| Systematic Debugging (`systematic-debugging`) | bug, crash, regression, flaky failure, traceback, unexpected runtime | `skills/systematic-debugging/SKILL.md` |
| Change Impact (`change-impact`) | brownfield refactor, shared helper, API contract, schema change, callers | `skills/change-impact/SKILL.md` |
| Legacy Refactor (`legacy-refactor`) | spaghetti code, god module, high coupling, characterization test, strangler | `skills/legacy-refactor/SKILL.md` |

## Domain Routing Table (11 Active Domains)

| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | Product & PRD (`prd`) | `active` | new project, `grill-me`, scope, Non-Goals, RBAC, `CAP-xx`, `PRD-xx` | `skills/prd/SKILL.md` |
| 2 | UI / UX Design (`ux`) | `active` | Surface Mode, hierarchy, OKLCH/contrast, CJK typography, anti-AI-slop | `skills/ux-design/SKILL.md` |
| 3 | System Architecture (`arch`) | `active` | ADR, NFR/SLO, C4 boundaries, single-writer, `BND-xx`, DR/rollback | `skills/arch/SKILL.md` |
| 4 | Frontend / Desktop (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.vue`/`.spec.ts`, 6-state, motion, Playwright, XSS/CSP, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | Backend & Concurrency (`backend`) | `active` | APIs, RFC 9457, BOPLA/BOLA, locks, idempotency, webhooks, queues, SSRF, `be_gate.py` | `skills/backend/SKILL.md` |
| 6 | Database & Storage (`storage`) | `active` | SQL, Postgres, SQLite, schema, indexes, pool, PITR, migrations, `db_gate.py` | `skills/storage/SKILL.md` |
| 7 | AI / RAG Engineering (`ai`) | `active` | chunking, retrieval, context budget, tool-call guardrails, evals, `ai_gate.py` | `skills/ai/SKILL.md` |
| 8 | Security & AppSec (`security`) | `active` | security, AppSec, OWASP, crypto, key, rotation, JWT, HMAC, CORS, SSRF, traversal, GHA SHA pin, supply chain, MCP, `sec_gate.py` | `skills/security/SKILL.md` |
| 9 | QA & Testing (`testing`) | `active` | unit/integration tests, fault injection, regression gates, mutation, Testcontainers, contract, `test_gate.py` | `skills/testing/SKILL.md` |
| 10 | DevOps & Release (`release`) | `active` | CI/CD, SemVer, CHANGELOG, SLSA, Sigstore, canary, Argo Rollouts, readinessProbe, rollback, `rel_gate.py` | `skills/release/SKILL.md` |
| 11 | Docs & Knowledge Ops (`docs`) | `active` | `docs/**`, `README`, `SKILL.md`, doc drift, failure ledger, `doc_gate.py` | See `docs-*` below |

## `docs-*` Sub-Routing (Pick Exactly One Entry)
| Need | Skill Entry |
|---|---|
| Bootstrap `docs/` topology on a repo without one | `skills/docs-init/SKILL.md` |
| Coordinate multi-doc updates or index sync (incl. trivial-fix fast path) | `skills/docs-orchestrator/SKILL.md` |
| Structure or update one assigned leaf doc (never invent business rules/ADRs) | `skills/docs-worker/SKILL.md` |
| Independent read-only review of one changed doc (`Writer != Reviewer`) | `skills/docs-reviewer/SKILL.md` |
| Read-only full-repo bidirectional drift audit (`Docs <-> Code`) | `skills/docs-audit/SKILL.md` |
