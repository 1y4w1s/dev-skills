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
- **Large (E2E / Chaos / Synthetic)**: Full browser journeys (Playwright + `ui_runtime_probe.py`), Toxiproxy/fault injection, post-deploy synthetic probes, and business reconciliation.

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Business traceability, BND-xx, upgrade parity & ops loop | `skills/testing/references/business-traceability-and-contracts.md` |
| Test design, AI anti-cheating isolation & mutation testing | `skills/testing/references/test-design-and-anti-cheating.md` |
| Stateful PBT, DST, chaos/fault injection, hermeticity & flaky governance | `skills/testing/references/stateful-chaos-and-flaky-governance.md` |
| Test linters (Ruff PT/S101, ESLint), test_gate.py & L3C-TEST-01..06 | `skills/testing/references/gates-and-review.md` |

## Deterministic Gate & Independent Review
- **Mandatory Live Upstream Smoke**: Green mocks do NOT prove production readiness. Always report **Mock/Unit PASS** separately from **Real-Environment Live Smoke**; any integration with external LLM, payment, upload/download, or gateway APIs MUST pass at least 1 real end-to-end smoke check verifying required parameters, account enablement, and actual response keys (with owner approval if paid credits apply) before claiming completion.
- Run `python scripts/test_gate.py check <path> --lang <zh-CN|en> --strict-unknown` before handoff (and via `scripts/deliver_gate.py`).
- **No-Python Fallback**: When `test_gate.py` cannot run locally, verify in a container or run native test linters (`eslint-plugin-vitest`/Ruff `PT`) and manually audit assertion presence, hermetic isolation, and live smoke evidence.
- Complete independent read-only zero-spoiler `L3C-TEST-01..06` review (`Writer != Reviewer`, raw diff + original requirement only on high-blast-radius changes, checking regressions, preserved intentional designs, and silent error swallowing) and disclose any unverified runtime or business parity gaps explicitly.
