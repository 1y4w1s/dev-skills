---
name: backend
description: Language-agnostic backend engineering (Python/Go/TS/JVM/Rust) with 3 proportionality tiers, clean-code subtraction, API contracts, concurrency, I/O resilience, operability, be_gate.py, and L3C-BE-01..06.
---

# Backend & Concurrency Skill (`backend`)

## Ownership & Authoritative Split
- **Owns**: Code-level backend execution: clean-code subtraction, API/DTO/error contracts, handler AuthZ/tenant checks, concurrency/idempotency/jobs, I/O & file safety, operability, `scripts/be_gate.py`, and `L3C-BE-01..06`.
- **Split**: `arch` owns `BND-xx`/topology; `#6 storage` owns schema/indexes/migrations/`db_gate.py`; `#8 security` owns AppSec/crypto/JWT/CORS/MCP/`sec_gate.py` (escalate conflicts via `OQ-xx`).
- **Precedence**: `Data Integrity & Fail-Closed Security > Tier-Scoped Reliability & Resource Bounds > Clean-Code Subtraction > Micro-Optimization` (`skills/router/SKILL.md` §5).

## Mandatory Tier Selection (Per Deployable Unit)
Record `Declared Tier: 1 | 2 | 3` in PR/handoff/ADR per deployable unit:

| Tier | Target Unit | Required Floor | Exempt |
|---|---|---|---|
| **Tier 1 · Solo** | CLI, local script, desktop backend, single-user SQLite | Input checks, atomic writes, bounded timeouts, Fail-Closed errors, subtraction | Distributed locks, Outbox, multi-instance state, rate-limit gateways |
| **Tier 2 · Single-Service** | Modular monolith Web/SaaS backend | Tier 1 + RFC 9457, DTO allowlists, BOLA/tenant, optimistic locking, idempotency keys, durable queues, honest `/health`, graceful shutdown | Microservices, distributed consensus, Saga orchestrators |
| **Tier 3 · Multi-Tenant** | Multi-instance clusters, ERP/payment callbacks | Tier 2 + Single-Flight/jitter, Fencing Tokens, Full-Jitter + retry budget, deadline propagation, Outbox, pool isolation | Default monolith unless `arch` ADR requires split |

## Progressive Reference Loading
| Task Facet | Load Reference |
|---|---|
| Anti-defensive-bloat, replace-not-accumulate, Slopsquatting, test proportion | `skills/backend/references/clean-code-and-subtraction.md` |
| API contracts, BOPLA/BOLA, Fail-Closed, money/timezone, pagination, ReDoS | `skills/backend/references/api-and-error-contracts.md` |
| Races, locking, idempotency, webhooks, cache stampede, queues, cron, outbox | `skills/backend/references/concurrency-and-jobs.md` |
| DB-tx I/O ban, timeouts, retries/CB, SSRF, SSE/WS, atomic files, N+1 | `skills/backend/references/io-resilience-and-bounds.md` |
| Startup Fail-Fast, logs/PII, `/health` vs `/ready`, shutdown, `L3C-BE-01..06` | `skills/backend/references/operability-and-review.md` |

## Static Gates & Independent Review
- **Python**: `python scripts/be_gate.py check <path> --lang <lang> --strict-unknown` + `ruff check`.
- **Non-Python** (record `be_gate.py: N/A — <lang>` in `L3C-BE-06`): **Go** (`golangci-lint run`, `go vet ./...`), **Node/TS** (`eslint`, `tsc --noEmit`), **Java/Kotlin** (`SpotBugs`/`Error Prone`), **Rust** (`cargo clippy --all-targets -- -D warnings`, `cargo audit`).
- Complete independent `L3C-BE-01..06` review (`Writer != Reviewer`) with `Declared Tier`.
