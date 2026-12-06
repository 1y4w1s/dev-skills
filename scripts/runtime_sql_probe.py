from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from typing import Any


@contextlib.contextmanager
def count_sqlite_queries(conn: sqlite3.Connection) -> Iterator[list[str]]:
    queries: list[str] = []

    def _trace(sql: str) -> None:
        stripped = sql.strip()
        if stripped:
            queries.append(stripped)

    conn.set_trace_callback(_trace)
    try:
        yield queries
    finally:
        conn.set_trace_callback(None)


def detect_n_plus_one_sqlite(
    conn: sqlite3.Connection,
    fn: Callable[[sqlite3.Connection, Sequence[Any]], Any],
    one_items: Sequence[Any],
    many_items: Sequence[Any],
) -> dict[str, Any]:
    with count_sqlite_queries(conn) as q_one:
        fn(conn, one_items)
    with count_sqlite_queries(conn) as q_many:
        fn(conn, many_items)

    c1 = len(q_one)
    cn = len(q_many)
    delta_items = max(1, len(many_items) - len(one_items))
    threshold = max(3, int(0.5 * delta_items))
    is_n_plus_one = len(many_items) >= 4 and (cn - c1) >= threshold
    return {
        "n_plus_one": is_n_plus_one,
        "q_one": c1,
        "q_many": cn,
        "delta_queries": cn - c1,
        "delta_items": delta_items,
        "sample_queries": q_many[:5],
    }


@contextlib.contextmanager
def count_sqlalchemy_queries(engine: Any) -> Iterator[list[str]]:
    from sqlalchemy import event  # type: ignore[import-not-found]

    queries: list[str] = []

    def _before_cursor_execute(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool
    ) -> None:
        del conn, cursor, parameters, context, executemany
        queries.append(statement.strip())

    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        yield queries
    finally:
        event.remove(engine, "before_cursor_execute", _before_cursor_execute)
