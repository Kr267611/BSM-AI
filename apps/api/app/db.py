"""Postgres connection pool and the agent's read-only access to the warehouse.

One database holds everything:
  public     app state (chats, usage ledger, memory, settings, documents + pgvector)
  warehouse  ERP / FMS data the agent queries with SQL

The agent's SQL runs inside a READ ONLY transaction with a statement timeout,
as the `bsm_reader` role, which can only read the warehouse schema. If the
database user may not create roles, it falls back to READ ONLY + search_path
+ a block on app table names, and logs a warning.
"""

import logging
import re
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

from psycopg import sql as psql
from psycopg.rows import dict_row, tuple_row
from psycopg_pool import ConnectionPool

from .config import DATABASE_URL

log = logging.getLogger("bsm.db")

WAREHOUSE = "warehouse"
READER_ROLE = "bsm_reader"
QUERY_TIMEOUT_MS = 8000

_pool: ConnectionPool | None = None
reader_role_ok = False
APP_TABLES: set[str] = set()  # filled by store.init(); used by the fallback block


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not DATABASE_URL:
            raise RuntimeError(
                "DATABASE_URL set nahi hai. apps/api/.env mein Postgres ka URL daalo "
                "(local ke liye README dekho; Render pe ye apne aap aata hai)."
            )
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=True)
    return _pool


def close() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connection():
    """A pooled connection; commits on success, rolls back on error."""
    with pool().connection() as con:
        yield con


def rows(query: str, params: tuple | dict | None = None) -> list[dict]:
    with connection() as con:
        cur = con.execute(query, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


def execute(query: str, params: tuple | dict | None = None) -> None:
    with connection() as con:
        con.execute(query, params)


def plain(v):
    """Make DB values JSON-friendly: Decimal -> float, dates -> ISO text."""
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


# ---- read-only role for the agent -----------------------------------------

def setup_reader_role() -> None:
    """Create bsm_reader (SELECT on warehouse only) and let the app user switch to it."""
    global reader_role_ok
    try:
        with connection() as con:
            exists = con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER_ROLE,)).fetchone()
            if not exists:
                con.execute(psql.SQL("CREATE ROLE {} NOLOGIN").format(psql.Identifier(READER_ROLE)))
            r, s = psql.Identifier(READER_ROLE), psql.Identifier(WAREHOUSE)
            con.execute(psql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(s, r))
            con.execute(psql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}").format(s, r))
            con.execute(psql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT SELECT ON TABLES TO {}").format(s, r))
            con.execute(psql.SQL("GRANT {} TO CURRENT_USER").format(r))
        with connection() as con, con.transaction():
            con.execute(psql.SQL("SET LOCAL ROLE {}").format(psql.Identifier(READER_ROLE)))
            con.execute("SELECT 1")
        reader_role_ok = True
    except Exception as e:  # managed databases may not allow CREATE ROLE
        reader_role_ok = False
        log.warning("Read-only role %s nahi ban paaya (%s). Fallback: READ ONLY transaction + table block.", READER_ROLE, e)


_SCHEMA_REF = re.compile(r'(?i)\b(public|pg_catalog|information_schema)\s*\.|\bpg_[a-z_]+\s*\(')


def _fallback_check(query: str) -> None:
    low = query.lower()
    if _SCHEMA_REF.search(query):
        raise PermissionError("Sirf warehouse ki tables padh sakte ho.")
    for t in APP_TABLES:
        if re.search(rf'(?<![a-z0-9_]){re.escape(t)}(?![a-z0-9_])', low):
            raise PermissionError(f"'{t}' app ki table hai, warehouse ki nahi.")


def run_readonly(query: str, max_rows: int) -> tuple[list[str], list[list], bool]:
    """Run one SELECT for the agent. Returns (columns, rows, truncated)."""
    if not reader_role_ok:
        _fallback_check(query)
    with connection() as con:
        with con.transaction(force_rollback=True):
            con.execute("SET TRANSACTION READ ONLY")
            con.execute(f"SET LOCAL statement_timeout = {QUERY_TIMEOUT_MS}")
            con.execute(psql.SQL("SET LOCAL search_path = {}").format(psql.Identifier(WAREHOUSE)))
            if reader_role_ok:
                con.execute(psql.SQL("SET LOCAL ROLE {}").format(psql.Identifier(READER_ROLE)))
            cur = con.cursor(row_factory=tuple_row)
            cur.execute(query.encode())  # bytes + no params: '%' in the SQL stays literal
            cols = [d.name for d in cur.description or []]
            data = cur.fetchmany(max_rows + 1)
    truncated = len(data) > max_rows
    return cols, [[plain(v) for v in r] for r in data[:max_rows]], truncated
