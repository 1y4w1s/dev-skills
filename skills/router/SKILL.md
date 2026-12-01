---
name: router
description: Master automatic router for dev-skills. Classifies every engineering task by lifecycle domain and file signals, loading only the 1-2 relevant active domain skills so rules stay sharp and never conflict.
---

# dev-skills Master Router

## How Routing Works
1. Classify the request by **domain** and **act** (design, implement, harden, test, document, release).
2. Load **only** 1–2 `active` domain skills per phase; for end-to-end tasks run sequentially (`prd -> ux-design -> arch -> frontend / backend -> docs`).
3. Read-only lookups that neither change artifacts nor pass judgment load no domain skill.
4. **Planned-Domain Guard**: Never invoke `planned` domains. Route frontend XSS/CSP/E2E/LCP to `skills/frontend/SKILL.md`; for other `planned` domains, emit `PLANNED_DOMAIN_GAP: #<id> <slug>` plus a structured blocker row `| OQ-xx | <gap> | pending | Owner |` (`#8 security` crypto/key/token, `#6 storage` destructive DDL) rather than inventing rules.
5. **Cross-Domain Precedence & Conflict Escalation (Single Source of Truth)**:
   - **UI (`ux-design` + `frontend`)**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`. `ux-design` owns design decisions; `frontend` owns engineering execution and gates.
   - **Product & Architecture (`prd` + `arch`)**: `Data Integrity & Security Invariants > User & Business Scope & Non-Goals > Architecture Elegance`.
     - `prd` owns scope/RBAC/`CAP-xx`/`PRD-xx`; `arch` owns ADRs/C4/single-writer/NFRs/`BND-xx`. Escalate real conflicts via `OQ-xx` and block until resolved.
   - **Backend (`backend`)**: `Data Integrity & Fail-Closed Security > Tier-Scoped Reliability & Resource Bounds > Clean-Code Subtraction > Micro-Optimization`. Escalate any `backend` vs `arch` invariant conflict via `OQ-xx`.
   - **Docs vs Business/Arch (`docs` + `prd`/`arch`)**: `prd`/`arch` own PRD/ADR/arch content; `docs-orchestrator` owns `docs/INDEX.md`; `docs-reviewer` owns L3c exit.

## Domain Routing Table (11 Lifecycle Domains — 6 Active, 5 Planned)

| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | Product & PRD (`prd`) | `active` | new project, `grill-me` / requirement interview, feature scope, Non-Goals, RBAC policy, `CAP-xx`, `PRD-xx` behavior matrix | `skills/prd/SKILL.md` |
| 2 | UI / UX Design (`ux`) | `active` | Surface Mode, visual hierarchy, OKLCH/contrast, CJK typography, real visual assets, anti-AI-slop | `skills/ux-design/SKILL.md` |
| 3 | System Architecture (`arch`) | `active` | tech-stack ADR, NFR/SLO baseline, C4 boundaries, single-writer ownership, `BND-xx`, migrations, DR/rollback | `skills/arch/SKILL.md` |
| 4 | Frontend / Desktop (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.jsx`/`.vue`/`.spec.ts`/`.test.ts`, 6-state flows, motion, Playwright E2E, frontend XSS/CSP/CSRF, LCP/CLS/INP, i18n/RTL, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | Backend & Concurrency (`backend`) | `active` | APIs, RFC 9457, BOPLA/BOLA, locks, idempotency, webhooks, queues, retries, SSRF, `be_gate.py` | `skills/backend/SKILL.md` |
| 6 | Database & Storage (`storage`) | `planned` | schema, indexes, transactions, migrations, atomic writes | interim: `skills/arch/SKILL.md` |
| 7 | AI / RAG Engineering (`ai`) | `planned` | chunking, retrieval, context budget, tool-call guardrails, evals | — |
| 8 | Security & AppSec (`security`) | `planned` | cross-cutting (prd/arch/frontend/backend hold fragments); deep crypto/AppSec planned (escalate `OQ-xx`) | — |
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
