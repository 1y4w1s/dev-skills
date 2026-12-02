---
name: router
description: Master automatic router for dev-skills. Classifies engineering tasks by domain and signals, loading 1-2 active skills per phase.
---

# dev-skills Master Router

## How Routing Works
1. Classify the request by **domain** and **act** (design, implement, harden, test, document, release).
2. Load only 1–2 `active` skills per phase (sequentially: `prd -> ux-design -> arch -> frontend/backend -> testing -> docs`).
3. Read-only lookups load no domain skill.
4. **Planned-Domain Guard**: If any `planned` domain appears, emit `PLANNED_DOMAIN_GAP: #<id> <slug>` and `| OQ-xx | <gap> | pending | Owner |`.
5. **Cross-Domain Precedence & Escalation (Single Source of Truth)**:
   - **UI (`ux-design` + `frontend`)**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`. `ux-design` owns design; `frontend` owns execution/gates.
   - **Product & Arch (`prd` + `arch`)**: `Data Integrity & Security > Scope & Non-Goals > Architecture`. `prd` owns scope/RBAC/`CAP-xx`/`PRD-xx`; `arch` owns ADRs/C4/single-writer/NFRs/`BND-xx` (escalate via `OQ-xx`).
   - **Backend & Security (`backend` + `security`)**: `Fail-Closed Security > Reliability & Bounds > Subtraction`. Dual-load on API security: `security` owns AppSec/crypto/JWT/CORS/CI/MCP/`sec_gate.py`; `backend` owns RFC 9457, idempotency, locking, handler logic.
   - **Testing (`testing`)**: `Business Invariants & Anti-Cheating > Real Fidelity > Determinism > Speed` (trace `PRD-xx`/`BND-xx` & upgrade parity).
   - **Docs (`docs` + `prd`/`arch`)**: `prd`/`arch` own PRD/ADR content; `docs-orchestrator` owns `docs/INDEX.md`; `docs-reviewer` owns L3c exit.

## Upper Funnel (Cross-Cutting Pre-Domain Triage)
Skip for read-only lookups or isolated single-file additions; run **before** domain skills when triggered:

| Workflow | Trigger Signals | Skill Entry |
|---|---|---|
| Systematic Debugging (`systematic-debugging`) | bug, crash, regression, flaky failure, traceback, unexpected runtime behavior | `skills/systematic-debugging/SKILL.md` |
| Change Impact (`change-impact`) | brownfield refactor, shared helper, API contract, schema change, callers, blast radius | `skills/change-impact/SKILL.md` |

## Domain Routing Table (11 Lifecycle Domains — 11 Active, 0 Planned)

| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | Product & PRD (`prd`) | `active` | new project, `grill-me` / requirement interview, feature scope, Non-Goals, RBAC policy, `CAP-xx`, `PRD-xx` behavior matrix | `skills/prd/SKILL.md` |
| 2 | UI / UX Design (`ux`) | `active` | Surface Mode, visual hierarchy, OKLCH/contrast, CJK typography, real visual assets, anti-AI-slop | `skills/ux-design/SKILL.md` |
| 3 | System Architecture (`arch`) | `active` | tech-stack ADR, NFR/SLO baseline, C4 boundaries, single-writer ownership, `BND-xx`, migrations, DR/rollback | `skills/arch/SKILL.md` |
| 4 | Frontend / Desktop (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.jsx`/`.vue`/`.spec.ts`/`.test.ts`, 6-state flows, motion, Playwright E2E, frontend XSS/CSP/CSRF, LCP/CLS/INP, i18n/RTL, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | Backend & Concurrency (`backend`) | `active` | APIs, RFC 9457, BOPLA/BOLA, locks, idempotency, webhooks, queues, retries, SSRF, `be_gate.py` | `skills/backend/SKILL.md` |
| 6 | Database & Storage (`storage`) | `active` | SQL, Postgres, SQLite, schema, indexes, connection pool, PITR, migrations, `db_gate.py` | `skills/storage/SKILL.md` |
| 7 | AI / RAG Engineering (`ai`) | `active` | chunking, retrieval, context budget, tool-call guardrails, evals, `ai_gate.py` | `skills/ai/SKILL.md` |
| 8 | Security & AppSec (`security`) | `active` | security, AppSec, OWASP, crypto, key, rotation, JWT, HMAC, CORS, SSRF, path traversal, deserialization, GitHub Actions, SHA pin, supply chain, MCP, prompt injection, `sec_gate.py` | `skills/security/SKILL.md` |
| 9 | QA & Testing (`testing`) | `active` | unit/integration tests, fault injection, regression gates, mutation testing, Testcontainers, contract tests, `test_gate.py` | `skills/testing/SKILL.md` |
| 10 | DevOps & Release (`release`) | `active` | CI/CD, SemVer, CHANGELOG, SLSA, Sigstore, canary, Argo Rollouts, readinessProbe, rollback, `rel_gate.py` | `skills/release/SKILL.md` |
| 11 | Docs & Knowledge Ops (`docs`) | `active` | `docs/**`, `README`, `SKILL.md`, doc drift, failure ledger, `doc_gate.py` | See `docs-*` Sub-Routing below |

## `docs-*` Sub-Routing (Pick Exactly One Entry)
| Need | Skill Entry |
|---|---|
| Bootstrap `docs/` topology on a repo without one | `skills/docs-init/SKILL.md` |
| Coordinate multi-doc updates or index sync (incl. trivial-fix fast path) | `skills/docs-orchestrator/SKILL.md` |
| Structure or update one assigned leaf doc (never invent business rules/ADRs) | `skills/docs-worker/SKILL.md` |
| Independent read-only review of one changed doc (`Writer != Reviewer`) | `skills/docs-reviewer/SKILL.md` |
| Read-only full-repo bidirectional drift audit (`Docs <-> Code`) | `skills/docs-audit/SKILL.md` |
