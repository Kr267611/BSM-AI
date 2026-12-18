"""People, what each may do, and their passwords (app/access.py)."""

import uuid

import pytest

from app import access, db, store
from app.access import AccessError, Person

BOSS = "boss@bhaskarsilkmills.in"


def new_email() -> str:
    return f"p{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"


def person(modules=None, departments=(), admin=False) -> Person:
    return Person("x@x.in", admin, modules or {}, tuple(departments))


# ---- no database -------------------------------------------------------------------

def test_levels():
    p = person({"skills": "edit", "memory": "view"})
    assert p.can("skills") and p.can("skills", "edit") and p.can("memory")
    assert not p.can("memory", "edit") and not p.can("fms") and not p.can("no_such_module")
    boss = person(admin=True)
    assert all(boss.can(m, "edit") for m in access.MODULES) and boss.sees("any") and boss.all_departments


def test_sees_departments():
    assert person({"fms": "view"}, ["*"]).sees("d1") and person({"fms": "view"}, ["*"]).all_departments
    some = person({"fms": "view"}, ["d1"])
    assert some.sees("d1") and not some.sees("d2") and not some.all_departments
    assert not person({"fms": "view"}).sees("d1")
    assert not person({}, ["*"]).sees("d1")  # departments without the FMS module give nothing


def test_system_person_has_company_data_only():
    assert access.SYSTEM.can("company_data") and not access.SYSTEM.can("fms") and not access.SYSTEM.admin


# ---- database ----------------------------------------------------------------------

pytestmark_db = pytest.mark.db


@pytest.fixture
def admins(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    yield BOSS


@pytest.fixture
def someone(admins):
    email = new_email()
    access.create(email, "Ramesh", {"chat": "view"}, [], BOSS)
    yield email
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


@pytestmark_db
def test_import_once(admins):
    email = new_email()
    store.execute("INSERT INTO users (email, name) VALUES (%s,'Old User')", (email,))
    store.execute("DELETE FROM settings WHERE key='accounts_imported'")
    try:
        access.init()
        p = access.person(email)
        assert p.modules == {"chat": "view", "saved_reports": "edit", "drive_changes": "edit"} and p.departments == ()
        store.execute("DELETE FROM accounts WHERE email=%s", (email,))
        access.init()
        assert access.person(email) is None
    finally:
        store.execute("DELETE FROM users WHERE email=%s", (email,))
        store.execute("DELETE FROM accounts WHERE email=%s", (email,))


@pytestmark_db
def test_admin_without_row(admins):
    p = access.person(" Boss@BhaskarSilkMills.in ")
    assert p.admin and p.email == BOSS and p.can("logs", "edit")


@pytestmark_db
def test_unlisted_and_disabled_are_none(someone):
    assert access.person(new_email()) is None and access.person("") is None
    assert access.person(someone.upper()).email == someone
    access.update(someone, active=False, by=BOSS)
    assert access.person(someone) is None


@pytestmark_db
@pytest.mark.parametrize("change,status", [
    ({"email": "not-an-email"}, 400), ({"email": "a b@x.in"}, 400), ({"email": BOSS}, 409), 
    ({"modules": {"nope": "view"}}, 400), ({"modules": {"chat": "edit"}}, 400), ({"modules": {"skills": "all"}}, 400),
    ({"modules": {"fms": "view"}, "departments": []}, 400), ({"name": "  "}, 400)])
def test_create_refuses(admins, change, status):
    good = {"email": new_email(), "name": "Ramesh", "modules": {"chat": "view"}, "departments": []}
    with pytest.raises(AccessError) as e:
        access.create(**{**good, **change}, by=BOSS)
    assert e.value.status == status


@pytestmark_db
def test_create_twice_refused(someone):
    with pytest.raises(AccessError) as e:
        access.create(someone, "Again", {}, [], BOSS)
    assert e.value.status == 409


@pytestmark_db
def test_update_keeps_what_is_not_given(someone):
    access.update(someone, modules={"fms": "view"}, departments=["d1"], by=BOSS)
    access.update(someone, name="Ramesh K", by=BOSS)
    row = next(p for p in access.people() if p["email"] == someone)
    assert row["name"] == "Ramesh K" and row["modules"] == {"fms": "view"} and row["departments"] == ["d1"]
    assert row["updated_by"] == BOSS
    access.update(someone, modules={"chat": "view"}, by=BOSS)  # FMS taken away: its departments go too
    assert access.person(someone).departments == ()
    with pytest.raises(AccessError):
        access.update(BOSS, active=False, by=BOSS)
    with pytest.raises(AccessError):
        access.update(new_email(), name="x", by=BOSS)


@pytestmark_db
def test_list_for_the_page(someone):
    assert "accounts" in db.APP_TABLES  # never readable from chat SQL
    first, row = access.people()[0], next(p for p in access.people() if p["email"] == someone)
    assert first["email"] == BOSS and first["admin"] and first["active"]
    assert row["active"] and not row["admin"] and row["last_login"] is None
