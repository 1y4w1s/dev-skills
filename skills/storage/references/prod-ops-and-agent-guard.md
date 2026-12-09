# Day-2 Operations, Read-Only Agent Guardrails & Archival

> Load when setting up production ops, AI agent DB access, data correction scripts, or retention/archival.
> Do NOT load when only designing initial table schemas or writing routine query/pagination logic.

## Read-Only Agent & Production Safety Guardrails
- **Prompt rules do not hold**: Advisory instructions (never delete prod / code freeze) fail when troubleshooting agents hit errors (Replit 2025, PocketOS 2026). Enforce safety in credentials and runtime tools, not prose.
- **Physical read-only binding**: Diagnostic/troubleshooting agents receive only a read-replica endpoint or `pg_read_all_data` (`SELECT`-only) role; never share `OWNER`, `SUPERUSER`, or `TRUNCATE` privileges with app/agent roles.
- **Environment & IaC isolation**: Separate dev/staging/prod credentials completely; enable `deletion_protection` / `prevent_destroy` on production databases.
- **Dry-run & ID-type validation**: Any bulk maintenance/deletion script must validate target ID prefixes/types (Atlassian 2022 pattern), run inside `BEGIN; ...; ROLLBACK;` first to verify affected row counts, and gate destructive DML (`DB_DESTRUCTIVE_DDL`, `DB_UNSAFE_DML_NO_WHERE`) via `PreToolUse` hooks.
- **RLS & destructive CLI/ORM guards**: `DB_UNSAFE_RLS_OR_DROP_ALL` blocks `USING (true)` policies, PII tables missing `ENABLE ROW LEVEL SECURITY`, and non-test `drop_all()`; `PreToolUse` blocks `prisma db push --force-reset/--accept-data-loss`, `docker volume rm`, and `rd/rmdir /s`.

## Day-2 Monitoring, Archival & L3C-DB-01..06
- **Day-2 telemetry**: Track slow queries, lock-wait chains, pool saturation, replication lag, and table bloat / TXID wraparound age (never run `VACUUM FULL` routinely).
- **Retention & decommission**: Use `ALTER TABLE ... DETACH PARTITION CONCURRENTLY` to archive/drop aged partitions without `VACUUM` storms; apply 15–60 day soft-delete windows where needed; lock obsolete tables read-only before final `DROP`.
- **`L3C-DB-01..06` Independent Review**: (01) Least-privilege & read-only agent isolation; (02) Pooling & timeouts configured; (03) `expand->contract` + `lock_timeout` + `CONCURRENTLY`; (04) Previous-state migration rehearsal; (05) Cross-account PITR & verified restore drill; (06) Retention/archival & dry-run bulk-op safeguards.
