---
name: arch
description: System architecture, tech-stack ADRs, NFR/SLO capacity baselines, C4 boundaries, single-writer data ownership, remote/async BND-xx inventory, schema/API evolution, and L3C-ARCH-01..05 with a Zero-Fabrication gate.
---

# System Architecture Skill (`arch`)

## Ownership & Precedence
- **Owns**: Tech-stack ADRs, NFR/SLO & capacity baselines, C4 container/component boundaries, table/store-level single-writer data ownership, remote/async boundary inventory (`BND-xx`), schema migration & API/event versioning, authz enforcement & audit, observability, env parity, and DR/release rollback.
- **Does NOT own**: Product goals, Non-Goals, or business RBAC policy (reference `PRD-xx` / `CAP-xx` from `prd`).
- **Precedence & Scale Gate**: Follows `skills/router/SKILL.md` (`User+Project > Skill`); log `prd`/`arch` conflicts as `OQ-xx` for Owner sign-off. In `router` `Light` mode or localized edits, skip heavy ADR/C4/`BND-xx` ceremonies and never invent QPS/multi-tenant infra for local/solo projects.
- **Pre-Code Boundary**: During scoping/tradeoff discussions, stay in `arch` (+ `prd` if requirements are open); defer implementation skills (`backend`/`storage`/`security`) and their `references/*.md` until coding begins.

## Zero-Fabrication & Open-Questions Gate (Hard Rule)
- **Physical constraints upfront**: Confirm machine quotas, concurrency baselines, and environment hard limits before drafting capacity or topology.
- **Never invent technical constraints**: Do not fabricate QPS/throughput, P95 latency, data volume, RTO/RPO, existing company stack/ERP lock-in, cloud topology, or compliance mandates.
- **Keep asking; never close early and guess**: While blocking NFR/stack/integration constraints remain unconfirmed, keep interviewing via `skills/prd/references/interview-grill.md` instead of fabricating defaults.
- **Isolate deferred unknowns explicitly**: Record explicitly deferred constraints in `## Open Questions` (schema in `skills/prd/references/scope-and-modules.md`) before locking ADRs or capacity designs. Never write literal `TBD`/`TODO`.

## Progressive Reference Loading (Load Only What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Tech-stack selection, Step 0 sizing gate & `Not When` pruning | `skills/arch/references/tech-stack-selection.md` |
| Tech-stack ADR (incl. hard-constraint evidence rule) & NFR/SLO baseline | `skills/arch/references/tech-stack-adr.md` |
| C4 single-writer, `BND-xx` inventory, migrations, env parity & `L3C-ARCH-01..05` | `skills/arch/references/boundaries-and-failure.md` |

## Persistence & Verification
- `arch` is the sole content author for ADRs (`docs/decisions/adr-<nnn>-<slug>.md`, `doc_type: decision`, `status: proposed | accepted`) and system designs (`docs/architecture/<slug>.md`, `doc_type: architecture`, `status: draft | active`).
- When `docs/INDEX.md` exists (opt-in) or formal ADR governance is requested: pre-register new docs in `docs/INDEX.md` (via `docs-orchestrator`), run `python scripts/doc_gate.py check . --profile adr --lang <lang>` (for ADRs) and `python scripts/handoff_gate.py check --prd <prd> --arch <arch>` (when handing off from PRD), and pass independent `docs-reviewer` using `L3C-ARCH-01..05` (`Writer != Reviewer`).
- Otherwise write the scoped doc directly without forcing `docs/INDEX.md` or reviewer splits.
