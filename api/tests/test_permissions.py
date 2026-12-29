"""Role rules inside one school. Visible-but-forbidden -> 403; not visible to you -> 404."""

from datetime import timedelta

from conftest import NIDA, OWNER_A, PLOY, SOMCHAI, TOM, last_session_day

from app.schedule import today_bkk


def test_teacher_sees_only_own_classes_and_students(world, login):
    a = world["a"]
    somchai = login(SOMCHAI)
    names = {c["name"] for c in somchai.get("/api/v1/classes").json()["items"]}
    assert names == {"P.6 Math", "Science Lab"}
    assert somchai.get(f"/api/v1/classes/{a.classes['English Conversation']}").status_code == 404
    # Pai, Mew (Math) and Krit, Mew (Science) -> all three; Ploy only teaches Pai and Krit.
    ploy_students = {s["nickname"] for s in login(PLOY).get("/api/v1/students").json()["items"]}
    assert ploy_students == {"Pai", "Krit"}


def test_teacher_cannot_mark_attendance_in_someone_elses_class(world, login):
    a = world["a"]
    ploy = login(PLOY)
    day = last_session_day({0, 2})  # P.6 Math: Mon, Wed
    r = ploy.put(
        f"/api/v1/classes/{a.classes['P.6 Math']}/sessions/{day}/attendance",
        json={"records": [{"student_id": str(a.students["Pai"]), "status": "absent"}]},
    )
    assert r.status_code == 404


def test_teacher_cannot_do_owner_things(world, login):
    somchai = login(SOMCHAI)
    assert somchai.post("/api/v1/students", json={"full_name": "X"}).status_code == 403
    assert somchai.post("/api/v1/invoices/generate", json={"month": "2026-01"}).status_code == 403
    assert somchai.get("/api/v1/audit-log").status_code == 403
    assert somchai.get("/api/v1/members").status_code == 403
    assert somchai.patch("/api/v1/school", json={"name": "Mine now"}).status_code == 403


def test_parent_sees_only_own_children(world, login):
    a = world["a"]
    nida = login(NIDA)
    assert {s["nickname"] for s in nida.get("/api/v1/students").json()["items"]} == {"Pai", "Krit"}
    assert nida.get(f"/api/v1/students/{a.students['Mew']}").status_code == 404
    today = today_bkk()
    r = nida.get(f"/api/v1/students/{a.students['Mew']}/attendance?from=2020-01-01&to={today}")
    assert r.status_code == 404
    r = nida.get(f"/api/v1/students/{a.students['Pai']}/attendance?from=2020-01-01&to={today}")
    assert r.status_code == 200 and len(r.json()) > 0


def test_parent_sees_only_own_invoices_and_schedule(world, login):
    nida = login(NIDA)
    invoices = nida.get("/api/v1/invoices").json()["items"]
    assert invoices and {i["student_name"] for i in invoices} <= {"Pailin Srisuk", "Krit Srisuk"}
    tom_invoice = login(TOM).get("/api/v1/invoices").json()["items"][0]["id"]
    assert nida.get(f"/api/v1/invoices/{tom_invoice}").status_code == 404

    today = today_bkk()
    sessions = nida.get(f"/api/v1/schedule?from={today}&to={today + timedelta(days=28)}").json()
    for s in sessions:
        assert {st["nickname"] for st in s["students"]} <= {"Pai", "Krit"}


def test_parent_cannot_mark_paid_or_take_attendance(world, login):
    nida = login(NIDA)
    invoice = nida.get("/api/v1/invoices").json()["items"][0]["id"]
    assert nida.post(f"/api/v1/invoices/{invoice}/mark-paid").status_code == 403
    cls = world["a"].classes["P.6 Math"]
    assert nida.get(f"/api/v1/classes/{cls}/sessions/2026-01-05/attendance").status_code == 403


def test_owner_cannot_remove_self(world, login):
    owner = login(OWNER_A)
    me = owner.get("/api/v1/auth/me").json()["user"]["id"]
    assert owner.delete(f"/api/v1/members/{me}").status_code == 422


def test_removed_member_loses_access(world, login):
    a = world["a"]
    tom = login(TOM)
    assert tom.get("/api/v1/students").status_code == 200
    assert login(OWNER_A).delete(f"/api/v1/members/{a.users[TOM]}").status_code == 204
    r = tom.get("/api/v1/students")
    assert r.status_code == 403 and r.json()["error"]["code"] == "no_active_school"
