---
name: router
description: Master automatic router for dev-skills. Classifies engineering tasks by domain and signals, loading 1-2 active skills per phase.
---

# dev-skills Master Router

## How Routing Works
1. Classify request by **domain** and **act** (design, implement, harden, test, document, release).
2. Load 1–2 `active` skills per phase (`prd -> ux-design -> arch -> frontend/backend -> testing -> docs`).
3. Read-only lookups load no domain skill.
4. **Planned-Domain Guard**: emit `PLANNED_DOMAIN_GAP: #<id> <slug>` and `| OQ-xx | <gap> | pending | Owner |`.
5. **Cross-Domain Precedence (SSoT)**:
   - **UI (`ux-design`+`frontend`)**: `Accessibility > Surface Mode > Frequency Tier > Visual Polish`.
   - **Product & Arch (`prd`+`arch`)**: `Data Integrity & Security > Scope > Arch` (`OQ-xx` on conflict).
   - **Backend & Security (`backend`+`security`)**: `Fail-Closed > Reliability > Subtraction`.
   - **Testing (`testing`)**: `Business Invariants > Fidelity > Determinism > Speed`.
   - **Docs (`docs`+`prd`/`arch`)**: `prd`/`arch` own content; `docs-orchestrator` owns `docs/INDEX.md`; `docs-reviewer` owns L3c.

## Upper Funnel (Pre-Domain Triage)
| Workflow | Trigger Signals | Skill Entry |
|---|---|---|
| `systematic-debugging` | bug, crash, regression, flaky, traceback | `skills/systematic-debugging/SKILL.md` |
| `change-impact` | brownfield refactor, shared helper, API/schema callers | `skills/change-impact/SKILL.md` |
| `legacy-refactor` | spaghetti code, god module, high coupling, strangler | `skills/legacy-refactor/SKILL.md` |
| `rigor-audit` | 100x perf, delete half, property test, invariant/counterexample | `skills/rigor-audit/SKILL.md` |

## Domain Routing Table (11 Active Domains)
| # | Domain | Status | Trigger Signals | Skill Entry |
|---|---|---|---|---|
| 1 | Product & PRD (`prd`) | `active` | `grill-me`, scope, Non-Goals, RBAC, `CAP-xx`/`PRD-xx` | `skills/prd/SKILL.md` |
| 2 | UI / UX Design (`ux`) | `active` | Surface Mode, hierarchy, OKLCH, CJK type, anti-slop | `skills/ux-design/SKILL.md` |
| 3 | System Arch (`arch`) | `active` | ADR, NFR/SLO, C4, single-writer, `BND-xx`, DR | `skills/arch/SKILL.md` |
| 4 | Frontend (`frontend`) | `active` | `.html`/`.css`/`.tsx`/`.vue`, 6-state, motion, `ui_gate.py`, `ui_runtime_probe.py` | `skills/frontend/SKILL.md` |
| 5 | Backend (`backend`) | `active` | API, RFC 9457, BOLA, locks, idempotency, SSRF, `be_gate.py` | `skills/backend/SKILL.md` |
| 6 | Storage (`storage`) | `active` | SQL, Postgres, SQLite, indexes, PITR, migrations, `db_gate.py` | `skills/storage/SKILL.md` |
| 7 | AI / RAG (`ai`) | `active` | chunking, retrieval, context budget, evals, `ai_gate.py` | `skills/ai/SKILL.md` |
| 8 | Security (`security`) | `active` | AppSec, OWASP, crypto, key, rotation, JWT/HMAC, CORS, SSRF, GHA pin, MCP, `sec_gate.py` | `skills/security/SKILL.md` |
| 9 | QA & Testing (`testing`) | `active` | unit/integration, fault injection, contract, `test_gate.py` | `skills/testing/SKILL.md` |
| 10 | DevOps (`release`) | `active` | CI/CD, SemVer, CHANGELOG, SLSA, canary, `rel_gate.py` | `skills/release/SKILL.md` |
| 11 | Docs (`docs`) | `active` | `docs/**`, `README`, `SKILL.md`, drift, `doc_gate.py` | See `docs-*` below |

## `docs-*` Sub-Routing (Pick One)
| Need | Skill Entry |
|---|---|
| Bootstrap `docs/` topology | `skills/docs-init/SKILL.md` |
| Multi-doc updates / index sync / fast path | `skills/docs-orchestrator/SKILL.md` |
| Update one assigned leaf doc | `skills/docs-worker/SKILL.md` |
| Read-only review (`Writer != Reviewer`) | `skills/docs-reviewer/SKILL.md` |
| Bidirectional drift audit (`Docs <-> Code`) | `skills/docs-audit/SKILL.md` |

## Cross-Domain Clusters
When spanning >2 domains (full-stack, AI/RAG, hotfix, security, desktop IPC, arch split), keep 1–2 skills per phase and load `skills/router/references/cross-domain-clusters.md`.

## Operating Guardrails (Precedence & Scale)
1. **Precedence**: `User explicit decision + Project rules > Skill templates`. Never invent unrequested RBAC/multi-tenant/capacity/owners; mark non-blocking unknowns `[UNKNOWN]`.
2. **Scale-Matched Entry**: Q&A, localized edit, or decided spec bypasses discovery/PRD/arch and `docs-orchestrator`+`reviewer` splits.
3. **Opt-In Docs**: Never force `INDEX.md`, `failures.md`, or `doc_gate` blocking on repos without `docs/INDEX.md`.
4. **Honest Claims**: Report `Verified (command/runtime)` vs `Implemented` vs `Unverified`; `gate PASS != fact/E2E verified`.
