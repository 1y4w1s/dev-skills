---
name: storage
description: Database and storage lifecycle skill covering relational schema design, connection pooling, zero-downtime migrations, PITR backup and restore drills, retention archival, read-only agent isolation, db_gate.py, and L3C-DB-01..06.
---

# Database & Storage Skill (`storage`)

## Scale Routing (Align with `router` Rigor: `Light` -> Tier A, `Production` -> Tier B/C)
- **Tier A (Local / Embedded SQLite)**: Enable `WAL` + `busy_timeout`, foreign keys (`PRAGMA foreign_keys = ON`), and atomic file replacement (`temp + fsync + os.replace`). Skip connection poolers and `CONCURRENTLY`.
- **Tier B (Single-Service Postgres / MySQL)**: Full schema constraints, bounded connection pools (`statement_timeout`, `idle_in_transaction_session_timeout`), zero-downtime `expand -> migrate -> deploy -> contract`, and automated off-host PITR.
- **Tier C (Multi-Tenant / Sharded Production)**: Strict `tenant_id` / RLS isolation (`BYPASSRLS` banned on app roles), pooled vs. unpooled URL split, partitioned retention (`DETACH PARTITION CONCURRENTLY`), and cross-account restore drills.

## Authoritative Split & Precedence
- **Owns**: Schema & column types, indexes & query pagination, pooling & timeouts, migrations & PITR drills, read-only agent DB isolation, `scripts/db_gate.py`, and `L3C-DB-01..06`.
- **Handoffs**: `arch` owns service/table single-writer ownership and `BND-xx`; `backend` owns API retries, idempotency keys, and distributed locks; `security` owns credential/KMS storage and SQLi (`sec_gate.py`).
- **Precedence**: `Data Integrity & Read-Only Safety > Lock-Free Availability > Query Performance`.

## Progressive Reference Loading (Load ONLY What This Task Needs)
| Lifecycle Stage | Load Reference |
|---|---|
| 1. Schema, PK/FK, types, RLS, multi-tenancy | `skills/storage/references/schema-and-naming.md` |
| 2. Queries, indexes, pagination, pooling, timeouts | `skills/storage/references/queries-and-pooling.md` |
| 3–4. Zero-downtime migrations, locks, PITR & restore drills | `skills/storage/references/migrations-and-dr.md` |
| 5–6. Day-2 ops, read-only agent guardrails, archival, `L3C-DB-01..06` | `skills/storage/references/prod-ops-and-agent-guard.md` |

## Deterministic Gate & Independent Review
- Run `python scripts/db_gate.py check <path> --lang <zh-CN|en> --strict-unknown` before handoff (and via `scripts/deliver_gate.py`).
- Pair static checks with `L3C-DB-01..06` review (`Writer != Reviewer`) on `Production`/explicit `--review` changes (PITR drills, pool sizing, replication lag); otherwise report `NOT_VERIFIED` runtime boundaries explicitly.
