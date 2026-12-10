# C4 Boundaries, `BND-xx` Inventory, Cross-Cutting & `L3C-ARCH-01..05`

> **Load when**: defining C4 containers, single-writer table ownership, `BND-xx` remote boundaries, migrations, or running `L3C-ARCH-01..05` review (`arch`).
> **Do NOT load when**: drafting product scope (`prd`) or implementing handler code without architecture changes (`backend`).

## 1. C4 Containers/Components, `CAP-xx` Coverage & Single-Writer Ownership
- Map C4 Context -> Containers -> Components with explicit dependency direction (no circular dependencies). Every `CAP-xx` from the PRD MUST map to >= 1 owning C4 component.
- **Single-Writer & SoR Rule**: Every mutable table/store has **exactly one** writing component; for external systems (e.g., ERP/CRM), declare the system-level Source of Record (SoR).

| Table / Store / Entity | Single-Writer Component / SoR | Read Consumers | Cross-Boundary Access |
|---|---|---|---|
| `orders`, `order_items` | Order Module (`CAP-01`, Local SoR) | Billing, Reporting | Sync query API / `order.confirmed` event |

## 2. Remote / Async Boundary Inventory (`BND-xx`) & Failure Mechanics
- Enumerate **every** remote, IPC, async, and external dependency in one inventory table (never omit third-party/ERP calls).
- **Scope Rule**: Timeouts, bounded retries with backoff/jitter, and circuit breakers apply strictly to remote/IPC/async boundaries (`BND-xx`) — never wrap in-process modular monolith function calls in artificial network retries.
- **Fail-Closed & Idempotency Classes**: Never silently return mock/empty data on dependency failure. Classify each `BND-xx` as (a) **State-mutating write** (`idempotency_key` + unique constraint/outbox), (b) **Read-only projection/notification** (at-least-once + consumer dedupe), or (c) **Non-compensable external side effect** (explicit reconciliation job + ops runbook).
- **Unknown Submit Outcome**: Never roll back an ambiguous/unknown external submit to a retryable failure or trip provider cooldown; persist the unknown state for idempotent reconciliation.

| BND-ID | Caller -> Target | Protocol / Versioning | Timeout & Retry | Idempotency / Reconciliation Class | Failure Behavior |
|---|---|---|---|---|---|
| `BND-01` | Order -> ERP API | HTTPS `/v1` JSON | 3s, 2x exp backoff + jitter | Non-compensable -> nightly reconciliation + runbook | Hold `pending_sync`; alert Ops |

## 3. Enterprise Cross-Cutting Checkpoints (Address All or Mark `N/A — <scope reason>`)
- **Schema Evolution & Data Migration (Cross-Link to `#6 storage`)**: `expand -> backfill -> dual-read/verify -> cutover -> contract`, cutover rollback path, legacy-to-new state mapping, and **quantified parity sign-off** (row/amount/hash parity + Owner).
- **Storage Safety Floor (Cross-Link to `#6 storage`)**: never ship unguarded destructive DDL (`DROP TABLE`/`DROP COLUMN`/`TRUNCATE`) alongside live readers; bound DDL locks (`lock_timeout` / `statement_timeout`), batch large backfills, and enforce atomic writes (`temp + fsync + replace` or single DB transaction).
- **API & Event Evolution**: Versioning scheme, backward-compatibility window, deprecation policy, event ordering, DLQ, and replay strategy.
- **Authz Enforcement & Audit**: Enforcement point (gateway / service / tenant-scoped query filter) + immutable audit trail for sensitive/admin/impersonation actions.
- **Observability, Env Parity & DR/Rollback**: `request_id`/`correlation_id`, PII log redaction, SLO alerts/runbook, **dev/CI-to-prod parity** (OS case/path, UTF-8, DB engine constraints), backup restore drill, and release rollback (feature flag / canary).

## 4. Verifiable `L3C-ARCH-01..05` Review Protocol (`Writer != Reviewer`)
Used by `docs-reviewer` as the single review gate for architecture docs & ADRs. `VERDICT: PASS` requires all 5 checks to PASS (`0 FAIL`):

| Check ID | Audit Criterion | PASS Bar | FAIL Trigger |
|---|---|---|---|
| `L3C-ARCH-01` | Zero-Fabrication & Verifiable NFRs | Every `Confirmed` NFR cites Source & Owner; every unconfirmed constraint sits in `## Open Questions` (`OQ-xx`) | Bare `Confirmed` without source/owner, invented QPS/RTO, or stray `TBD`/`TODO` |
| `L3C-ARCH-02` | ADR Rigor (No Strawmen) | Primary choices have ADRs with >= 2 realistic alternatives OR hard-constraint source & Owner + exit cost + reopen trigger | Missing ADR, unverified "company rule" claim, or missing reopen trigger |
| `L3C-ARCH-03` | Single-Writer, `CAP->C4` & `BND-xx` | 100% `CAP-xx` mapped to C4; single writer/SoR per store; `BND-xx` table enumerates all remote/external deps with timeout, retry, idempotency class & fail-closed behavior | Unmapped `CAP-xx`, shared mutable writer, missing external `BND-xx`, or silent mock fallback |
| `L3C-ARCH-04` | Enterprise Cross-Cutting Coverage | Migration (w/ parity sign-off), API/event evolution, authz/audit, observability/env-parity, and DR/rollback specified (or `N/A — <greenfield/single-user reason>`) | Silent omission or vague `N/A — later` |
| `L3C-ARCH-05` | PRD Alignment & Conflict Escalation | References `PRD-xx`/`CAP-xx`; any feasibility/invariant conflict is logged as `OQ-xx` for Owner ruling | Silent contradiction with PRD scope/invariants |

**Reviewer Output Format**: `VERDICT: PASS` or `VERDICT: FAIL`, followed by `| Check ID | Status | Evidence (file:line) | Fix |`.
