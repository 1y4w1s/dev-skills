# Schema Design, Naming & Tenant Isolation

> Load when designing tables, columns, constraints, indexes, partitions, or multi-tenant RLS.
> Do NOT load when only tuning existing queries/pools or running Day-2 archival and agent ops.

## Table & Column Rules
- **Every table needs a `PRIMARY KEY`**: Never rely on implicit rowids; prefer immutable surrogate PKs (`bigint` identity or `uuidv7()`) plus explicit business `UNIQUE` keys to prevent duplicate writes.
- **Exact money & time types**: Never use `FLOAT`/`REAL`/`DOUBLE` for money, balances, fees, or rates (`DB_FLOAT_MONEY_COLUMN`); use integer minor units (`bigint`) or `NUMERIC(p, s)`. Store timestamps as `timestamptz` (UTC).
- **Immutable `CHECK` constraints**: Never reference other tables or volatile UDFs inside `CHECK` constraints (breaks `pg_dump`/restore).
- **Instance & partition bounds**: Keep per-instance table count `< 10,000`. Partition when table size exceeds physical RAM; partitioned `PK`/`UNIQUE` constraints must include all partition key columns.
- **Schema isolation**: Revoke `CREATE` on `public` from non-admin roles; place app objects in dedicated schemas with explicit `USAGE` grants.

## Multi-Tenant & RLS Hygiene
- Never run normal app requests as `SUPERUSER`, table owner, or `BYPASSRLS`.
- Enforce `tenant_id` in composite PKs/unique constraints and indexes on tenant-scoped tables.
- For Postgres 15+ views over RLS-protected tables, declare `WITH (security_invoker = true)` so views respect caller RLS.
- Never trust client-editable JWT claims (e.g., `user_metadata`) for RLS authorization; bind to server-controlled claims (`app_metadata` or session context).
