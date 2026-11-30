# Scope, Open Questions, Module Capabilities & RBAC Matrix

> **Load when**: defining problem statement, Non-Goals, `## Open Questions` (`OQ-xx`), `CAP-xx` capability map, or multi-tenant RBAC policy (`prd`).
> **Do NOT load when**: designing database schemas or transport retry mechanics (`arch` / `backend`).

## 1. Zero-Fabrication & `## Open Questions` Canonical Schema
- Never silently assume missing business rules, roles, tenant isolation, pricing/quota limits, compliance rules, or external systems.
- Isolate every unconfirmed fact in `## Open Questions`. Never write literal `TBD`, `TODO`, or `[待补]` anywhere (including inside this table — write `Unconfirmed` or `待确认` to stay clean under `doc_gate.py`):

| OQ-ID | Missing Fact | Blocked Decision | Candidate Default (Unapproved) | Owner |
|---|---|---|---|---|
| `OQ-01` | Tenant isolation model (shared DB vs schema/instance) | RBAC & data residency scope | Shared logical `tenant_id` (unapproved) | Product / Security |

- `Candidate Default (Unapproved)` is a discussion anchor only — never treat it as confirmed or build downstream contracts on it without explicit owner sign-off.

## 2. Problem, Appetite & Non-Goals
- **Problem & Outcome**: State the concrete pain, target actor, and measurable outcome in <= 5 lines.
- **Appetite / Release Cut**: Name what ships in this phase vs what is deferred.
- **Explicit Non-Goals**: List >= 3 concrete exclusions so downstream `arch` and engineering do not gold-plate.

## 3. Product Module Capability Map (`CAP-xx`)
- Define **business capabilities and business owners only**; leave tables and single-writer persistence to `arch`.

| CAP-ID | Product Module | Business Capability | Inputs & Triggers | Observable Outputs | Business Owner | Explicit Non-Responsibility |
|---|---|---|---|---|---|---|
| `CAP-01` | Billing | Issue invoice on order confirmation | Order confirmed event | Invoice record + customer receipt | Finance Ops | Does not process card settlement (`Payment` owns) |

## 4. Multi-Tenant, RBAC & Business-Key Uniqueness
- Define authorization policy before writing flows (use `N/A — single-user local tool` only when confirmed). Include platform operator / support impersonation rows whenever staff can inspect or act on tenant data.
- Explicitly state **uniqueness scope** for key business identifiers (e.g., `order_no` unique per tenant vs globally unique).

| Role | Tenant Scope | Resource | Allowed Actions | Approval / Delegation Rule | Denied / Escalation Behavior |
|---|---|---|---|---|---|
| Tenant Admin | Own tenant only | Workspace & Members | Create, Read, Update, Invite | Dual-approval for billing transfer | Cross-tenant access denied (fail-closed) + audit event |
| Platform Support | Explicit time-boxed grant | Tenant Ticket View | Read-only impersonation | Requires ticket ID + owner consent | Write actions blocked; all views audited |
