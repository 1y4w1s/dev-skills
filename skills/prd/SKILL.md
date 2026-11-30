---
name: prd
description: Product discovery, scope boundaries, Non-Goals, multi-tenant RBAC policy, product module capability map (CAP-xx), and observable Expected Behavior Matrices (PRD-xx) with a strict Zero-Fabrication gate.
---

# Product & PRD Skill (`prd`)

## Ownership & Precedence
- **Owns**: Problem statement, release cut, explicit Non-Goals, actor/multi-tenant RBAC policy matrix, Product Module Capability Map (`CAP-xx`, business owner only), Observable Expected Behavior Matrix (`PRD-xx`), and traceable acceptance criteria.
- **Does NOT own**: Tech stack ADRs, C4 component topology, database schema or table-level single-writer ownership, or transport retry/circuit-breaker mechanics (hand off to `arch`).
- **Precedence & Conflicts**: Follows `skills/router/SKILL.md` §5; genuine `prd`/`arch` conflicts log an `OQ-xx` and escalate to the human Owner.

## Zero-Fabrication & Open-Questions Gate (Hard Rule)
- **Never invent unconfirmed facts**: Do not fabricate business rules, tenant/auth policies, user/data scale, existing company stack/ERP constraints, SLA/compliance targets, or external integrations.
- **Isolate unknowns explicitly**: Record every missing fact in `## Open Questions` (schema in `references/scope-and-modules.md`) and do not lock blocked decisions until the owner confirms. Never write literal `TBD`, `TODO`, or `[待补]` (use `Unconfirmed` / `待确认` inside `Open Questions`).

## Progressive Reference Loading (Load Only What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Problem, Non-Goals, `Open Questions` schema, `CAP-xx` map, multi-tenant RBAC & uniqueness | `skills/prd/references/scope-and-modules.md` |
| `PRD-xx` Expected Behavior Matrix, 4 negative columns, `L3C-PRD-01..05` | `skills/prd/references/behavior-matrix.md` |

## Persistence & Verification
- `prd` is the sole content author for `docs/plans/<slug>-prd.md` (`doc_type: plan`, `status: draft | proposed | active`, `lang`, `source_files: []` for greenfield or baseline paths for brownfield).
- Pre-register the doc in `docs/INDEX.md` (via `docs-orchestrator`), run `python scripts/doc_gate.py check . --lang <lang>`, and pass independent `docs-reviewer` using `L3C-PRD-01..05` (`Writer != Reviewer`).
