# Business Traceability, Contracts & Production Closed-Loop

> **Load when**: mapping tests to PRD/CAP/BND-xx invariants, picking Verified Fakes vs Testcontainers, validating Pact/OpenAPI contracts, or reviewing production upgrade/parity and synthetic reconciliation.
> **Do NOT load when**: tuning linter rules or writing local property-based generators.

## 1. Cross-Domain Business Verification Matrix
- **Product (`prd` -> `testing`)**: Trace every `CAP-xx` and `PRD-xx` flow to explicit business invariants (money conservation, state machine transitions, RBAC deny matrix). Never mirror-bug tests from existing implementation code.
- **UX / Frontend (`ux-design` / `frontend`)**: Exercise critical user journeys in real browsers (Playwright + `ui_runtime_probe.py`), asserting `6-state` error feedback, role/label locators, and persistence across reloads.
- **Contract-Disabled Controls**: When a product contract intentionally disables an action (e.g., serial execution lock), do not flag the disabled control itself as a bug; verify both user-facing reason/in-flight feedback and terminal-state recovery (success, failure, cancel, reload) alongside server-side enforcement.
- **Arch / Backend (`arch` / `backend`)**: For every `BND-xx` boundary, verify contract schema, concurrent idempotency (duplicate requests/webhooks), and fail-closed degradation.
- **Storage (`storage`)**: Rehearse migrations from a previous-release schema snapshot with real-shape data (never empty-DB `CREATE` only) and run quantified parity checks (rows, amounts, checksums).
- **Security (`security`)**: Pair every auth/input-boundary feature with negative tests (cross-tenant BOLA/IDOR, SSRF redirect/IPs, invalid input rejection).

## 2. Verified Fakes, Testcontainers & Contract Testing
- **Fidelity Hierarchy (Google)**: `Real > Verified Fake > Stub > Interaction Mock`. Ban mocking core value objects or the system under test.
- **Verified Fakes**: Any in-memory fake (SQLite/memory queue) MUST pass the exact same public-interface contract test suite as the real dependency in CI nightly builds.
- **Testcontainers Production Rules**: Use Singleton containers (per suite, not per test); never enable `withReuse(true)` in CI; set `TESTCONTAINERS_RYUK_DISABLED=true` only on restricted CI runners with own cleanup.
- **Contract Gates**: Use consumer-driven contracts (Pact Matrix + `pact-broker can-i-deploy`) and OpenAPI/GraphQL schema fuzzing (Schemathesis with `ignored_auth` and bounded `--max-examples`).

## 3. Production Closed-Loop (Beyond CI Green)
- **Synthetic Canary Probes**: After deploy, execute at least one authenticated, non-destructive business workflow (read/write-sandbox) rather than static /version checks.
- **Business Reconciliation**: Schedule and verify parity jobs across replicas, caches, and financial/ledger tables in production.
- **Intent Consistency (Beyond Ledger Parity)**:
  - Two ledgers matching dollar-for-dollar proves record consistency, not that the user wanted every transaction; pair reconciliation checks with an **intent-to-side-effect** trace (`intent -> request IDs -> jobs -> charges/refunds`).
  - Include a negative case where a single accidental double-trigger sends **two distinct request/idempotency keys** for the same intent, and a positive control where an explicit "run a second version with the same inputs" request MUST succeed (never permanently ban identical payloads).
- **Incident-to-Test Loop (Beyonce Rule)**: Every production postmortem must produce a permanent regression test reproducing the failure mechanism and its killswitch/recovery path.
