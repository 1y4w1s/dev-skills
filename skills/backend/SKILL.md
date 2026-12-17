---
name: backend
description: "Language-agnostic backend engineering (Python/Go/TS/JVM/Rust): 3 tiers, subtraction, API contracts, concurrency, I/O resilience, operability, be_gate.py, L3C-BE-01..06."
---

# Backend & Concurrency Skill (`backend`)

## Ownership & Precedence
- **Owns**: Clean-code subtraction, API/DTO/error contracts, AuthZ/tenant checks, concurrency/idempotency/jobs, I/O & file safety, operability, `scripts/be_gate.py`, `L3C-BE-01..06`.
- **Split**: `arch` owns `BND-xx`/topology; `storage` owns schema/migrations/`db_gate.py`; `security` owns crypto/JWT/CORS/`sec_gate.py`.
- **Precedence**: `Data Integrity & Fail-Closed Security > Tier-Scoped Reliability & Resource Bounds > Subtraction > Micro-Optimization`.

## Tier Selection (`Declared Tier: 1 | 2 | 3`: `Light` -> Tier 1, `Production` -> Tier 2/3)
| Tier | Target Unit | Required Floor | Exempt |
|---|---|---|---|
| **Tier 1 · Solo** | CLI, local script, desktop backend, single-user SQLite | Input checks, atomic writes, bounded timeouts, Fail-Closed errors, subtraction | Distributed locks, Outbox, multi-instance state, rate-limit gateways |
| **Tier 2 · Single-Service** | Modular monolith Web/SaaS backend | Tier 1 + RFC 9457, DTO allowlists, BOLA/tenant, optimistic locking, idempotency keys, durable queues, `/health`, graceful shutdown | Microservices, consensus, Saga orchestrators |
| **Tier 3 · Multi-Tenant** | Multi-instance clusters, ERP/payment callbacks | Tier 2 + Single-Flight/jitter, Fencing Tokens, Full-Jitter + retry budget, deadline propagation, Outbox, pool isolation | Default monolith unless `arch` ADR requires split |

## Mandatory Pre-Edit Invariants (High-Leverage Priors Only)
- **Canonical Validation & Non-SQL Idempotency**: share one canonical validation schema across handlers/workers; scope cache/queue/in-memory dedup keys by `user_id`/`tenant_id` (never bare global keys).
- **Minimal Lock Granularity & No DB-Tx Remote I/O**: never hold DB transactions or coarse global locks across slow network/LLM I/O; verify who pays UX cost before adding locks or rate limits.
- **Post-Write Delegation**: mechanical checks (SSRF redirects/IPs, HTTP/subprocess timeouts, batch per-item isolation, raw traceback/quota egress, SQL idempotency/RLS) are enforced deterministically by `deliver_gate.py` + `vibecheck` — do not duplicate checklists here.

## Lazy-Loaded References
- `references/clean-code-and-subtraction.md` — anti-bloat, replace-not-accumulate, Slopsquatting, test proportion.
- `references/api-and-error-contracts.md` — API contracts, BOPLA/BOLA, Fail-Closed, money/timezone, pagination, ReDoS.
- `references/concurrency-and-jobs.md` — races, locking, idempotency, webhooks, cache stampede, queues, cron, outbox.
- `references/io-resilience-and-bounds.md` — DB-tx I/O ban, timeouts, retries/CB, SSRF, SSE/WS, atomic files, N+1, process-group kill, media edge cases.
- `references/operability-and-review.md` — startup Fail-Fast, logs/PII, `/health` vs `/ready`, shutdown, `L3C-BE-01..06`.

## Post-Edit Gates & Review
- Run `python scripts/deliver_gate.py check <path>` (orchestrates `be_gate.py`, native linters, and optional `--with-vibecheck`; standalone fallback: `python scripts/be_gate.py check <path> --lang <python|ts|go|rust> --strict-unknown`). If Python is unavailable, report `Unverified (missing python)` in `L3C-BE-06`.
- Run `L3C-BE-01..06` (`Writer != Reviewer`) on `Production`/`--review`; otherwise pair gate output with the 3-line summary (`Changed`, `NOT_VERIFIED`, `Tradeoffs`) + `Declared Tier`.
