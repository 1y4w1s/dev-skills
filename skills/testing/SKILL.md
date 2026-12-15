---
name: testing
description: QA and testing engineering skill covering business invariant traceability, contract and upgrade testing, AI anti-cheating isolation, diff-scoped mutation testing, stateful property and chaos testing, flaky governance, test_gate.py, and L3C-TEST-01..06.
---

# QA & Testing Skill (`testing`)

## Ownership & Cross-Domain Business Link
- **Owns**: Test strategy, business-invariant traceability, verified fakes/Testcontainers, contract tests, mutation & property-based tests, chaos/fault injection, hermetic isolation, flaky governance, `test_gate.py`, and `L3C-TEST-01..06`.
- **Cross-Domain Linkage**: Trace `PRD-xx`/`CAP-xx` from `prd`, `6-state`/E2E flows from `frontend`/`ux-design`, `BND-xx` boundaries from `arch`/`backend`, data upgrades & parity from `storage`, and negative security cases from `security`.
- **Precedence**: `Business Invariant & Anti-Cheating Isolation > Real-Dependency Fidelity > Determinism & Hermeticity > Speed`.

## Mandatory Test Size Tiering (Google Standard)
- **Small (Unit / Property) < 100ms**: Single process, no network, no blocking sleep, no real filesystem outside tmp. Use property-based tests (`Hypothesis` / `fast-check`) for parsers, state machines, and retry/idempotency invariants.
- **Medium (Integration / Contract)**: Single host/localhost only. Use Testcontainers, Verified Fakes, schema/migration upgrade replays, and Pact/Schemathesis contracts.
- **Large (E2E / Chaos / Synthetic)**: Full browser journeys (Playwright + `ui_runtime_probe.py`; probe installed local browsers/versions before downloading new runtimes), Toxiproxy/fault injection, post-deploy synthetic probes, and business reconciliation.

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Business traceability, BND-xx, upgrade parity & ops loop | `skills/testing/references/business-traceability-and-contracts.md` |
| Test design, AI anti-cheating isolation & mutation testing | `skills/testing/references/test-design-and-anti-cheating.md` |
| Stateful PBT, DST, chaos/fault injection, hermeticity & flaky governance | `skills/testing/references/stateful-chaos-and-flaky-governance.md` |
| Test linters (Ruff PT/S101, ESLint), test_gate.py & L3C-TEST-01..06 | `skills/testing/references/gates-and-review.md` |

## Deterministic Gate & Independent Review
- **Mock vs. Live Boundary (L3c review)**: report **Mock/Unit PASS** separately from **Real-Environment Live Smoke** (see `skills/release/SKILL.md` for pre-ship live upstream checks, or mark `NOT_VERIFIED`).
- **Bridge/Proxy/Worker Runtime Rule**: diffs touching API routes, frontend fetch bridges/proxies, or compiled Worker/bundle entrypoints cannot be reported `Verified` from mocked unit tests + `build` PASS alone—attach ≥1 real-route/real-process status check or mark `NOT_VERIFIED: bridge/runtime`.
- **Scan Triage Before Filing**: manually verify static-scanner findings before treating them as defects; record why each false positive is excluded and act only on reproducible hits.
- Run `python scripts/test_gate.py check <path> --lang <zh-CN|en> --strict-unknown` before handoff (and via `scripts/deliver_gate.py`); if Python is unavailable, audit native test linters (`eslint-plugin-vitest`/Ruff `PT`) and hermetic isolation manually.
- Run `L3C-TEST-01..06` (`Writer != Reviewer`) on `Production`/high-blast-radius changes; otherwise pair `test_gate.py` with explicit disclosure of `NOT_VERIFIED` runtime or business-parity gaps.
