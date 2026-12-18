"""Postgres connection pool and the agent's read-only access to the warehouse.

One database holds everything:
  public     app state (chats, usage ledger, memory, settings, documents + pgvector)
  warehouse  ERP / FMS data the agent queries with SQL

The agent's SQL runs inside a READ ONLY transaction with a statement timeout, on connections that log in as
  bsm_sql_basic   the warehouse without FMS tables (CLOSED)
  bsm_sql_full    the whole warehouse
A separate login matters: after SET ROLE a query can switch back with set_config('role', ...). If the database
user may not create logins, a text filter takes their place (sql_guard = "filter"), and a warning is logged.
"""

import hashlib
import hmac
import logging
import re
import threading
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

import psycopg
from psycopg import sql as psql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row, tuple_row
from psycopg_pool import ConnectionPool

from . import auth
from .config import DATABASE_URL

log = logging.getLogger("bsm.db")

WAREHOUSE = "warehouse"
SQL_LOGINS = {"basic": "bsm_sql_basic", "full": "bsm_sql_full"}
QUERY_TIMEOUT_MS = 8000

_pool: ConnectionPool | None = None
_sql_pools: dict[str, ConnectionPool] = {}
_grant_lock = threading.Lock()
sql_guard = "filter"  # "login" once the agent's own database logins work
APP_TABLES: set[str] = set()  # filled by store.init(); used by the text filter
CLOSED: set[str] = set()  # warehouse tables only "full" may read (FMS); see departments.closed_tables()


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not DATABASE_URL:
            raise RuntimeError(
                "DATABASE_URL is not set. Put the Postgres URL in apps/api/.env "
                "(see the README for local setup; Render sets it automatically)."
            )
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=True)
    return _pool


def close() -> None:
    global _pool
    for p in _sql_pools.values():
        p.close()
    _sql_pools.clear()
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


# ---- the agent's read-only logins -----------------------------------------

def _sql_password(login: str) -> str:
    return hmac.new(auth.APP_SECRET, f"sql-login:{login}".encode(), hashlib.sha256).hexdigest()


def _sql_dsn(login: str) -> str:
    return make_conninfo(DATABASE_URL, user=login, password=_sql_password(login))


def _sql_pool(level: str) -> ConnectionPool:
    with _grant_lock:
        if level not in _sql_pools:
            _sql_pools[level] = ConnectionPool(_sql_dsn(SQL_LOGINS[level]), min_size=0, max_size=3, open=True)
        return _sql_pools[level]


def _make_sql_logins() -> None:
    with connection() as con:
        for login in SQL_LOGINS.values():
            who = psql.Identifier(login)
            if not con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (login,)).fetchone():
                con.execute(psql.SQL("CREATE ROLE {} LOGIN").format(who))
            con.execute(psql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(who, psql.Literal(_sql_password(login))))
            con.execute(psql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(psql.Identifier(con.info.dbname), who))
            con.execute(psql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(psql.Identifier(WAREHOUSE), who))


def setup_sql_logins() -> bool:
    """Create the agent's logins and check that they can connect. False = the text filter is used instead."""
    global sql_guard
    for p in _sql_pools.values():
        p.close()
    _sql_pools.clear()
    try:
        _make_sql_logins()
        for login in SQL_LOGINS.values():
            with psycopg.connect(_sql_dsn(login), connect_timeout=10) as con:
                con.execute("SELECT 1")
        sql_guard = "login"
    except Exception as e:  # managed databases may not allow CREATE ROLE
        sql_guard = "filter"
        log.warning("No separate database logins for the agent's SQL (%s). Using the text filter.", type(e).__name__)
    return sql_guard == "login"


def lock_tables(con) -> None:
    """Held to the end of the transaction. Making a synced table again and changing grants must not overlap: Postgres
    fails with "tuple concurrently deleted" otherwise."""
    con.execute("SELECT pg_advisory_xact_lock(hashtext('bsm-warehouse-tables'))")


