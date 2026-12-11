---
name: prd
description: Product discovery, scope boundaries, Non-Goals, multi-tenant RBAC policy, product module capability map (CAP-xx), observable Expected Behavior Matrices (PRD-xx), and Business Invariants (INV-xx) with a strict Zero-Fabrication gate.
---

# Product & PRD Skill (`prd`)

## Ownership & Precedence
- **Owns**: Problem statement, release cut, explicit Non-Goals, actor/multi-tenant RBAC policy matrix, Product Module Capability Map (`CAP-xx`, business owner only), Observable Expected Behavior Matrix (`PRD-xx`), Business Invariants / State / Permission / Money Matrix (`INV-xx`), cross-role sign-off, and traceable acceptance criteria.
- **Does NOT own**: Tech stack ADRs, C4 component topology, database schema or table-level single-writer ownership, or transport retry/circuit-breaker mechanics (hand off to `arch`).
- **Precedence & Conflicts**: Follows `skills/router/SKILL.md` §5 and Operating Guardrails (`User explicit decision + Project rules > Skill templates`); genuine `prd`/`arch` conflicts log an `OQ-xx` and escalate to the human Owner.
- **Scale & Opt-In Gate**: Skip `prd` discovery/templates for Q&A, localized edits, or already-decided specs; in `router` `Light` mode, keep only Goal, Non-Goals, and `Open Questions` (skip `CAP-xx`/`PRD-xx`/multi-tenant RBAC ceremonies). Pre-registering `docs/INDEX.md`, `doc_gate.py --profile prd`, and `docs-reviewer` apply only on `docs/INDEX.md` opt-in or formal multi-role PRDs.
- **Pre-Code Boundary**: During pre-code planning/scoping, stay in `prd`/`arch` and do not pull implementation skills (`backend`/`frontend`/`storage`/`security`) or their `references/*.md` until coding begins; lock user workflow states and rollback paths before UI work (never derive UI forms 1:1 from DB schemas).

## Zero-Fabrication & Open-Questions Gate (Hard Rule)
- **Physical constraints upfront**: Confirm machine quotas, concurrency baselines, and environment hard limits before proposing capacity or rollout scope.
- **Never invent unconfirmed facts**: Do not fabricate business rules, tenant/auth policies, user/data scale, existing company stack/ERP constraints, SLA/compliance targets, or external integrations.
- **Keep asking; never close early and guess**: While blocking unknowns remain, continue focused questioning via `references/interview-grill.md` instead of prematurely drafting with silent assumptions.
- **Isolate deferred unknowns explicitly**: Only when the Owner explicitly defers an item, record it in `## Open Questions` (schema in `references/scope-and-modules.md`) and never lock blocked decisions. Never write literal `TBD`, `TODO`, or `[待补]` (use `Unconfirmed` / `待确认`).

## Progressive Reference Loading (Load Only What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Ambiguous requirements or unresolved blocking `OQ-xx` (iterative grill loop) | `skills/prd/references/interview-grill.md` |
| Problem, Non-Goals, `Open Questions` schema, `CAP-xx` map, multi-tenant RBAC & uniqueness | `skills/prd/references/scope-and-modules.md` |
| `PRD-xx` Expected Behavior Matrix, `INV-xx` Invariants & Sign-off Matrix, `L3C-PRD-01..05` | `skills/prd/references/behavior-matrix.md` |

## Persistence & Verification
- `prd` is the sole content author for `docs/plans/<slug>-prd.md` (`doc_type: plan`, `status: draft | proposed | active`, `lang`, `source_files: []` for greenfield or baseline paths for brownfield).
- When `docs/INDEX.md` exists (opt-in) or formal PRD governance is requested: pre-register the doc in `docs/INDEX.md` (via `docs-orchestrator`), run `python scripts/doc_gate.py check . --profile prd --lang <lang>`, and pass independent `docs-reviewer` using `L3C-PRD-01..05` (`Writer != Reviewer`). Otherwise write the scoped spec directly without forcing `docs/INDEX.md` or reviewer splits.
