"""Proof that one school can never read or change another school's data.

Two layers are tested:
1. The database itself (RLS), queried as the restricted app role with no WHERE clauses,
   i.e. simulating a buggy query that forgot to filter by tenant.
2. The HTTP API, using real logins from School A against School B's ids.
"""

import pytest
from conftest import OWNER_A, PLOY, SOMCHAI
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import SessionLocal, set_context

GLOBAL_TABLES = {"users", "auth_sessions", "login_attempts", "alembic_version"}


def tenant_tables(owner_engine) -> list[str]:
    with owner_engine.connect() as conn:
        return conn.scalars(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND column_name = 'tenant_id' ORDER BY 1"
            )
        ).all()


def test_every_non_global_table_has_forced_rls(owner_engine):
    """Guards future migrations: a new table without RLS fails CI."""
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid)
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
            """)
        ).all()
    unprotected = [
        name
        for name, rls, forced, policies in rows
        if name not in GLOBAL_TABLES and not (rls and forced and policies)
    ]
    assert unprotected == []
    assert {r[0] for r in rows} - GLOBAL_TABLES >= set(tenant_tables(owner_engine)) | {"tenants"}


def test_app_role_cannot_bypass_rls(owner_engine):
    with SessionLocal() as db:
        is_super, bypass = db.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
    assert not is_super and not bypass


@pytest.fixture
def table_names(owner_engine, world):
    return tenant_tables(owner_engine)


def test_without_tenant_context_every_table_is_empty(table_names):
    with SessionLocal() as db:
        for table in [*table_names, "tenants"]:
            assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


def test_unfiltered_select_only_sees_own_school(owner_engine, world, table_names):
    a, b = world["a"], world["b"]
    for table in table_names:
        with owner_engine.connect() as conn:  # owner bypasses RLS: confirms B really has rows
            b_rows = conn.scalar(
                text(f"SELECT count(*) FROM {table} WHERE tenant_id = :b"), {"b": b.tenant_id}
            )
        assert b_rows > 0, f"seed has no School B rows in {table}; the test would prove nothing"

        with SessionLocal() as db:
            set_context(db, a.tenant_id, None)
            tenants_seen = db.scalars(text(f"SELECT DISTINCT tenant_id FROM {table}")).all()
        assert tenants_seen == [a.tenant_id], table


def test_cannot_update_or_delete_other_school_rows(world, table_names):
    a, b = world["a"], world["b"]
    with SessionLocal() as db:
        set_context(db, a.tenant_id, None)
        for table in table_names:
            if table == "audit_log":
                continue  # app role has no UPDATE/DELETE on it at all (tested below)
            params = {"b": b.tenant_id}
            updated = db.execute(
                text(f"UPDATE {table} SET tenant_id = tenant_id WHERE tenant_id = :b"), params
            )
            deleted = db.execute(text(f"DELETE FROM {table} WHERE tenant_id = :b"), params)
            assert (updated.rowcount, deleted.rowcount) == (0, 0), table
        db.rollback()


def test_cannot_insert_rows_for_another_school(world):
    with SessionLocal() as db:
        set_context(db, world["a"].tenant_id, None)
        with pytest.raises(DBAPIError, match="row-level security"):
            db.execute(
                text("INSERT INTO students (tenant_id, full_name) VALUES (:b, 'Intruder')"),
                {"b": world["b"].tenant_id},
            )


def test_cannot_move_a_row_into_another_school(world):
    with SessionLocal() as db:
        set_context(db, world["a"].tenant_id, None)
        with pytest.raises(DBAPIError, match="row-level security"):
            db.execute(text("UPDATE students SET tenant_id = :b"), {"b": world["b"].tenant_id})


def test_composite_fk_blocks_cross_school_references(world):
    """FK checks ignore RLS, so only the (tenant_id, class_id) FK stops this."""
    a, b = world["a"], world["b"]
    with SessionLocal() as db:
        set_context(db, a.tenant_id, None)
        with pytest.raises(DBAPIError, match="foreign key"):
            db.execute(
                text("INSERT INTO enrollments (class_id, student_id) VALUES (:c, :s)"),
                {"c": b.classes["O-NET Prep Math"], "s": a.students["Pai"]},
            )


def test_audit_log_is_append_only(world):
    with SessionLocal() as db:
        set_context(db, world["a"].tenant_id, None)
        with pytest.raises(DBAPIError, match="permission denied"):
            db.execute(text("DELETE FROM audit_log"))


def test_tenant_context_does_not_leak_to_next_transaction(world):
    with SessionLocal() as db:
        set_context(db, world["a"].tenant_id, None)
        assert db.scalar(text("SELECT count(*) FROM students")) == 3
        db.commit()  # SET LOCAL ends here; the same pooled connection is reused below
        assert db.scalar(text("SELECT count(*) FROM students")) == 0


# ---- API level ----


def test_api_returns_404_for_other_school_ids(world, login):
    b = world["b"]
    owner_a = login(OWNER_A)
    student, cls, invoice = b.students["Fah"], b.classes["O-NET Prep Math"], b.invoices[0]
    attempts = [
        ("get", f"/students/{student}", None),
        ("patch", f"/students/{student}", {"full_name": "Hacked"}),
        ("delete", f"/students/{student}", None),
        ("get", f"/classes/{cls}", None),
        ("patch", f"/classes/{cls}", {"name": "Hacked"}),
        ("get", f"/classes/{cls}/sessions/2026-01-06/attendance", None),
        ("put", f"/classes/{cls}/enrollments/{student}", None),
        ("get", f"/invoices/{invoice}", None),
        ("post", f"/invoices/{invoice}/mark-paid", None),
        ("get", f"/invoices/{invoice}/slip", None),
    ]
    for method, path, body in attempts:
        kwargs = {"json": body} if body is not None else {}
        r = getattr(owner_a, method)(f"/api/v1{path}", **kwargs)
        assert r.status_code == 404, (method, path, r.status_code, r.text)


def test_api_lists_never_include_other_school(world, login):
    a = world["a"]
    owner_a = login(OWNER_A)
    students = owner_a.get("/api/v1/students").json()["items"]
    assert {s["id"] for s in students} == {str(i) for i in a.students.values()}
    invoices = owner_a.get("/api/v1/invoices?limit=200").json()["items"]
    assert {i["id"] for i in invoices} == {str(i) for i in a.invoices}
    members = owner_a.get("/api/v1/members").json()["items"]
    assert {m["user_id"] for m in members} == {str(i) for i in a.users.values()}
    entries = owner_a.get("/api/v1/audit-log?limit=200").json()["items"]
    actor_ids = {str(i) for i in a.users.values()}
    assert entries and all(e["actor_user_id"] in actor_ids for e in entries)


def test_cannot_switch_into_a_school_you_dont_belong_to(world, login):
    r = login(SOMCHAI).post(
        "/api/v1/auth/switch-school", json={"school_id": str(world["b"].tenant_id)}
    )
    assert r.status_code == 404


def test_multi_school_user_sees_each_school_separately(world, login):
    ploy = login(PLOY)
    me = ploy.get("/api/v1/auth/me").json()
    assert me["active_school"]["id"] == str(world["a"].tenant_id)
    assert {(s["name"], s["role"]) for s in me["schools"]} == {
        ("Sukhumvit Tutoring Center", "teacher"),
        ("Chiang Mai Bright Kids", "parent"),
    }
    # As a teacher at A: only her own class, and no invoices access.
    assert [c["name"] for c in ploy.get("/api/v1/classes").json()["items"]] == [
        "English Conversation"
    ]
    assert ploy.get("/api/v1/invoices").status_code == 403

    r = ploy.post("/api/v1/auth/switch-school", json={"school_id": str(world["b"].tenant_id)})
    assert r.json()["active_school"]["role"] == "parent"
    # As a parent at B: only her child, and none of School A's data.
    students = ploy.get("/api/v1/students").json()["items"]
    assert [s["nickname"] for s in students] == ["Fah"]
    assert (
        ploy.get(f"/api/v1/classes/{world['a'].classes['English Conversation']}").status_code == 404
    )
