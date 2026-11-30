---
name: dev-skills-router
description: Master automatic router for dev-skills. Classifies every engineering task by lifecycle domain and file signals, loading only the 1-2 relevant active domain skills so rules stay sharp and never conflict.
---

# dev-skills Master Router

## How Routing Works
1. Classify the request by **domain** and **act** (design, implement, harden, test, document, release).
2. Load **only** the `active` domain skill(s) matching the task (1–2 per phase; never preload unrelated domains). For composite product-to-delivery tasks, execute sequentially by phase (`prd -> arch -> backend -> docs` or `ux -> frontend`) instead of loading all skills at once.
3. Read-only lookups that neither change artifacts nor pass judgment load no domain skill.
4. **Planned-Domain Guard**: Never invoke a `planned` standalone domain skill. For frontend-scoped XSS/CSP, Playwright E2E, or LCP/CLS/INP, route to `skills/frontend/SKILL.md`. For other `planned` domains (`storage`, `ai`, `security`, `testing`, `release`), state the coverage gap explicitly and escalate implementation-specific gaps rather than inventing rules.
5. **Cross-Domain Precedence & Conflict Escalation (Single Source of Truth)**:
   - **UI (`ux-design` + `frontend`)**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`. `ux-design` owns design decisions; `frontend` owns engineering execution and gates.
   - **Product & Architecture (`prd` + `arch`)**: `Data Integrity & Security Invariants > User & Business Scope & Non-Goals > Architecture Elegance`.
     - `prd` owns scope, RBAC policy, `CAP-xx`, and observable `PRD-xx`; `arch` owns ADRs, C4, single-writer table ownership, NFRs, and `BND-xx` mechanisms.
     - On any real conflict between `prd` and `arch`, log a new `OQ-xx`, escalate to the human Owner for ruling, and block downstream implementation until resolved.
   - **Backend (`backend`)**: `Data Integrity & Fail-Closed Security > Tier-Scoped Reliability & Resource Bounds > Clean-Code Subtraction > Micro-Optimization`. Escalate any `backend` vs `arch` invariant conflict via `OQ-xx`.

## Domain Routing Table (11 Lifecycle Domains — 6 Active, 5 Planned)

| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | Product & PRD (`prd`) | `active` | new project, `grill-me` / requirement interview, feature scope, Non-Goals, RBAC policy, `CAP-xx`, `PRD-xx` behavior matrix | `skills/prd/SKILL.md` |
| 2 | UI / UX Design (`ux`) | `active` | Surface Mode, visual hierarchy, OKLCH/contrast, CJK typography, real visual assets, anti-AI-slop | `skills/ux-design/SKILL.md` |
| 3 | System Architecture (`arch`) | `active` | tech-stack ADR, NFR/SLO baseline, C4 boundaries, single-writer ownership, `BND-xx`, migrations, DR/rollback | `skills/arch/SKILL.md` |
| 4 | Frontend / Desktop (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.jsx`/`.vue`/`.spec.ts`/`.test.ts`, 6-state flows, motion, Playwright E2E, frontend XSS/CSP/CSRF, LCP/CLS/INP, i18n/RTL, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | Backend & Concurrency (`backend`) | `active` | APIs, RFC 9457, BOPLA/BOLA, locks, idempotency, webhooks, queues, retries, SSRF, `be_gate.py` | `skills/backend/SKILL.md` |
| 6 | Database & Storage (`storage`) | `planned` | schema, indexes, transactions, migrations, atomic writes | — |
| 7 | AI / RAG Engineering (`ai`) | `planned` | chunking, retrieval, context budget, tool-call guardrails, evals | — |
| 8 | Security & AppSec (`security`) | `planned` | authz, write guards, injection/SSRF/path-traversal, secret redaction | — |
| 9 | QA & Testing (`testing`) | `planned` | unit/integration tests, fault injection, regression gates | — |
| 10 | DevOps & Release (`release`) | `planned` | CI/CD, cross-platform builds, SemVer, CHANGELOG, rollback | — |
| 11 | Docs & Knowledge Ops (`docs`) | `active` | `docs/**`, `README`, `SKILL.md`, doc drift, failure ledger, `doc_gate.py` | See `docs-*` Sub-Routing below |

## `docs-*` Sub-Routing (Pick Exactly One Entry)
| Need | Skill Entry |
|---|---|
| Bootstrap `docs/` topology on a repo without one | `skills/docs-init/SKILL.md` |
| Coordinate multi-doc updates or index sync (incl. trivial-fix fast path) | `skills/docs-orchestrator/SKILL.md` |
| Structure or update one assigned leaf doc (never invent business rules/ADRs) | `skills/docs-worker/SKILL.md` |
| Independent read-only review of one changed doc (`Writer != Reviewer`) | `skills/docs-reviewer/SKILL.md` |
| Read-only full-repo bidirectional drift audit (`Docs <-> Code`) | `skills/docs-audit/SKILL.md` |
