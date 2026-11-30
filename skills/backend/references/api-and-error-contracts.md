# API Contracts, AuthZ Invariants, Precision & Ingress Bounds

> **Load when**: building or reviewing HTTP/RPC endpoints, input/output schemas, authorization checks, money/date calculations, or pagination (`Tier 1`–`Tier 3`).
> **Do NOT load when**: writing pure internal concurrency primitives or offline batch scripts with no API surface.

## 1. Ingress Parsing, BOPLA Defense & Payload Bounds
- **Explicit DTO allowlists (anti-BOPLA)**: parse request bodies through strict input schemas (allowlisted writable fields only — never bind raw JSON directly onto ORM/DB models where a caller can inject `role`, `is_admin`, or `price`).
- **Explicit response schemas**: serialize responses through dedicated output DTOs — never return raw ORM entities that leak `password_hash`, internal flags, or cross-tenant metadata.
- **Hard ingress limits**: enforce max request body size, max file upload size, JSON nesting depth, decompression ratio caps (anti-Zip/Gzip bomb), and linear-time regexes (anti-ReDoS on user input).
- **Hostile boundary values**: reject `NaN`/`Infinity`, negative quantities, zero/negative payment amounts, `int64` overflow (serialize >53-bit IDs as strings for JS clients), and normalize Unicode strings (`NFC`) before uniqueness checks or comparisons.

## 2. Authorization, Multi-Tenancy & Fail-Closed Invariants
- **AuthN != AuthZ (anti-BOLA / BFLA)**: verify both function-level role AND object-level ownership/tenant scope on every read and write (`WHERE id = ? AND tenant_id = ?`). Never trust client-supplied `tenant_id`, `user_id`, or `total_price` — derive identity from verified auth context and compute totals server-side.
- **Fail-Closed whitelists**: every permission, signature, or feature-gate check MUST require an explicit positive match; missing, `null`, or wrong-typed claims MUST reject (never `if claim is False: reject`).
- **State-machine enforcement**: enforce legal state transitions on the server (e.g., reject `draft -> settled` skipping `approved`) and rate-limit sensitive business flows (coupons, refunds, password resets).

## 3. Uniform Errors (RFC 9457), Pagination & Compatibility
- **Operational vs. programmer errors**: map expected operational errors to accurate HTTP status codes (`400`/`401`/`403`/`404`/`409`/`422`/`429`) using RFC 9457 Problem Details (`type`, `title`, `status`, `detail`, `instance`, plus stable machine `code`) — never return `200 OK` wrapping an error or leak stack traces/raw SQL.
- **Bounded cursor pagination & stable tie-breaker**: enforce a hard max `limit <= 100` (unless an ADR explicitly justifies a higher cap) on every list endpoint; prefer cursor pagination over deep `OFFSET` and always include a deterministic tie-breaker (`ORDER BY created_at DESC, id DESC`) so pages never duplicate or drop rows.
- **Backward compatibility**: add optional fields freely; never rename/remove fields, tighten existing optional inputs to required, or repurpose error codes without a version bump and deprecation window.

## 4. Money Precision & Timezone Discipline
- **Exact money math**: store and compute money in integer minor units (e.g., cents) or fixed-point `Decimal` — never binary `float`. Keep currency explicit (never add mixed currencies) and handle remainder allocation explicitly when splitting amounts.
- **UTC storage + IANA business boundaries**: store and transmit timestamps in UTC ISO 8601 (`2026-11-30T02:00:00Z`); convert calendar/billing boundaries using the account's IANA timezone (DST-safe, never fixed UTC offsets).
