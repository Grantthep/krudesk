from datetime import timedelta

from conftest import NIDA, OWNER_A, TOM

from app.schedule import today_bkk

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def next_month() -> str:
    t = today_bkk().replace(day=28) + timedelta(days=5)
    return f"{t:%Y-%m}"


def test_generate_is_idempotent_and_sums_classes(world, login):
    owner = login(OWNER_A)
    month = next_month()
    assert owner.post("/api/v1/invoices/generate", json={"month": month}).json() == {
        "created": 3,
        "skipped": 0,
    }
    assert owner.post("/api/v1/invoices/generate", json={"month": month}).json() == {
        "created": 0,
        "skipped": 3,
    }
    invoices = owner.get(f"/api/v1/invoices?month={month}").json()["items"]
    pai = next(i for i in invoices if i["student_name"] == "Pailin Srisuk")
    assert pai["status"] == "draft"
    assert pai["total_satang"] == 250000 + 180000  # P.6 Math + English Conversation
    detail = owner.get(f"/api/v1/invoices/{pai['id']}").json()
    assert sum(i["amount_satang"] for i in detail["items"]) == detail["total_satang"]
    assert detail["due_date"].endswith("-10")


def test_full_payment_flow_with_audit(world, login):
    owner, nida = login(OWNER_A), login(NIDA)
    month = next_month()
    owner.post("/api/v1/invoices/generate", json={"month": month})
    inv = nida.get(f"/api/v1/invoices?month={month}").json()["items"][0]["id"]

    # Parents don't see the draft as payable until it is sent... but slip upload needs "sent".
    r = nida.post(f"/api/v1/invoices/{inv}/slip", files={"file": ("s.png", PNG, "image/png")})
    assert r.status_code == 409

    assert owner.post(f"/api/v1/invoices/{inv}/send").json()["status"] == "sent"
    detail = nida.get(f"/api/v1/invoices/{inv}").json()
    assert detail["promptpay_payload"].startswith("000201010212")

    r = nida.post(f"/api/v1/invoices/{inv}/slip", files={"file": ("s.png", PNG, "image/png")})
    assert r.status_code == 200 and r.json()["status"] == "slip_uploaded"
    assert nida.get(f"/api/v1/invoices/{inv}/slip").content == PNG
    assert owner.get(f"/api/v1/invoices/{inv}/slip").status_code == 200

    assert owner.post(f"/api/v1/invoices/{inv}/reject-slip").json()["status"] == "sent"
    nida.post(f"/api/v1/invoices/{inv}/slip", files={"file": ("s.png", PNG, "image/png")})
    paid = owner.post(f"/api/v1/invoices/{inv}/mark-paid").json()
    assert paid["status"] == "paid" and paid["paid_at"] and paid["promptpay_payload"] is None
    assert owner.post(f"/api/v1/invoices/{inv}/mark-paid").status_code == 409

    actions = [
        e["action"]
        for e in owner.get("/api/v1/audit-log?entity_type=invoice").json()["items"]
        if e["entity_id"] == inv
    ]
    assert actions == [
        "invoice.mark_paid",
        "invoice.upload_slip",
        "invoice.reject_slip",
        "invoice.upload_slip",
        "invoice.send",
    ]


def test_slip_must_be_a_real_image(world, login):
    nida = login(NIDA)
    # Seed: last month only the most expensive invoice is paid, so Nida has an overdue one.
    inv = nida.get("/api/v1/invoices?status=overdue").json()["items"][0]["id"]
    # Claims to be PNG but isn't.
    r = nida.post(f"/api/v1/invoices/{inv}/slip", files={"file": ("x.png", b"<?php", "image/png")})
    assert r.status_code == 415
    big = PNG + b"\x00" * (5 * 1024 * 1024)
    r = nida.post(f"/api/v1/invoices/{inv}/slip", files={"file": ("x.png", big, "image/png")})
    assert r.status_code == 413


def test_overdue_is_derived_from_due_date(world, login):
    owner = login(OWNER_A)
    overdue = owner.get("/api/v1/invoices?status=overdue").json()["items"]
    assert overdue, "seed leaves last month's unpaid invoices past their due date"
    for i in overdue:
        assert i["status"] == "overdue" and i["due_date"] < str(today_bkk())
    statuses = {i["status"] for i in owner.get("/api/v1/invoices?limit=200").json()["items"]}
    assert {"paid", "overdue", "slip_uploaded", "draft"} <= statuses


def test_parent_cannot_upload_slip_for_other_family(world, login):
    tom_invoice = login(TOM).get("/api/v1/invoices").json()["items"][0]["id"]
    r = login(NIDA).post(
        f"/api/v1/invoices/{tom_invoice}/slip", files={"file": ("s.png", PNG, "image/png")}
    )
    assert r.status_code == 404
