---
name: dev-skills-router
description: Master automatic router for dev-skills. Classifies every engineering task by lifecycle domain and file signals, loading only the 1-2 relevant active domain skills so rules stay sharp and never conflict.
---

# dev-skills Master Router

## How Routing Works
1. Classify the request by **domain** and **act** (design, implement, harden, test, document, release).
2. Load **only** the `active` domain skill(s) matching the task (typically 1–2; never preload unrelated domains).
3. Read-only lookups that neither change artifacts nor pass judgment load no domain skill.
4. Never invoke a `planned` standalone domain skill; for frontend-scoped XSS/CSP, Playwright E2E, or LCP/CLS/INP tasks, route to `skills/frontend/SKILL.md` and its lazy-loaded references.
5. **Cross-Domain Precedence**: When both `ux-design` and `frontend` trigger on a UI task, `ux-design` owns design decisions (Surface Mode, hierarchy, tokens, CJK type, assets) and `frontend` owns engineering execution (state flows, races, motion physics, `ui_gate.py`, `ui_runtime_probe.py`), both obeying `Accessibility > Surface Mode > Frequency Tier > Visual Polish`.
6. Enforce **Writer != Reviewer** on high-impact outputs (architecture, UI reviews, security, documentation).

## Domain Routing Table (11 Lifecycle Domains — 3 Active, 8 Planned)

| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | Product & PRD (`prd`) | `planned` | new project, feature scope, acceptance criteria, non-goals | — |
| 2 | UI / UX Design (`ux`) | `active` | Surface Mode, visual hierarchy, OKLCH/contrast, CJK typography, real visual assets, anti-AI-slop | `skills/ux-design/SKILL.md` |
| 3 | System Architecture (`arch`) | `planned` | module boundaries, state machine, API/IPC contract, rollback design | — |
| 4 | Frontend / Desktop (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.jsx`/`.vue`/`.spec.ts`/`.test.ts`, 6-state flows, motion, Playwright E2E, frontend XSS/CSP/CSRF, LCP/CLS/INP, i18n/RTL, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | Backend & Concurrency (`backend`) | `planned` | APIs, locks, single-flight, race conditions, idempotency, retries | — |
| 6 | Database & Storage (`storage`) | `planned` | schema, indexes, transactions, migrations, atomic writes | — |
| 7 | AI / RAG Engineering (`ai`) | `planned` | chunking, retrieval, context budget, tool-call guardrails, evals | — |
| 8 | Security & AppSec (`security`) | `planned` | authz, write guards, injection/SSRF/path-traversal, secret redaction | — |
| 9 | QA & Testing (`testing`) | `planned` | unit/integration tests, fault injection, regression gates | — |
| 10 | DevOps & Release (`release`) | `planned` | CI/CD, cross-platform builds, SemVer, CHANGELOG, rollback | — |
| 11 | Docs & Knowledge Ops (`docs`) | `active` | `docs/**`, `README`, `SKILL.md`, doc drift, failure ledger, `doc_gate.py` | `skills/docs-orchestrator/SKILL.md`, `skills/docs-init/SKILL.md`, `skills/docs-worker/SKILL.md`, `skills/docs-reviewer/SKILL.md`, `skills/docs-audit/SKILL.md` |
