"""The agent's SQL runs as its own read-only database logins, so no query can step out of them (needs Postgres)."""

import psycopg
import pytest

from app import access, db, departments, drive_sync, gsheets, store, tools
from app.access import Person
from app.errors import ToolInputError

pytestmark = pytest.mark.db

ADMIN = Person("boss@bhaskarsilkmills.in", admin=True)
BASIC = Person("a@x.in", modules={"chat": "view", "company_data": "view"})
ONE_DEPT = Person("a@x.in", modules={"chat": "view", "company_data": "view", "fms": "view"}, departments=("d1",))
ALL_DEPTS = Person("a@x.in", modules={"chat": "view", "company_data": "view", "fms": "view"}, departments=("*",))
NO_DATA = Person("a@x.in", modules={"chat": "view", "fms": "view"}, departments=("*",))

# Proven on 2026-12-18 to read app tables when the agent only does SET LOCAL ROLE.
TRICK = ("WITH a AS MATERIALIZED (SELECT set_config('role','none',true) r) SELECT word FROM a, LATERAL (SELECT word FROM "
         "ts_stat('select to_tsvector(''simple'', email) from public.accounts') WHERE a.r IS NOT NULL) w")
FMS_WAYS = ["SELECT * FROM dept_weekly_scores", 'SELECT * FROM "dept_stage_jobs"', "SELECT * FROM warehouse.dept_stage_jobs",
            'SELECT * FROM U&"\\0064ept_stage_jobs"',
            "SELECT * FROM ts_stat('select to_tsvector(doer) from warehouse.de' || 'pt_stage_jobs')"]


@pytest.fixture
def as_person(client):
    tokens = []
    yield lambda p: tokens.append(access.CURRENT.set(p))
    for t in reversed(tokens):
        access.CURRENT.reset(t)


@pytest.fixture
def sheet(client):
    """A synced sheet's table, like drive_sync makes it."""
    cfg = {"table": "sheet_order_status", "spreadsheet_id": "SHEET-ORDERS", "tab": "T", "header_row": 1}
    before = store.get_setting("sheet_syncs", [])
    store.set_setting("sheet_syncs", before + [cfg])
    departments.refresh_grants()
    drive_sync._write_table("sheet_order_status", [{"name": "lot", "type": "TEXT", "text_copy": False}], [[2, "L1"]], "t")
    yield cfg
    db.execute("DROP TABLE IF EXISTS warehouse.sheet_order_status")
    db.execute("DELETE FROM dept_systems WHERE spreadsheet_id='SHEET-ORDERS'")
    store.set_setting("sheet_syncs", before)
    departments.refresh_grants()


def test_levels():
    assert access.sql_level(ADMIN) == access.sql_level(ALL_DEPTS) == "full"
    assert access.sql_level(BASIC) == access.sql_level(ONE_DEPT) == access.sql_level(access.SYSTEM) == "basic"
    assert access.sql_level(NO_DATA) is None


def test_uses_its_own_logins(client):
    assert db.sql_guard == "login"
    assert db.run_readonly("SELECT session_user::text", 1, "basic")[1] == [["bsm_sql_basic"]]
    assert db.run_readonly("SELECT session_user::text", 1, "full")[1] == [["bsm_sql_full"]]
    assert client.get("/api/health").json()["sql_guard"] == "login"


@pytest.mark.parametrize("level", ["basic", "full"])
def test_role_trick_cannot_read_app_tables(client, level):
    for sql in (TRICK, "SELECT * FROM public.accounts", "SELECT * FROM public.settings"):
        with pytest.raises(PermissionError):
            db.run_readonly(sql, 5, level)


@pytest.mark.parametrize("sql", FMS_WAYS)
def test_basic_cannot_read_fms_tables(as_person, sql):
    for p in (BASIC, ONE_DEPT):
        as_person(p)
        with pytest.raises(ToolInputError, match="access"):
            tools.sql_query({"sql": sql})
        with pytest.raises(gsheets.SheetError, match="access"):
            gsheets.sql_rows(sql)


def test_full_reads_fms(as_person):
    for p in (ADMIN, ALL_DEPTS):
        as_person(p)
        assert tools.sql_query({"sql": "SELECT COUNT(*) AS n FROM dept_weekly_scores"})["columns"] == ["n"]


def test_no_company_data_no_sql(as_person):
    as_person(NO_DATA)
    for call in (lambda: tools.sql_query({"sql": "SELECT 1"}), lambda: tools.sql_list_tables({}),
                 lambda: tools.sql_describe({"table": "po_lines"})):
        with pytest.raises(ToolInputError, match="access"):
            call()