def grant_sql(closed: set[str]) -> None:
    """Both logins read the warehouse; `closed` tables only the "full" one."""
    global CLOSED
    with _grant_lock:
        CLOSED = set(closed)
        if sql_guard != "login":
            return
        basic, full = (psql.Identifier(SQL_LOGINS[k]) for k in ("basic", "full"))
        schema = psql.Identifier(WAREHOUSE)
        with connection() as con:
            lock_tables(con)
            con.execute(psql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}, {}").format(schema, basic, full))
            for r in con.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s", (WAREHOUSE,)).fetchall():
                if r["tablename"] in CLOSED:
                    con.execute(psql.SQL("REVOKE ALL ON {}.{} FROM {}").format(schema, psql.Identifier(r["tablename"]), basic))


def grant_table(con, table: str) -> None:
    """A warehouse table that was just made (again), inside the caller's transaction."""
    if sql_guard == "login":
        who = [SQL_LOGINS["full"]] + ([] if table in CLOSED else [SQL_LOGINS["basic"]])
        con.execute(psql.SQL("GRANT SELECT ON {}.{} TO {}").format(
            psql.Identifier(WAREHOUSE), psql.Identifier(table), psql.SQL(", ").join(map(psql.Identifier, who))))


_SCHEMA_REF = re.compile(r'(?i)\b(public|pg_catalog|information_schema)\s*\.|\bpg_[a-z_]+\s*\(')


# Names the filter can't see through: U&"..." escapes, and functions that run a query or change a setting from text.
_HIDDEN = re.compile(r"(?i)\bu&\s*[\"']|\w*_to_xml\w*|\bts_stat\b|\bts_rewrite\b|\bdblink\w*|\bset_config\b|\bcursor_\w+")


def mentions(query: str, tables: set[str]) -> str | None:
    """The first of these tables named in the query, or None."""
    low = str(query or "").lower()
    return next((t for t in sorted(tables) if re.search(rf"(?<![a-z0-9_]){re.escape(t)}(?![a-z0-9_])", low)), None)


def hides_names(query: str) -> bool:
    return bool(_HIDDEN.search(str(query or "")))


NO_TABLE_ACCESS = "You don't have access to this data. Ask your admin."


def _filter_check(query: str, level: str) -> None:
    if _SCHEMA_REF.search(query) or hides_names(query):
        raise PermissionError("Only warehouse tables can be read.")
    if t := mentions(query, APP_TABLES):
        raise PermissionError(f"'{t}' is an app table, not a warehouse table.")
    if level != "full" and mentions(query, CLOSED):
        raise PermissionError(NO_TABLE_ACCESS)


def run_readonly(query: str, max_rows: int, level: str) -> tuple[list[str], list[list], bool]:
    """Run one SELECT for the agent as "basic" or "full". Returns (columns, rows, truncated)."""
    if level not in SQL_LOGINS:
        raise PermissionError(NO_TABLE_ACCESS)
    if sql_guard != "login":
        _filter_check(query, level)
    source = _sql_pool(level) if sql_guard == "login" else pool()
    try:
        with source.connection() as con, con.transaction(force_rollback=True):
            con.execute("SET TRANSACTION READ ONLY")
            con.execute(f"SET LOCAL statement_timeout = {QUERY_TIMEOUT_MS}")
            con.execute(psql.SQL("SET LOCAL search_path = {}").format(psql.Identifier(WAREHOUSE)))
            cur = con.cursor(row_factory=tuple_row)
            cur.execute(query.encode())  # bytes + no params: '%' in the SQL stays literal
            cols = [d.name for d in cur.description or []]
            data = cur.fetchmany(max_rows + 1)
    except psycopg.errors.InsufficientPrivilege as e:
        raise PermissionError(NO_TABLE_ACCESS) from e
    truncated = len(data) > max_rows
    return cols, [[plain(v) for v in r] for r in data[:max_rows]], truncated
