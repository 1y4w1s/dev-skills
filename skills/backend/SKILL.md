---
name: backend
description: "Language-agnostic backend engineering (Python/Go/TS/JVM/Rust): 3 tiers, subtraction, API contracts, concurrency, I/O resilience, operability, be_gate.py, L3C-BE-01..06."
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

## Mandatory Hardening Invariants
- **Tenant-Scoped Idempotency**: Include `user_id`/`tenant_id` in every idempotency/dedup key (`DB_GLOBAL_IDEMPOTENCY_KEY`); never use global bare keys.
- **Batch Isolation & Error Persistence**: Isolate batch items (`BE_BATCH_UNISOLATED_LOOP`); catch per-item failures, persist error state to disk/DB, and continue.
- **Subprocess Timeout + SIGKILL**: Set explicit `timeout` on every external subprocess (`BE_SUBPROCESS_NO_TIMEOUT`); kill process group (`SIGKILL`/`taskkill`) on expiry.
- **Egress Sanitization & Quota Split**: Never leak raw tracebacks/upstream bodies (`BE_RAW_ERROR_LEAK`); separate upstream faults (`502`/`503`) from user quota (`402`/`429`, `BE_QUOTA_ERROR_CONFLATION`).
- **Shared Validation Boundary**: HTTP handlers, tools, and workers MUST share one canonical validation schema — never duplicate rules.
- **Audio/Video Devil-Samples**: Test against `rotate=90/270`, WebM/VFR `fps=1000/1`, `<0.05s` EOF fragments, silent inputs, and in-flight cleanup guards.

## Static Gates & Independent Review
- **Python**: `python scripts/be_gate.py check <path> --lang <lang> --strict-unknown` + `ruff check`.
- **No-Python Fallback**: Without Python/gates, run native linters (`tsc --noEmit`, `eslint`, `go vet`, `cargo clippy`) plus manual parity for tenant keys, timeouts, and error sanitization.
- **Non-Python** (record `be_gate.py: N/A — <lang>` in `L3C-BE-06`): **Go** (`golangci-lint run`, `go vet ./...`), **Node/TS** (`eslint`, `tsc --noEmit`), **Java/Kotlin** (`SpotBugs`/`Error Prone`), **Rust** (`cargo clippy --all-targets -- -D warnings`, `cargo audit`).
- Complete independent `L3C-BE-01..06` review (`Writer != Reviewer`) with `Declared Tier`.
