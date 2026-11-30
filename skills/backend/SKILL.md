---
name: backend
description: Language-agnostic backend engineering skill (Python/Go/TS/JVM/Rust) with 3 proportionality tiers per deployable unit, clean-code subtraction, API/error contracts, concurrency/jobs, I/O resilience, operability, be_gate.py (Python AST), and L3C-BE-01..06.
---

# Backend & Concurrency Skill (`backend`)

## Ownership & Authoritative Split
- **Owns**: Code-level backend execution across all languages: clean-code subtraction, API/DTO/error contracts, handler-level AuthZ/tenant checks, concurrency/locking/idempotency/jobs, external I/O & local file safety, operability, `scripts/be_gate.py` (Python AST), and `L3C-BE-01..06`.
- **Authoritative Split (Zero Dual-Authority)**: `arch` owns BND-xx timeout/retry/circuit-breaker policy & system topology; `#6 storage` owns DB schema, isolation levels, indexes, and SQL migrations; `#8 security` owns cryptography, OAuth/OIDC internals, and deep AppSec. `backend` enforces code-level execution baselines and defers policy conflicts via `OQ-xx`.
- **Precedence**: Follows `skills/router/SKILL.md` §5 (`Data Integrity & Fail-Closed Security > Tier-Scoped Reliability & Resource Bounds > Clean-Code Subtraction > Micro-Optimization`).

## Mandatory Tier Selection (Declare Per Deployable Unit)
Record `Declared Tier: 1 | 2 | 3` in the PR/handoff/ADR **per deployable unit** (a monorepo with a local CLI + multi-tenant API declares Tier 1 for the CLI and Tier 3 for the API):

| Tier | Target Deployable Unit | Required Floor | Explicitly Exempt |
|---|---|---|---|
| **Tier 1 · Local / Solo** | Personal CLI, local script, desktop backend, single-user SQLite | Input boundary checks, atomic file writes, bounded timeouts, Fail-Closed errors, clean-code subtraction | Distributed locks, Outbox, multi-instance state, rate-limit gateways |
| **Tier 2 · Single-Service** | Standard modular monolith Web/SaaS backend | Tier 1 + RFC 9457 errors, DTO allowlists, BOLA/tenant checks, optimistic locking, idempotency keys, short-task vs durable-queue split, honest `/health`, graceful shutdown | Microservices, distributed consensus, Saga orchestrators |
| **Tier 3 · Multi-Tenant / High-Concurrency** | Multi-instance clusters, external ERP/payment callbacks, high contention | Tier 2 + Single-Flight/cache jitter, Fencing Tokens, single-layer Full-Jitter + retry budget, deadline propagation, Transactional Outbox, pool isolation | Default modular monolith unless `arch` ADR proves split required |

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Task Facet | Load Reference |
|---|---|
| Anti-defensive-bloat, clean code, replace-not-accumulate, Slopsquatting, test proportion | `skills/backend/references/clean-code-and-subtraction.md` |
| API contracts, BOPLA/BOLA, Fail-Closed, money/timezone, pagination, ReDoS | `skills/backend/references/api-and-error-contracts.md` |
| Races, locking, idempotency, webhooks, cache stampede, queues, cron, outbox | `skills/backend/references/concurrency-and-jobs.md` |
| DB-tx I/O ban, timeouts, retries/circuit-breakers, SSRF, SSE/WS, atomic files, N+1 | `skills/backend/references/io-resilience-and-bounds.md` |
| Startup Fail-Fast, structured logs/PII, `/health` vs `/ready`, shutdown, `L3C-BE-01..06` | `skills/backend/references/operability-and-review.md` |

## Static Gates by Language & Independent Review
- **Python**: `python scripts/be_gate.py check <path> --lang <lang> --strict-unknown` + `ruff check` (enforced in CI).
- **Non-Python** (record `be_gate.py: N/A — <lang>` in `L3C-BE-06` and run the native gate): **Go** (`golangci-lint run`, `go vet ./...`), **Node/TS** (`eslint`, `tsc --noEmit`), **Java/Kotlin** (`SpotBugs`/`Error Prone`), **Rust** (`cargo clippy --all-targets -- -D warnings`, `cargo audit`).
- Complete independent `L3C-BE-01..06` review (`Writer != Reviewer`) with explicit `Declared Tier` before handoff.
