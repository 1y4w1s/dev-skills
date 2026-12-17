from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gate_common

DB_RULE_IDS = (
    "DB_DESTRUCTIVE_DDL",
    "DB_UNSAFE_DML_NO_WHERE",
    "DB_DDL_MISSING_LOCK_TIMEOUT",
    "DB_CREATE_INDEX_NOT_CONCURRENT",
    "DB_NOT_NULL_WITHOUT_DEFAULT",
    "DB_FLOAT_MONEY_COLUMN",
    "DB_SELECT_STAR",
    "DB_UNSAFE_RLS_OR_DROP_ALL",
    "DB_GLOBAL_IDEMPOTENCY_KEY",
    "DB_MIGRATION_PARAM_QUERY",
    "DB_NULLABLE_UNIQUE",
    "DB_DECODE_ERROR",
)

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    "dist",
    "build",
    "manual-testing-sandbox",
}

MONEY_COL_RE = re.compile(
    r"(?:^|_)(?:price|amount|balance|fee|cost|salary|revenue|refund|subtotal)(?:_|$)",
    re.IGNORECASE,
)
FLOAT_TYPE_RE = re.compile(
    r"^(?:float|real|double|float4|float8|binary_float|binary_double)\b",
    re.IGNORECASE,
)
_VOLATILE_DEFAULT_RE = re.compile(
    r"\b(?:random|clock_timestamp|timeofday|uuid_generate_v\d+|gen_random_uuid|nextval)\s*\(",
    re.IGNORECASE,
)


