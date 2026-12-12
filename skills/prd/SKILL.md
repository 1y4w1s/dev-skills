---
name: prd
description: Product discovery, scope boundaries, Non-Goals, multi-tenant RBAC policy, product module capability map (CAP-xx), observable Expected Behavior Matrices (PRD-xx), and Business Invariants (INV-xx) with a strict Zero-Fabrication gate.
---

# Product & PRD Skill (`prd`)

## Ownership & Precedence
- **Owns**: Problem statement, release cut, Non-Goals, actor/multi-tenant RBAC policy, Capability Map (`CAP-xx`), Expected Behavior Matrix (`PRD-xx`), Business Invariants (`INV-xx`), cross-role sign-off, acceptance criteria.
- **Does NOT own**: Tech stack ADRs, C4 topology, DB schema/single-writer ownership, or transport retry/CB mechanics (hand off to `arch`).
- **Precedence & Scale Gate**: `User + Project > Skill`; log genuine `prd`/`arch` conflicts as `OQ-xx`. Skip `prd` templates for Q&A, localized edits, or decided specs; in `router` `Light` mode keep only Goal, Non-Goals, and `Open Questions`.
- **Pre-Code Boundary**: Stay in `prd`/`arch` until coding begins (do not pull `backend`/`frontend`/`storage`/`security` references early); lock user workflow states and rollback paths before UI work (never derive UI forms 1:1 from DB schemas).

## Zero-Fabrication & Open-Questions Gate (Hard Rule)
- **Physical constraints upfront**: confirm machine quotas, concurrency baselines, and env hard limits before proposing capacity or rollout scope.
- **Never invent unconfirmed facts**: do not fabricate business rules, tenant/auth policies, scale, company stack/ERP constraints, SLAs, or external integrations.
- **Keep asking; never close early**: while blocking unknowns remain, continue focused questioning via `references/interview-grill.md` instead of guessing.
- **Isolate deferred unknowns**: only when Owner defers an item, record it in `## Open Questions` (`references/scope-and-modules.md`) and never lock blocked decisions. Ban literal `TBD`/`TODO`/`[待补]` (use `Unconfirmed` / `待确认`).

## Progressive Reference Loading (Load Only What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Ambiguous requirements or unresolved blocking `OQ-xx` | `skills/prd/references/interview-grill.md` |
| Problem, Non-Goals, `Open Questions` schema, `CAP-xx` map, RBAC & uniqueness | `skills/prd/references/scope-and-modules.md` |
| `PRD-xx` Expected Behavior Matrix, `INV-xx` Invariants & `L3C-PRD-01..05` | `skills/prd/references/behavior-matrix.md` |

## Persistence & Verification
- `prd` authors `docs/plans/<slug>-prd.md` (`doc_type: plan`, `status: draft | proposed | active`, `lang`, `source_files: []` or baseline paths).
- Only when `docs/INDEX.md` exists (opt-in) or formal PRD governance is requested: pre-register in `docs/INDEX.md` (`docs-orchestrator`), run `python scripts/doc_gate.py check . --profile prd --lang <lang>`, and pass `docs-reviewer` (`L3C-PRD-01..05`, `Writer != Reviewer`). Otherwise write the scoped spec directly.
