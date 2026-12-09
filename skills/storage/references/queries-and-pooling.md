# Queries, Indexes, Connection Pooling & Timeouts

> Load when writing queries, pagination, transactions, connection pools, or read-replica routing.
> Do NOT load when only authoring DDL migrations, PITR backup drills, or initial table schemas.

## Query & Transaction Discipline
- **No `SELECT *` in production queries** (`DB_SELECT_STAR`): Enumerate columns explicitly so schema evolution and covering indexes stay stable.
- **Cursor / keyset pagination**: Ban deep `OFFSET` pagination on growing tables; paginate with indexed `(created_at, id)` keysets.
- **Short transactions, zero external I/O**: Never call external HTTP/RPC/webhooks or wait on user input inside an open DB transaction; batch large updates into bounded chunks.
- **Consistent lock ordering**: Acquire multi-row/multi-table locks in deterministic order across all code paths to prevent deadlocks.

## Connection Pooling & Timeouts
- **Pool every stateless workload**: Unpooled short-lived connections incur ~20x latency/throughput penalty from TLS/auth churn. Use transaction pooling (PgBouncer / RDS Proxy) for stateless web/API workers, and a direct unpooled URL (`DATABASE_URL_UNPOOLED`) only for migrations or `LISTEN`/`NOTIFY`.
- **Session-pinning traps**: Avoid temp tables, session variables, and `LOCK TABLE` under transaction pooling (they pin server connections and exhaust pools).
- **Mandatory session timeouts**: Set `statement_timeout` (e.g., `5s`–`30s` for OLTP) and `idle_in_transaction_session_timeout` (prevent idle transactions from blocking `VACUUM` and `CONCURRENTLY` index builds).
- **Reserved operator slots**: Reserve `reserved_connections` + `pg_use_reserved_connections` so operators can still connect when app pools saturate `max_connections`.
- **Read-your-writes**: Route immediate post-write reads to the primary rather than async read replicas.