def classify_ddl_lock(stmt: str, *, pg_version: int = 15) -> dict[str, Any]:
    low = " ".join(stmt.split())
    if re.match(r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+CONCURRENTLY\b", low, re.I):
        return {
            "lock_mode": "SHARE UPDATE EXCLUSIVE",
            "blocks_writes": False,
            "blocks_reads": False,
            "rewrites_table": False,
            "reason": "concurrent index build",
        }
    if re.match(r"^CREATE\s+(?:UNIQUE\s+)?INDEX\b", low, re.I):
        return {
            "lock_mode": "SHARE",
            "blocks_writes": True,
            "blocks_reads": False,
            "rewrites_table": False,
            "reason": "non-concurrent index build blocks writes",
        }
    if re.match(r"^ALTER\s+TABLE\b", low, re.I):
        if re.search(r"\bADD\s+(?:COLUMN\s+)?", low, re.I) and re.search(r"\bDEFAULT\b", low, re.I):
            has_volatile = bool(_VOLATILE_DEFAULT_RE.search(low))
            rewrites = has_volatile or pg_version < 11
            return {
                "lock_mode": "ACCESS EXCLUSIVE",
                "blocks_writes": True,
                "blocks_reads": True,
                "rewrites_table": rewrites,
                "reason": (
                    "volatile DEFAULT or PG<11 ADD COLUMN DEFAULT rewrites table"
                    if rewrites
                    else f"PG{pg_version} constant DEFAULT is metadata-only"
                ),
            }
        m_type = re.search(
            r"\bALTER\s+COLUMN\b[^\s]*\s+(?:SET\s+DATA\s+)?TYPE\s+([A-Za-z0-9_()]+)",
            low,
            re.I,
        )
        if m_type:
            new_t = m_type.group(1).lower()
            is_text_widening = pg_version >= 10 and (
                new_t == "text" or new_t.startswith(("varchar(", "character varying("))
            )
            return {
                "lock_mode": "ACCESS EXCLUSIVE",
                "blocks_writes": True,
                "blocks_reads": True,
                "rewrites_table": not is_text_widening,
                "reason": (
                    "varchar/text widening is metadata-only"
                    if is_text_widening
                    else "ALTER COLUMN TYPE may rewrite table"
                ),
            }
    return {
        "lock_mode": "NONE",
        "blocks_writes": False,
        "blocks_reads": False,
        "rewrites_table": False,
        "reason": "",
    }


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str


@dataclass(frozen=True)
class UnknownItem:
    code: str
    file: str
    line: int
    detail: str


@dataclass(frozen=True)
class GateReport:
    status: str
    passed: bool | None
    scanned_files: int
    findings: list[Finding]
    unknowns: list[UnknownItem]
    warnings: list[Finding] = field(default_factory=list)


def load_locale(lang: str, locales_dir: Path | None = None) -> dict[str, Any]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale {lang!r} not found in {base}. Available: {available}")
    return json.loads(target.read_text(encoding="utf-8"))


def _strip_sql_comments_keep_lines(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    in_sq = False
    while i < n:
        ch = text[i]
        if in_sq:
            out.append(ch)
            if ch == "'" and i + 1 < n and text[i + 1] == "'":
                out.append(text[i + 1])
                i += 2
                continue
            if ch == "'":
                in_sq = False
            i += 1
            continue
        if ch == "'":
            in_sq = True
            out.append(ch)
            i += 1
            continue
        if ch == "-" and i + 1 < n and text[i + 1] == "-":
            out.append("  ")
            i += 2
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _split_sql_statements(cleaned: str) -> list[tuple[int, str]]:
    stmts: list[tuple[int, str]] = []
    buf: list[str] = []
    in_sq = False
    start_line = 1
    cur_line = 1
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if not buf and ch.isspace():
            if ch == "\n":
                cur_line += 1
            i += 1
            continue
        if not buf:
            start_line = cur_line
        if ch == "\n":
            cur_line += 1
        if in_sq:
            buf.append(ch)
            if ch == "'" and i + 1 < n and cleaned[i + 1] == "'":
                buf.append(cleaned[i + 1])
                i += 2
                continue
            if ch == "'":
                in_sq = False
            i += 1
            continue
        if ch == "'":
            in_sq = True
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append((start_line, stmt))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append((start_line, tail))
    return stmts


def _norm_table_name(raw: str) -> str:
    return raw.strip().strip('"').strip("`").lower().split(".")[-1]


def _split_top_level_commas(body: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_sq = False
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if in_sq:
            buf.append(ch)
            if ch == "'" and i + 1 < n and body[i + 1] == "'":
                buf.append(body[i + 1])
                i += 2
                continue
            if ch == "'":
                in_sq = False
        elif ch == "'":
            in_sq = True
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            if depth > 0:
                depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        else:
            buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf))
    return parts


def _extract_col_list(cols_raw: str) -> list[str]:
    cols: list[str] = []
    for part in cols_raw.split(","):
        tok = part.strip().split()[0] if part.strip() else ""
        tok = tok.strip('"').strip("`").lower()
        if tok and re.match(r"^[a-z_][a-z0-9_]*$", tok):
            cols.append(tok)
    return cols


def _scan_sql_file(
    sql_path: Path,
    rel_path: Path,
    messages: dict[str, str],
    *,
    pg_version: int = 15,
) -> tuple[list[Finding], list[UnknownItem], list[Finding]]:
    rel_str = rel_path.as_posix()
    try:
        raw = sql_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return (
            [],
            [
                UnknownItem(
                    "DB_DECODE_ERROR",
                    rel_str,
                    1,
                    messages.get("DB_DECODE_ERROR", str(exc)[:120]),
                )
            ],
            [],
        )
    cleaned = _strip_sql_comments_keep_lines(raw)
    stmts = _split_sql_statements(cleaned)
    findings: list[Finding] = []
    warnings: list[Finding] = []
    rel_low = f"/{rel_str.lower()}"
    is_sqlite = "/sqlite/" in rel_low or any(re.match(r"^PRAGMA\b", st, re.I) for _, st in stmts)
    is_mysql = "/mysql/" in rel_low or any(
        re.search(r"\b(?:ENGINE\s*=|AUTO_INCREMENT)\b", st, re.I) for _, st in stmts
    )
    has_lock_timeout = False
    created_tables: set[str] = set()
    created_table_nullable: dict[str, set[str]] = {}

    for line_no, stmt in stmts:
        low = " ".join(stmt.split())
        if re.search(
            r"^SET\s+(?:LOCAL\s+|SESSION\s+)?lock_timeout\b",
            low,
            re.I,
        ):
            has_lock_timeout = True
            continue
        m_ct = re.match(
            r"^CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
            r"([^(\s]+)",
            low,
            re.I,
        )
        if m_ct:
            created_tables.add(_norm_table_name(m_ct.group(1)))
            if (
                re.search(r"\bPARTITION\s+OF\b", low, re.I)
                and not has_lock_timeout
                and not is_sqlite
            ):
                findings.append(
                    Finding(
                        "DB_DDL_MISSING_LOCK_TIMEOUT",
                        "error",
                        rel_str,
                        line_no,
                        messages["DB_DDL_MISSING_LOCK_TIMEOUT"],
                        "CREATE TABLE ... PARTITION OF without lock_timeout",
                    )
                )
            paren_idx = stmt.find("(")
            close_idx = stmt.rfind(")")
            tbl_name = _norm_table_name(m_ct.group(1))
            table_nullable: set[str] = set()
            table_uniques: list[tuple[int, list[str]]] = []
            if paren_idx != -1:
                body = (
                    stmt[paren_idx + 1 : close_idx]
                    if close_idx > paren_idx
                    else stmt[paren_idx + 1 :]
                )
                offset = paren_idx + 1
                for item in _split_top_level_commas(body):
                    item_stripped = item.strip()
                    item_line = line_no + stmt[:offset].count("\n")
                    offset += len(item) + 1
                    if not item_stripped:
                        continue
                    item_one = " ".join(item_stripped.split())
                    m_pk = re.match(
                        r"^(?:CONSTRAINT\s+\S+\s+)?PRIMARY\s+KEY\s*\(([^)]+)\)",
                        item_one,
                        re.I,
                    )
                    if m_pk:
                        for pk_c in _extract_col_list(m_pk.group(1)):
                            table_nullable.discard(pk_c)
                        continue
                    m_uq = re.match(
                        r"^(?:CONSTRAINT\s+\S+\s+)?UNIQUE\s*(?:NULLS\s+(?:NOT\s+)?DISTINCT\s*)?\(([^)]+)\)",
                        item_one,
                        re.I,
                    )
                    if m_uq:
                        if not re.search(r"\bNULLS\s+NOT\s+DISTINCT\b", item_one, re.I):
                            table_uniques.append((item_line, _extract_col_list(m_uq.group(1))))
                        continue
                    if re.match(
                        r"^(?:CONSTRAINT|FOREIGN\s+KEY|CHECK|EXCLUDE|INDEX|KEY)\b",
                        item_one,
                        re.I,
                    ):
                        continue
                    cm = re.match(
                        r'^[`"]?([A-Za-z_][A-Za-z0-9_]*)[`"]?\s+([A-Za-z0-9_]+)(.*)',
                        item_one,
                    )
                    if cm:
                        col_name = cm.group(1).lower()
                        col_type = cm.group(2)
                        col_rest = cm.group(3)
                        if MONEY_COL_RE.search(cm.group(1)) and FLOAT_TYPE_RE.match(col_type):
                            findings.append(
                                Finding(
                                    "DB_FLOAT_MONEY_COLUMN",
                                    "error",
                                    rel_str,
                                    item_line,
                                    messages["DB_FLOAT_MONEY_COLUMN"],
                                    f"{cm.group(1)} {col_type}",
                                )
                            )
                        if re.match(
                            r'^[`"]?idempotency_(?:key|token)[`"]?\b.*\bUNIQUE\b',
                            item_one,
                            re.I,
                        ):
                            findings.append(
                                Finding(
                                    "DB_GLOBAL_IDEMPOTENCY_KEY",
                                    "error",
                                    rel_str,
                                    item_line,
                                    messages["DB_GLOBAL_IDEMPOTENCY_KEY"],
                                    "inline UNIQUE on idempotency key without tenant/user scope",
                                )
                            )
                        is_non_null = bool(
                            re.search(r"\b(?:NOT\s+NULL|PRIMARY\s+KEY)\b", col_rest, re.I)
                            or re.match(r"^(?:serial|bigserial|smallserial)\b", col_type, re.I)
                        )
                        if not is_non_null:
                            table_nullable.add(col_name)
                            if (
                                not is_sqlite
                                and not is_mysql
                                and re.search(r"\bUNIQUE\b", col_rest, re.I)
                                and not re.search(r"\bNULLS\s+NOT\s+DISTINCT\b", col_rest, re.I)
                            ):
                                findings.append(
                                    Finding(
                                        "DB_NULLABLE_UNIQUE",
                                        "error",
                                        rel_str,
                                        item_line,
                                        messages["DB_NULLABLE_UNIQUE"],
                                        f"nullable column {cm.group(1)} has UNIQUE "
                                        "without NOT NULL or NULLS NOT DISTINCT",
                                    )
                                )
                if not is_sqlite and not is_mysql:
                    for uq_line, uq_cols in table_uniques:
                        bad_cols = [c for c in uq_cols if c in table_nullable]
                        if bad_cols:
                            findings.append(
                                Finding(
                                    "DB_NULLABLE_UNIQUE",
                                    "error",
                                    rel_str,
                                    uq_line,
                                    messages["DB_NULLABLE_UNIQUE"],
                                    f"UNIQUE({', '.join(uq_cols)}) includes "
                                    f"nullable column(s): {', '.join(bad_cols)}",
                                )
                            )
                created_table_nullable[tbl_name] = table_nullable
                if re.search(
                    r'\bUNIQUE\s*\(\s*[`"]?idempotency_(?:key|token)[`"]?\s*\)',
                    low,
                    re.I,
                ):
                    findings.append(
                        Finding(
                            "DB_GLOBAL_IDEMPOTENCY_KEY",
                            "error",
                            rel_str,
                            line_no,
                            messages["DB_GLOBAL_IDEMPOTENCY_KEY"],
                            "UNIQUE(idempotency_key) without user/tenant scope",
                        )
                    )

        if re.match(
            r"^(?:CREATE\s+UNIQUE\s+INDEX|ALTER\s+TABLE\b.*\bADD\s+(?:CONSTRAINT\s+\S+\s+)?UNIQUE)\b",
            low,
            re.I,
        ) and re.search(
            r'\(\s*[`"]?idempotency_(?:key|token)[`"]?\s*\)',
            low,
            re.I,
        ):
            findings.append(
                Finding(
                    "DB_GLOBAL_IDEMPOTENCY_KEY",
                    "error",
                    rel_str,
                    line_no,
                    messages["DB_GLOBAL_IDEMPOTENCY_KEY"],
                    "global UNIQUE index/constraint on idempotency_key without user/tenant scope",
                )
            )

        if re.search(
            r"^DROP\s+(?:TABLE|DATABASE|SCHEMA)\b|^TRUNCATE\b",
            low,
            re.I,
        ) or re.search(
            r"^ALTER\s+TABLE\b.*?\bDROP\s+COLUMN\b",
            low,
            re.I,
        ):
            findings.append(
                Finding(
                    "DB_DESTRUCTIVE_DDL",
                    "error",
                    rel_str,
                    line_no,
                    messages["DB_DESTRUCTIVE_DDL"],
                    low[:72],
                )
            )

        if re.match(
            r"^(?:DELETE\s+FROM|UPDATE\s+[^\s]+\s+SET)\b",
            low,
            re.I,
        ):
            if not re.search(r"\bWHERE\b", low, re.I):
                findings.append(
                    Finding(
                        "DB_UNSAFE_DML_NO_WHERE",
                        "error",
                        rel_str,
                        line_no,
                        messages["DB_UNSAFE_DML_NO_WHERE"],
                        low[:72],
                    )
                )

        if re.match(r"^ALTER\s+TABLE\b", low, re.I):
            if not is_sqlite and not is_mysql:
                lock_info = classify_ddl_lock(low, pg_version=pg_version)
                if lock_info["rewrites_table"]:
                    warnings.append(
                        Finding(
                            "DB_DDL_TABLE_REWRITE",
                            "warning",
                            rel_str,
                            line_no,
                            str(lock_info["reason"]),
                            low[:72],
                        )
                    )
            m_alt_tbl = re.match(
                r"^ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?([^\s;]+)",
                low,
                re.I,
            )
            is_new_table_rls = bool(
                m_alt_tbl
                and _norm_table_name(m_alt_tbl.group(1)) in created_tables
                and re.search(r"\b(?:ENABLE|FORCE)\s+ROW\s+LEVEL\s+SECURITY\b", low, re.I)
            )
            if not has_lock_timeout and not is_sqlite and not is_mysql and not is_new_table_rls:
                findings.append(
                    Finding(
                        "DB_DDL_MISSING_LOCK_TIMEOUT",
                        "error",
                        rel_str,
                        line_no,
                        messages["DB_DDL_MISSING_LOCK_TIMEOUT"],
                        "ALTER TABLE without lock_timeout",
                    )
                )
            m_add = re.search(
                (
                    r'\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?[`"]?'
                    r'([A-Za-z_][A-Za-z0-9_]*)[`"]?\s+([A-Za-z0-9_]+)(.*)'
                ),
                low,
                re.I,
            )
            if m_add:
                if MONEY_COL_RE.search(m_add.group(1)) and FLOAT_TYPE_RE.match(m_add.group(2)):
                    findings.append(
                        Finding(
                            "DB_FLOAT_MONEY_COLUMN",
                            "error",
                            rel_str,
                            line_no,
                            messages["DB_FLOAT_MONEY_COLUMN"],
                            f"{m_add.group(1)} {m_add.group(2)}",
                        )
                    )
                rest = m_add.group(3)
                if (
                    re.search(r"\bNOT\s+NULL\b", rest, re.I)
                    and not re.search(r"\bDEFAULT\b", rest, re.I)
                    and not re.search(r"\bNOT\s+VALID\b", rest, re.I)
                ):
                    findings.append(
                        Finding(
                            "DB_NOT_NULL_WITHOUT_DEFAULT",
                            "error",
                            rel_str,
                            line_no,
                            messages["DB_NOT_NULL_WITHOUT_DEFAULT"],
                            f"ADD COLUMN {m_add.group(1)} NOT NULL without DEFAULT",
                        )
                    )

        m_idx = re.match(
            r"^CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?!CONCURRENTLY\b)"
            r"(?:IF\s+NOT\s+EXISTS\s+)?(?:[^\s]+\s+)?ON\s+(?!ONLY\b)([^(\s]+)",
            low,
            re.I,
        )
        if m_idx and not is_sqlite and not is_mysql:
            tbl = _norm_table_name(m_idx.group(1))
            if tbl not in created_tables:
                findings.append(
                    Finding(
                        "DB_CREATE_INDEX_NOT_CONCURRENT",
                        "error",
                        rel_str,
                        line_no,
                        messages["DB_CREATE_INDEX_NOT_CONCURRENT"],
                        f"CREATE INDEX on {tbl} without CONCURRENTLY",
                    )
                )

        if (
            not is_sqlite
            and not is_mysql
            and re.match(r"^CREATE\s+UNIQUE\s+INDEX\b", low, re.I)
            and not re.search(r"\bNULLS\s+NOT\s+DISTINCT\b", low, re.I)
            and not re.search(r"\bWHERE\b", low, re.I)
        ):
            m_ui = re.match(
                r"^CREATE\s+UNIQUE\s+INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?"
                r"(?:[^\s]+\s+)?ON\s+(?:ONLY\s+)?([^(\s]+)\s*\(([^)]+)\)",
                low,
                re.I,
            )
            if m_ui:
                ui_tbl = _norm_table_name(m_ui.group(1))
                if ui_tbl in created_table_nullable:
                    ui_cols = _extract_col_list(m_ui.group(2))
                    bad_cols = [c for c in ui_cols if c in created_table_nullable[ui_tbl]]
                    if bad_cols:
                        findings.append(
                            Finding(
                                "DB_NULLABLE_UNIQUE",
                                "error",
                                rel_str,
                                line_no,
                                messages["DB_NULLABLE_UNIQUE"],
                                f"CREATE UNIQUE INDEX on {ui_tbl}({', '.join(ui_cols)}) "
                                f"includes nullable column(s): {', '.join(bad_cols)}",
                            )
                        )

        if re.search(r"\bSELECT\s+\*\s+FROM\b", low, re.I):
            if not re.search(
                r"\bEXISTS\s*\(\s*SELECT\s+\*\s+FROM\b"
                r"",
                low,
                re.I,
            ):
                findings.append(
                    Finding(
                        "DB_SELECT_STAR",
                        "error",
                        rel_str,
                        line_no,
                        messages["DB_SELECT_STAR"],
                        "SELECT * FROM",
                    )
                )

    for m_pol in re.finditer(r"\bCREATE\s+POLICY\b[^;]*\bUSING\s*\(\s*true\s*\)", cleaned, re.I):
        findings.append(
            Finding(
                "DB_UNSAFE_RLS_OR_DROP_ALL",
                "error",
                rel_str,
                cleaned[: m_pol.start()].count("\n") + 1,
                messages["DB_UNSAFE_RLS_OR_DROP_ALL"],
                "CREATE POLICY ... USING (true)",
            )
        )
    has_rls_context = bool(
        re.search(r"\b(?:ROW\s+LEVEL\s+SECURITY|CREATE\s+POLICY|auth\.users)\b", cleaned, re.I)
    )
    if has_rls_context:
        for m_tbl in re.finditer(
            r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"']+)\s*\(([^;]+)\)",
            cleaned,
            re.I | re.S,
        ):
            tbl_name = m_tbl.group(1).strip().strip('"').strip("'")
            tbl_body = m_tbl.group(2)
            if re.search(
                r"\b(?:email|password_hash|phone|ssn|passport|api_key|access_token)\b",
                tbl_body,
                re.I,
            ):
                rls_pat = (
                    rf"\bALTER\s+TABLE\s+{re.escape(tbl_name)}"
                    r"\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY\b"
                )
                if not re.search(rls_pat, cleaned, re.I):
                    findings.append(
                        Finding(
                            "DB_UNSAFE_RLS_OR_DROP_ALL",
                            "error",
                            rel_str,
                            cleaned[: m_tbl.start()].count("\n") + 1,
                            messages["DB_UNSAFE_RLS_OR_DROP_ALL"],
                            f"PII table '{tbl_name}' missing ENABLE ROW LEVEL SECURITY",
                        )
                    )
        if not is_sqlite and not is_mysql and pg_version >= 15:
            for m_view in re.finditer(
                r"\bCREATE\s+(?:OR\s+REPLACE\s+)?VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"']+)",
                cleaned,
                re.I,
            ):
                view_name = m_view.group(1).strip().strip('"').strip("'")
                stmt_end = cleaned.find(";", m_view.start())
                view_stmt = cleaned[m_view.start() : (stmt_end if stmt_end != -1 else len(cleaned))]
                has_with_invoker = bool(
                    re.search(
                        r"\bWITH\s*\([^)]*\bsecurity_invoker\s*=\s*(?:true|on|1)\b",
                        view_stmt,
                        re.I,
                    )
                )
                alter_invoker_pat = (
                    rf'\bALTER\s+VIEW\s+(?:IF\s+EXISTS\s+)?["\']?{re.escape(view_name)}["\']?'
                    r"\s+SET\s*\([^)]*\bsecurity_invoker\s*=\s*(?:true|on|1)\b"
                )
                has_alter_invoker = bool(re.search(alter_invoker_pat, cleaned, re.I))
                if not has_with_invoker and not has_alter_invoker:
                    findings.append(
                        Finding(
                            "DB_UNSAFE_RLS_OR_DROP_ALL",
                            "error",
                            rel_str,
                            cleaned[: m_view.start()].count("\n") + 1,
                            messages["DB_UNSAFE_RLS_OR_DROP_ALL"],
                            f"View '{view_name}' in RLS context missing security_invoker = true",
                        )
                    )

    if created_tables or re.search(r"\b(?:ALTER|DROP)\s+TABLE\b", cleaned, re.I):
        for line_no, stmt in stmts:
            low = stmt.strip()
            if re.match(r"^(?:SELECT|INSERT|UPDATE|DELETE)\b", low, re.I):
                no_str = re.sub(r"'(?:''|[^'])*'", "''", low)
                if re.search(r"(?<!:):[A-Za-z_][A-Za-z0-9_]*|\$\d+", no_str):
                    findings.append(
                        Finding(
                            "DB_MIGRATION_PARAM_QUERY",
                            "error",
                            rel_str,
                            line_no,
                            messages["DB_MIGRATION_PARAM_QUERY"],
                            low[:72],
                        )
                    )

    return findings, [], warnings


def _norm_rel_prefix(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.strip("/")


def _is_test_py_path(rel_path: Path) -> bool:
    parts = {p.lower() for p in rel_path.parts[:-1]}
    if parts & {"test", "tests", "__tests__", "fixtures"}:
        return True
    name = rel_path.name.lower()
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _scan_py_drop_all(
    py_path: Path, rel_path: Path, messages: dict[str, str]
) -> tuple[list[Finding], list[UnknownItem]]:
    if _is_test_py_path(rel_path):
        return [], []
    rel_str = rel_path.as_posix()
    raw, read_err = gate_common.read_source_safely(py_path)
    if read_err is not None or raw is None:
        if read_err and read_err.startswith("file_too_large:"):
            return [], []
        return [], [
            UnknownItem(
                "DB_DECODE_ERROR",
                rel_str,
                1,
                messages.get("DB_DECODE_ERROR", str(read_err or "read error")[:120]),
            )
        ]
    if "drop_all" not in raw:
        return [], []
    try:
        tree = gate_common.parse_python_ast_cached(py_path, raw)
    except SyntaxError:
        return [], []
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "drop_all"
        ):
            findings.append(
                Finding(
                    "DB_UNSAFE_RLS_OR_DROP_ALL",
                    "error",
                    rel_str,
                    getattr(node, "lineno", 1),
                    messages["DB_UNSAFE_RLS_OR_DROP_ALL"],
                    "drop_all() in non-test Python module",
                )
            )
    return findings, []


def _collect_sql_files(
    target: Path, exclude_paths: list[str] | tuple[str, ...] = ()
) -> tuple[list[tuple[Path, Path]], list[tuple[Path, Path]]]:
    excludes = [_norm_rel_prefix(p) for p in exclude_paths if p and p.strip()]
    if target.is_file():
        suf = target.suffix.lower()
        if suf == ".sql":
            return [(target, Path(target.name))], []
        if suf == ".py":
            return [], [(target, Path(target.name))]
        return [], []
    sql_files: list[tuple[Path, Path]] = []
    py_files: list[tuple[Path, Path]] = []
    for p in gate_common.walk_files_pruned(target, SKIP_DIRS):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf not in {".sql", ".py"}:
            continue
        rel = p.relative_to(target)
        norm = _norm_rel_prefix(rel.as_posix())
        if any(norm == pref or norm.startswith(pref + "/") for pref in excludes):
            continue
        if suf == ".sql":
            sql_files.append((p, rel))
        else:
            py_files.append((p, rel))
    return sql_files, py_files


def check_path_report(
    target: Path,
    lang: str = "zh-CN",
    locales_dir: Path | None = None,
    exclude_paths: list[str] | tuple[str, ...] = (),
    baseline_path: Path | None = None,
    no_suppress: bool = False,
    pg_version: int = 15,
) -> GateReport:
    target = target.resolve()
    locale = load_locale(lang, locales_dir=locales_dir)
    messages: dict[str, str] = locale["messages"]
    if not target.exists():
        return GateReport(
            status="ERROR",
            passed=False,
            scanned_files=0,
            findings=[],
            unknowns=[UnknownItem("DB_TARGET_NOT_FOUND", target.as_posix(), 0, "target not found")],
        )
    sql_files, py_files = _collect_sql_files(target, exclude_paths=exclude_paths)
    if not sql_files and not py_files:
        return GateReport(
            status="UNKNOWN",
            passed=None,
            scanned_files=0,
            findings=[],
            unknowns=[
                UnknownItem("DB_NO_SCANNED_FILES", target.as_posix(), 0, "no SQL files found")
            ],
        )
    all_findings: list[Finding] = []
    all_unknowns: list[UnknownItem] = []
    all_warnings: list[Finding] = []
    for sp, rel in sql_files:
        fl, ul, wl = _scan_sql_file(sp, rel, messages, pg_version=pg_version)
        all_findings.extend(fl)
        all_unknowns.extend(ul)
        all_warnings.extend(wl)
    for pp, rel in py_files:
        fl, ul = _scan_py_drop_all(pp, rel, messages)
        all_findings.extend(fl)
        all_unknowns.extend(ul)

    all_findings, _ = gate_common.filter_suppressed_findings(
        all_findings, target, is_single_file=target.is_file(), no_suppress=no_suppress
    )
    if baseline_path is not None:
        all_findings, _ = gate_common.filter_baseline(
            all_findings, gate_common.load_baseline(baseline_path, expected_root=target.name)
        )
    all_findings.sort(key=lambda x: (x.file, x.line, x.rule_id))
    all_unknowns.sort(key=lambda x: (x.file, x.line, x.code))
    status = "FAIL" if all_findings else ("UNKNOWN" if all_unknowns else "PASS")
    return GateReport(
        status=status,
        passed=(True if status == "PASS" else (None if status == "UNKNOWN" else False)),
        scanned_files=len(sql_files) + len(py_files),
        findings=all_findings,
        unknowns=all_unknowns,
        warnings=all_warnings,
    )


def build_parser() -> argparse.ArgumentParser:
    return gate_common.build_standard_gate_parser(
        "db_gate",
        "Zero-dependency static quality gate for SQL schemas, migrations, and DML.",
        "Scan .sql files for schema, lock, and safety defects.",
        extra_args_fn=lambda chk: chk.add_argument(
            "--pg-version", type=int, default=15, help="Target PostgreSQL major version."
        ),
    )


def run_self_test(lang: str = "zh-CN") -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        bad = base / "bad.sql"
        bad.write_text(
            "DROP TABLE users" + ";" + "\n" + "DELETE FROM orders" + ";" + "\n",
            encoding="utf-8",
        )
        good = base / "good.sql"
        good.write_text(
            "SET LOCAL lock_timeout = '2s';"
            + "\n"
            + "CREATE TABLE orders (id BIGINT PRIMARY KEY, total_cents BIGINT)"
            + ";"
            + "\n"
            + "CREATE INDEX idx_orders_id ON orders (id)"
            + ";"
            + "\n",
            encoding="utf-8",
        )
        ok = (
            check_path_report(bad, lang=lang).status == "FAIL"
            and check_path_report(good, lang=lang).status == "PASS"
        )
        print("[PASS] db_gate self-test OK" if ok else "[FAIL] db_gate self-test failed")
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    return gate_common.run_standard_gate_main(
        "db",
        build_parser(),
        check_path_report,
        run_self_test,
        argv,
        extra_check_kwargs_fn=lambda args: {"pg_version": args.pg_version},
    )


if __name__ == "__main__":
    sys.exit(main())
