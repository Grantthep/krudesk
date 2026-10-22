from datetime import timedelta

from conftest import OWNER_A, SOMCHAI, last_session_day

from app.schedule import today_bkk


def test_owner_creates_class_with_schedule_and_enrolls(world, login):
    a = world["a"]
    owner = login(OWNER_A)
    r = owner.post(
        "/api/v1/classes",
        json={
            "name": "Chess Club",
            "teacher_user_id": str(a.users[SOMCHAI]),
            "monthly_fee_satang": 99950,
            "schedule": [{"weekday": 4, "start_time": "16:00", "end_time": "17:00"}],
        },
    )
    assert r.status_code == 201, r.text
    cls = r.json()
    assert cls["teacher_name"] == "Kru Somchai" and cls["schedule"][0]["weekday"] == 4

    assert (
        owner.put(f"/api/v1/classes/{cls['id']}/enrollments/{a.students['Pai']}").status_code == 204
    )
    # Enrolling twice is a no-op, not an error.
    assert (
        owner.put(f"/api/v1/classes/{cls['id']}/enrollments/{a.students['Pai']}").status_code == 204
    )
    detail = owner.get(f"/api/v1/classes/{cls['id']}").json()
    assert [s["nickname"] for s in detail["students"]] == ["Pai"]
    assert detail["student_count"] == 1


def test_class_validation(world, login):
    a = world["a"]
    owner = login(OWNER_A)
    bad_slot = {"weekday": 1, "start_time": "18:00", "end_time": "17:00"}
    r = owner.post(
        "/api/v1/classes", json={"name": "X", "monthly_fee_satang": 0, "schedule": [bad_slot]}
    )
    assert r.status_code == 422
    r = owner.post(
        "/api/v1/classes",
        json={
            "name": "X",
            "monthly_fee_satang": 0,
            "teacher_user_id": str(a.users["nida@example.com"]),
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_teacher"


def test_schedule_is_in_bangkok_time(world, login):
    today = today_bkk()
    sessions = (
        login(SOMCHAI).get(f"/api/v1/schedule?from={today}&to={today + timedelta(days=6)}").json()
    )
    names = {s["class_name"] for s in sessions}
    assert names == {"P.6 Math", "Science Lab"}
    math = next(s for s in sessions if s["class_name"] == "P.6 Math")
    assert math["starts_at"].endswith("17:00:00+07:00")
    r = login(SOMCHAI).get(f"/api/v1/schedule?from={today}&to={today + timedelta(days=90)}")
    assert r.status_code == 422


def test_attendance_marking_and_audit_on_edit(world, login):
    a = world["a"]
    somchai = login(SOMCHAI)
    cls = a.classes["P.6 Math"]
    day = last_session_day({0, 2})
    url = f"/api/v1/classes/{cls}/sessions/{day}/attendance"

    session = somchai.get(url).json()
    assert {r["nickname"] for r in session["records"]} == {"Pai", "Mew"}

    pai = str(a.students["Pai"])
    current = next(r["status"] for r in session["records"] if r["student_id"] == pai)
    new_status = "absent" if current != "absent" else "late"
    r = somchai.put(url, json={"records": [{"student_id": pai, "status": new_status}]})
    assert r.status_code == 200
    assert next(x["status"] for x in r.json()["records"] if x["student_id"] == pai) == new_status

    log = login(OWNER_A).get("/api/v1/audit-log?entity_type=attendance").json()["items"]
    assert log[0]["action"] == "attendance.edited"
    assert log[0]["actor_name"] == "Kru Somchai"
    assert (log[0]["before"]["status"], log[0]["after"]["status"]) == (current, new_status)


def test_attendance_rules(world, login):
    a = world["a"]
    somchai = login(SOMCHAI)
    cls = a.classes["P.6 Math"]
    not_session = last_session_day({1})  # a Tuesday; P.6 Math is Mon/Wed
    r = somchai.get(f"/api/v1/classes/{cls}/sessions/{not_session}/attendance")
    assert r.json()["error"]["code"] == "not_a_session_day"

    future = last_session_day({0}, today_bkk() + timedelta(days=7))
    mark = {"records": [{"student_id": str(a.students["Pai"]), "status": "present"}]}
    r = somchai.put(f"/api/v1/classes/{cls}/sessions/{future}/attendance", json=mark)
    assert r.json()["error"]["code"] == "future_session"

    day = last_session_day({0, 2})
    krit = {"records": [{"student_id": str(a.students["Krit"]), "status": "present"}]}
    r = somchai.put(f"/api/v1/classes/{cls}/sessions/{day}/attendance", json=krit)
    assert r.json()["error"]["code"] == "not_enrolled"


def test_lesson_note(world, login):
    cls = world["a"].classes["Science Lab"]
    day = last_session_day({3})
    r = login(SOMCHAI).put(
        f"/api/v1/classes/{cls}/sessions/{day}/note", json={"body": "Volcano experiment"}
    )
    assert r.status_code == 200 and r.json()["note"] == "Volcano experiment"


def test_attendance_report(world, login):
    today = today_bkk()
    rows = (
        login(OWNER_A)
        .get(f"/api/v1/reports/attendance?from={today - timedelta(days=30)}&to={today}")
        .json()
    )
    assert {(r["student_name"], r["class_name"]) for r in rows} == {
        ("Pailin Srisuk", "P.6 Math"),
        ("Pailin Srisuk", "English Conversation"),
        ("Krit Srisuk", "English Conversation"),
        ("Krit Srisuk", "Science Lab"),
        ("Mew Chaiyaporn", "P.6 Math"),
        ("Mew Chaiyaporn", "Science Lab"),
    }
    for r in rows:
        assert 0 <= r["attendance_rate"] <= 1
        assert r["present"] + r["late"] + r["absent"] > 0


def test_student_with_invoices_cannot_be_deleted(world, login):
    r = login(OWNER_A).delete(f"/api/v1/students/{world['a'].students['Pai']}")
    assert r.status_code == 409


def test_pagination(world, login):
    owner = login(OWNER_A)
    page1 = owner.get("/api/v1/students?limit=2").json()
    page2 = owner.get("/api/v1/students?limit=2&offset=2").json()
    assert page1["total"] == page2["total"] == 3
    assert len(page1["items"]) == 2 and len(page2["items"]) == 1
    assert owner.get("/api/v1/students?limit=1000").status_code == 422
