# External I/O Resilience, Streaming, Local Files & Resource Bounds

> **Load when**: calling external HTTP/RPC APIs, managing DB/HTTP pools, handling SSE/WebSockets, reading/writing files, or optimizing batch/query paths (`Tier 1`–`Tier 3`).
> **Do NOT load when**: editing pure domain math or static config schemas.

## 1. DB Transactions & Connection Pool Discipline
- **Atomic multi-write operations & zero remote I/O inside DB transactions (Hard Rule)**: group related multi-table business writes (e.g., order + items + audit) into one DB transaction (or explicit compensation if cross-store), and **never** call external HTTP APIs, webhooks, or slow RPCs while holding an open DB transaction.
- **Pool sizing, reuse & isolation (`Tier 2+`)**: reuse long-lived HTTP/DB clients (never construct a fresh HTTP client per request, avoiding `TIME_WAIT` port exhaustion); configure explicit pool caps and `max_lifetime` (refreshes stale DNS after failover); isolate heavy batch jobs from online request pools.

## 2. Timeouts, Single-Layer Retries, Circuit Breakers & Third-Party Trust
- **Mandatory timeouts & monotonic clocks**: every outbound network/subprocess call MUST declare an explicit non-`None` connect + read timeout (`BE_HTTP_MISSING_TIMEOUT`); measure elapsed durations and lease expiries with monotonic clocks (`time.monotonic()` / equivalent), never wall-clock time.
- **Single-layer Full-Jitter retries, budget & circuit breakers (`Tier 2+`)**: retry at **one** layer only (never stack retries across gateway + service + client); retry only transient failures (`429`, `5xx`, timeout on safe/idempotent ops — never `400`/`401`/`403`/`404`/`422`) with Full Jitter, a retry budget, propagated caller deadlines, and circuit breakers on flaky `BND-xx` dependencies (per `arch`).
- **Pre-amplification overload guard**: trigger overload protection / admission control **before** retry or compensation loops amplify downstream load.
- **Submit outcome-unknown boundary (`REMOTE_SUBMIT_OUTCOME_UNKNOWN`)**: when a state-mutating remote submit returns an ambiguous/unknown outcome (network drop after send, read timeout post-dispatch, or ambiguous 5xx), **never** roll back the local record to a retryable failure state (inviting double-submit/double-charge) and **never** count it toward channel/provider cooldowns or circuit-breaker trips.
- **Unknown-outcome reconciliation**: immediately persist the `"possibly submitted / outcome unknown"` fact and route to idempotent reconciliation or status polling.
- **SSRF & DNS rebinding defense**: before fetching any user-supplied URL, resolve DNS and block loopback, private, link-local, and cloud metadata IPs (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.169.254`, `::1`, `fc00::/7`) across redirects **and pin the resolved IP (or re-verify at socket connect)** against DNS rebinding. Parse third-party responses defensively (handle non-JSON 502 HTML cleanly).

## 3. Long-Lived Streams (SSE / WebSocket)
- **Heartbeat, bounded buffers & disconnect cleanup**: enforce upstream stream read/idle timeouts and cap both incoming line/frame buffers and per-connection send buffers (drop/disconnect slow consumers or oversized frames instead of OOMing), send periodic heartbeat pings, and immediately cancel upstream work/LLM streams when the client disconnects.

## 4. Local File I/O, Performance Bounds & Destructive Guards
- **Atomic file writes (`Tier 1+`)**: persist critical local state/config via same-directory temp file -> `flush` + `fsync` -> atomic `os.replace`, never direct in-place truncation.
- **Streaming, handles & path safety**: stream large files/exports instead of loading full payloads into memory; release all file/socket handles deterministically (`with` / `defer` / RAII); sanitize user filenames against `../` path traversal and OS-reserved names; specify `encoding="utf-8"` explicitly.
- **Zero N+1 & bounded batches**: never issue DB queries or remote HTTP calls inside a loop over unbounded items; chunk bulk `IN (...)` queries and cap in-memory caches with explicit `maxsize` and TTL.
- **Subprocess & destructive-op guards**: never pass user input to shell execution (`BE_SUBPROCESS_SHELL_TRUE`); set explicit `timeout` (`BE_SUBPROCESS_NO_TIMEOUT`) and kill the entire process group on expiry; require explicit scope filters and `--dry-run` / confirmation for destructive batch/cleanup scripts.
- **Media pipeline edge cases**: test audio/video pipelines against `rotate=90/270` metadata, variable frame rate (VFR), `<0.05s` early EOF, and silent/zero-audio inputs.