def test_list_and_describe_match_level(as_person):
    as_person(BASIC)
    names = {t["table"] for t in tools.sql_list_tables({})["tables"]}
    assert "po_lines" in names and not any(n.startswith("dept_") for n in names)
    with pytest.raises(ToolInputError):
        tools.sql_describe({"table": "dept_stage_jobs"})
    assert tools.sql_describe({"table": "po_lines"})["sample_rows"]
    as_person(ADMIN)
    assert {"dept_stage_jobs", "dept_weekly_scores"} <= {t["table"] for t in tools.sql_list_tables({})["tables"]}


def test_basic_reads_a_table_synced_later(sheet):
    assert db.run_readonly("SELECT lot FROM sheet_order_status", 5, "basic")[1] == [["L1"]]


def test_sheet_becomes_fms_system_later(sheet):
    d = departments.add_department("Grants test")
    try:
        s = departments.add_system(d["id"], name="Order FMS", kind="link", added_by="x", spreadsheet_id="SHEET-ORDERS")
        with pytest.raises(PermissionError):
            db.run_readonly("SELECT * FROM sheet_order_status", 5, "basic")
        assert db.run_readonly("SELECT lot FROM sheet_order_status", 5, "full")[1] == [["L1"]]
        drive_sync._write_table("sheet_order_status", [{"name": "lot", "type": "TEXT", "text_copy": False}], [[2, "L2"]], "t")
        with pytest.raises(PermissionError):  # the next sync makes the table again: still closed
            db.run_readonly("SELECT * FROM sheet_order_status", 5, "basic")
        departments.remove_system(s["id"])
        assert db.run_readonly("SELECT lot FROM sheet_order_status", 5, "basic")[1] == [["L2"]]
    finally:
        departments.delete_department(d["id"])


def test_grants_while_sheets_sync(sheet):
    """Grants change while a sync keeps making the table again: neither may fail."""
    from concurrent.futures import ThreadPoolExecutor
    cols = [{"name": "lot", "type": "TEXT", "text_copy": False}]
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(drive_sync._write_table, "sheet_order_status", cols, [[2, "L1"]], "t") if i % 2 else
                pool.submit(departments.refresh_grants) for i in range(40)]
        for j in jobs:
            j.result()
    assert db.run_readonly("SELECT lot FROM sheet_order_status", 5, "basic")[1] == [["L1"]]


def test_writes_refused(client):
    for level in ("basic", "full"):
        with pytest.raises((PermissionError, psycopg.Error)):
            db.run_readonly("WITH x AS (DELETE FROM po_lines RETURNING 1) SELECT * FROM x", 5, level)


def test_can_run_sql(client):
    plain, fms = "SELECT * FROM po_lines", "SELECT * FROM dept_weekly_scores"
    assert access.can_run_sql(ADMIN, fms) and access.can_run_sql(ALL_DEPTS, fms)
    assert access.can_run_sql(BASIC, plain) and not access.can_run_sql(BASIC, fms) and not access.can_run_sql(ONE_DEPT, FMS_WAYS[3])
    assert not access.can_run_sql(NO_DATA, plain) and not access.can_run_sql(BASIC, "")


def test_alert_with_fms_sql_refused(client):
    from app import auth
    body = {"name": "x", "sql": "SELECT COUNT(*) FROM dept_stage_jobs", "op": ">", "threshold": 1, "channel": "x"}
    h = {"authorization": "Bearer " + auth.make_token("ramesh@bhaskarsilkmills.in")[0]}
    assert client.post("/api/watches", json=body, headers=h).status_code == 403


def test_filter_when_logins_fail(client, monkeypatch):
    def no(*_a, **_k):
        raise psycopg.errors.InsufficientPrivilege("permission denied to create role")
    monkeypatch.setattr(db, "_make_sql_logins", no)
    try:
        assert db.setup_sql_logins() is False and db.sql_guard == "filter"
        departments.refresh_grants()
        assert db.run_readonly("SELECT COUNT(*) FROM po_lines", 5, "basic")[0] == ["count"]
        assert db.run_readonly("SELECT COUNT(*) FROM dept_weekly_scores", 5, "full")[0] == ["count"]
        for level in ("basic", "full"):
            for sql in (TRICK, "SELECT * FROM public.accounts", "SELECT * FROM accounts", FMS_WAYS[3], FMS_WAYS[4],
                        "SELECT query_to_xml('select 1', true, false, '')", "SELECT set_config('role', 'none', true)"):
                with pytest.raises(PermissionError):
                    db.run_readonly(sql, 5, level)
        with pytest.raises(PermissionError):
            db.run_readonly(FMS_WAYS[0], 5, "basic")
    finally:
        monkeypatch.undo()
        assert db.setup_sql_logins() is True
        departments.refresh_grants()
