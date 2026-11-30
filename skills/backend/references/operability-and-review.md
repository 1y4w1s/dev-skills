# Operability, Honest Health & Verifiable `L3C-BE-01..06`

> **Load when**: configuring startup/shutdown, logging, health endpoints, or performing independent backend code review (`Tier 1`–`Tier 3`).
> **Do NOT load when**: drafting PRD scope (`prd`) or frontend CSS (`ux-design`/`frontend`).

## 1. Startup Fail-Fast & Graceful Shutdown
- **Fail-Fast on missing production config**: validate all required env vars and secrets at startup and exit non-zero immediately if missing — never silently fall back to `"dev-secret"` or hardcoded credentials (`BE_HARDCODED_SECRET_FALLBACK`), and keep `DEBUG` off by default in production.
- **Graceful shutdown (`Tier 2+`)**: handle `SIGTERM`/`SIGINT` by stopping new intake, draining in-flight requests/DB transactions/queue ACKs within a bounded grace period, flushing logs, and closing pools cleanly.

## 2. Structured Logging, Redaction & Retry Visibility
- **PII & secret redaction (`Tier 1+`)**: never log passwords, tokens, cookies, `Authorization` headers, or raw PII.
- **Structured correlation logs (`Tier 2+`)**: emit structured logs carrying `request_id`/`correlation_id`, tenant/actor ID (non-PII), operation name, duration, and error code.
- **Anti-log-storm & retry honesty (`Tier 2+`)**: never emit `INFO`/`DEBUG` logs inside tight per-row loops; emit a dedicated counter for requests succeeding only on retry attempt `> 1` so steady-state decay is never hidden behind green `200`s.

## 3. Honest Health, Liveness & Readiness Probes (`Tier 2+`)
- **Never hardcode `200 OK`**: `/readiness` (or `/health` when single-endpoint) MUST probe real required dependencies (DB ping, critical store) with short timeouts and return `degraded`/non-200 naming failed subsystems when unhealthy.
- **Separate `/liveness` from `/readiness`**: `/liveness` checks only whether the process is wedged/deadlocked (never fails just because an external DB flickered, preventing orchestrators from restart-looping healthy pods).

## 4. Verifiable `L3C-BE-01..06` Review Protocol (`Writer != Reviewer`)
An independent reviewer audits backend changes against all 6 checks scoped to the declared Tier. Mark genuinely inapplicable checks `N/A — <concrete Tier/language/scope reason>` (vague `N/A — later` = `FAIL`). `VERDICT: PASS` requires `0 FAIL`:

| Check ID | Audit Criterion | PASS Bar | FAIL Trigger |
|---|---|---|---|
| `L3C-BE-01` | Tier Proportionality & Subtraction | `Declared Tier` matches unit; replaced paths deleted; zero bare/silent `except`, nesting `<= 3`, zero yap comments, new deps verified in manifest diff | Enterprise tax on Tier 1, dead old branch left beside new, silent `except`, or unverified new package |
| `L3C-BE-02` | Contracts, AuthZ & Precision | Explicit input/output DTOs, object/tenant AuthZ + Fail-Closed whitelists, RFC 9457 errors, pagination `limit <= 100`, integer/`Decimal` money & UTC/IANA dates | Raw JSON bound to ORM, missing tenant filter, Fail-Open default, `float` money, or unbounded list |
| `L3C-BE-03` | Concurrency, Cache & Jobs (`Tier 2+`) | Every mutable state transition cites atomic `UPDATE`/version predicate; deterministic lock order; insert-first `PENDING`/`409` idempotency; ack-after-commit + consumer dedupe (`N/A — Tier 1` if no shared writes) | Unprotected Check-Then-Act, missing `Tier 2+` idempotency, in-memory multi-instance state, or long job in `BackgroundTasks` |
| `L3C-BE-04` | I/O Resilience & Bounds | Atomic multi-write tx with zero remote I/O inside tx; explicit non-`None` timeouts & monotonic clocks; single-layer jittered retry + circuit breaker (`Tier 2+`); SSRF+rebinding guard; atomic file writes; zero N+1 | External API inside DB tx, missing timeout, N+1 loop, SSRF gap, or non-atomic state write |
| `L3C-BE-05` | Operability & Honest Probes | Startup Fail-Fast config & redacted logs (`Tier 1+`); structured correlation logs, honest `/readiness` vs `/liveness`, and graceful shutdown (`Tier 2+`, else `N/A — Tier 1`) | Hardcoded secret fallback, PII in logs, hardcoded `200 OK` health (`Tier 2+`), or ungraceful shutdown (`Tier 2+`) |
| `L3C-BE-06` | Static Gate & Test Integrity | Python: `be_gate.py --strict-unknown` + `ruff check` exit `0` (Non-Python: `N/A — <Go/TS/JVM/Rust>` + native linter clean); tests hit real boundaries, table-driven, zero `TESTING` prod branches | Failing static gate, mock-only false coverage, or bloated duplicated tests |

**Reviewer Output Format**: `Declared Tier: 1 | 2 | 3` + `VERDICT: PASS | FAIL`, followed by `| Check ID | Status | Evidence (file:line) | Fix |`.
