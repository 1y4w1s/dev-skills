# Concurrency, Idempotency, Caching & Background Jobs

> **Load when**: handling concurrent writes, locks, webhooks, caches, background tasks, queues, or scheduled jobs (`Tier 2`–`Tier 3`, plus local state safety in `Tier 1`).
> **Do NOT load when**: writing stateless read-only endpoints with no caching or async jobs.

## 1. Race Elimination, Locking & Idempotency
- **Eliminate Check-Then-Act**: replace `SELECT -> check -> UPDATE` with atomic conditional updates (`UPDATE ... WHERE id = ? AND status = 'draft' AND version = ?`) or optimistic locking (`version` / `ETag`); handle `0 rows affected` as `409 Conflict`.
- **Deterministic lock ordering & minimal critical section (anti-deadlock / anti-starvation)**:
  - Whenever a transaction locks or updates multiple rows/resources, sort target IDs deterministically before acquiring locks; never `await` risky/slow I/O inside a mutation lock (AB-BA deadlock).
  - Never hold a coarse global single-slot lock across network upload streams or unrelated lightweight input classes (`.txt`/`.md`), and pair minimal-section locks with a short bounded queue plus 0–20% `Retry-After` jitter.
- **Idempotency keys & in-flight concurrency**:
  - `Tier 2+`: require client `Idempotency-Key` with insert-first `UNIQUE` record in `PENDING` state — return `409 Conflict` (or wait/retry-after) while an identical key is still in-flight, replay stored outcome once completed, and reject mismatched payloads (`422`/`409`); ensure explicit rejection responses (`409`/`422`/`503`) where no mutation occurred clear/release client-side idempotency tickets so buttons/actions do not stay permanently wedged.
  - `Tier 1`: if a local script mutates paid/remote APIs, use business-key upsert or pre-check existence instead of blind non-idempotent `POST`.
- **Webhooks & out-of-order events**: verify HMAC-SHA256 signatures using constant-time comparison, enforce a replay timestamp window, deduplicate by provider event ID, and guard state updates with a monotonic version/timestamp check so delayed old events never overwrite newer state.
- **Distributed lock Fencing Tokens (`Tier 3`)**: pass a monotonically increasing fencing token from the lock service to the storage layer so a paused/GC-stalled old lock holder cannot overwrite newer writes after lease expiry.

## 2. Caching Consistency & Stampede Defense
- **Post-commit cache updates only**: never populate or invalidate shared caches before the DB transaction commits (rollback would leave poisoned cache).
- **Anti-stampede & anti-penetration (`Tier 2+`)**: coalesce concurrent misses on hot keys via Single-Flight, add TTL jitter to prevent synchronized expiry, and bound negative caching so missing-ID probes cannot flood the DB.
- **Tenant-scoped cache keys**: always include `tenant_id` (and schema/version prefix) in multi-tenant cache keys to prevent cross-tenant data leakage.

## 3. Background Jobs, Queues & Scheduled Tasks
- **Short in-process task vs. durable queue**:
  - In-process `BackgroundTasks` / threads are allowed **only** for short (`< 1s`), non-critical work whose loss on process crash is acceptable.
  - Any work taking seconds/minutes, needing retries, scheduling, or guaranteed delivery MUST use a durable task queue.
- **Ack-after-commit, poison-pill & backpressure bounds**: acknowledge queue messages **only after** state commit succeeds (never ack before processing); cap consumer retries with exponential backoff into a Dead-Letter Queue (DLQ), and bound in-memory queues and worker concurrency.
- **Transactional Outbox & consumer dedupe (`Tier 3`)**: write the outbox event in the same DB transaction and relay asynchronously; every at-least-once consumer MUST deduplicate by event ID (aligning with `arch` `BND-xx`).
- **Cron anti-overlap**: guard scheduled jobs with a lease/mutex (and monotonic timeout) so a slow run cannot overlap with the next tick.
- **Compensation CAS & cancellation barriers**: gate queue-drain/billing barriers on cancellation state so cancelled in-flight items never leak into downstream execution; skip failure compensation on supersede/overwrite and guard rollback writes with a server-side `expectedCurrentId` CAS check so old compensation never deletes a newer replacement.
- **Progress-armed watchdogs**: re-arm quiet/stall watchdogs relative to the **last observed progress** timestamp, never clearing them permanently on the first intermediate notification.

## 4. Runtime & Multi-Instance Concurrency Hygiene
- **Zero in-memory shared state (`Tier 2+`)**: never store sessions, rate-limit counters, idempotency records, or cron locks in process-local `dict`/`set` when multiple workers/instances may run.
- **Non-blocking event loop & zero shared mutable globals**: offload sync SDKs or CPU-heavy work to a thread/process pool in async runtimes; forbid mutable default arguments (`BE_MUTABLE_DEFAULT_ARG`) and per-request data in module-level globals.
