# Zero-Downtime Migrations, Locks & PITR Drills

> Load when writing schema migrations, adding indexes/constraints, or designing backup/PITR.
> Do NOT load when only tuning read queries, connection pools, or read-only agent ops.

## Zero-Downtime Migration Protocol (`expand -> migrate -> deploy -> contract`)
1. **Expand**: Add nullable columns or columns with constant `DEFAULT` (metadata-only in PG 11+); never use volatile defaults (`clock_timestamp()`) or stored generated columns without rewrite review.
2. **Migrate**: Backfill in bounded, rate-limited batches; add `CHECK`/`FK` constraints with `NOT VALID` first, then run `VALIDATE CONSTRAINT` separately (`SHARE UPDATE EXCLUSIVE`, non-blocking).
3. **Deploy**: Roll out application code reading/writing the new shape while old code can still run.
4. **Contract**: Only after zero readers remain, drop old columns/tables in a dedicated window.

## Lock & Rewrite Guardrails
- **Mandatory `lock_timeout < statement_timeout`** (`DB_DDL_MISSING_LOCK_TIMEOUT`): Set per migration session so DDL aborts fast instead of queuing behind autovacuum or long queries and blocking all traffic (Duffel 2021 outage pattern).
- **Concurrent indexing** (`DB_CREATE_INDEX_NOT_CONCURRENT`): Use `CREATE [UNIQUE] INDEX CONCURRENTLY` on existing tables (and per-partition `CONCURRENTLY` + `ATTACH PARTITION` on partitioned tables). Clean up `INVALID` indexes if a build fails.
- **No `ADD COLUMN ... NOT NULL` without `DEFAULT`** (`DB_NOT_NULL_WITHOUT_DEFAULT`): Fails on non-empty tables or locks/rewrites.
- **Previous-state rehearsal**: Always test upgrades against a snapshot of the previous schema + realistic data, never only an empty `CREATE`.

## PITR Backup & Automated Restore Drills
- **Replication is not backup**: Logical/physical replicas mirror `DROP`/`TRUNCATE` immediately.
- **Off-blast-radius PITR**: Store base backups + continuous WAL archives in a separate account/bucket outside the primary DB/Terraform destroy lifecycle (PocketOS / DataTalks.Club pattern).
- **Scheduled restore drills**: Automate periodic PITR restores into an isolated test account and run out-of-band data validators to catch creeping corruption early.
