# Expected Behavior Matrix (`PRD-xx`) & `L3C-PRD-01..05`

> **Load when**: writing observable `PRD-xx` flows with the 4 negative columns, state transitions, or running `L3C-PRD-01..05` review (`prd`).
> **Do NOT load when**: interviewing ambiguous ideas before scope is clear (use `interview-grill.md`) or writing ADRs (`arch`).

## 1. Observable Business Behavior Matrix
- Keep rows at the **observable business behavior** level (what actors observe and what invariants hold). Do not specify HTTP retry backoff, SQL isolation levels, or queue mechanics (`arch` owns those).
- Split all four negative categories into dedicated columns. Use `N/A — <concrete scope reason>` only when genuinely inapplicable (e.g., `N/A — public unauthenticated read`).
- **Fail-Closed & No Fake-Data Fallback**: Authz and state-mutating failures MUST fail closed; downstream failures MUST surface explicit error or partial/degraded state — never silently return fabricated or empty data as if the call succeeded.

| Req ID | Module / Flow | Precondition & State | Happy Path | Authz / Tenant Failure | Input / State Failure | Concurrency / Duplicate | Downstream Failure & Recovery | Verification Level & Pass Threshold |
|---|---|---|---|---|---|---|---|---|
| `PRD-01` | Order Submit (`CAP-01`) | Draft order with >= 1 item | Order transitions `draft -> submitted`; returns confirmation ID | Non-member or cross-tenant actor denied; zero state change | Empty cart or invalid state rejected with field error | Duplicate submit returns original order; zero double charge | Payment timeout holds `pending_payment`; user can retry safely | `integration` + `e2e`: 0 duplicate orders across 2x concurrent submits |

## 2. State Transitions & Legacy Mapping
- List allowed and forbidden transitions for core business entities (e.g., `draft -> pending_approval -> approved -> settled`).
- **Brownfield / Replacement Systems**: Include a business-semantic mapping from legacy status codes to new states (or log an `OQ-xx` if legacy codes are unverified).

## 3. Verifiable `L3C-PRD-01..05` Review Protocol (`Writer != Reviewer`)
Used by `docs-reviewer` as the single review gate for PRDs. `VERDICT: PASS` requires all 5 checks to PASS (`0 FAIL`):

| Check ID | Audit Criterion | PASS Bar | FAIL Trigger |
|---|---|---|---|
| `L3C-PRD-01` | Zero-Fabrication & Open Questions | Every unconfirmed rule, scale, or constraint sits in `## Open Questions` with Owner & Blocked Decision; zero `TBD`/`TODO` | Any invented rule, silent assumption, or stray placeholder |
| `L3C-PRD-02` | Scope & Non-Goals | Problem, release cut, and >= 3 concrete Non-Goals stated; zero `CAP-xx` or `PRD-xx` item overlaps a listed Non-Goal | Missing Non-Goals or capability contradicting Non-Goals |
| `L3C-PRD-03` | Capability, RBAC & Key Scope | Every module has `CAP-xx` + Non-Responsibility; RBAC defines tenant scope, deny behavior, platform support (if any), and business-key uniqueness | Missing non-responsibility, missing tenant/impersonation boundary, or DB table ownership leaked into PRD |
| `L3C-PRD-04` | Behavior Matrix & Fail-Closed | Every `PRD-xx` fills Happy Path + all 4 negative columns (or justified `N/A — <reason>`); zero silent fake-data fallbacks | Empty negative cell, silent fallback on failure, or transport/DB mechanics leaked into PRD |
| `L3C-PRD-05` | Verification Traceability | Every `PRD-xx` names a verification level (`unit`/`contract`/`integration`/`e2e`/`manual-audit`) and a numeric or boolean pass threshold | Vague acceptance ("works properly") or missing level/threshold |

**Reviewer Output Format**: `VERDICT: PASS` or `VERDICT: FAIL`, followed by `| Check ID | Status | Evidence (file:line) | Fix |`.
