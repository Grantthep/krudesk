from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import audit
from app.errors import AppError
from app.models import Enrollment, Invoice, InvoiceItem, SchoolClass
from app.schedule import today_bkk
from app.security import utcnow

# action -> (statuses it is allowed from, resulting status)
TRANSITIONS: dict[str, tuple[set[str], str]] = {
    "send": ({"draft"}, "sent"),
    "upload_slip": ({"sent", "slip_uploaded"}, "slip_uploaded"),
    "mark_paid": ({"sent", "slip_uploaded"}, "paid"),  # sent -> paid covers cash payments
    "reject_slip": ({"slip_uploaded"}, "sent"),
}


def transition(db: Session, actor_id: UUID, invoice: Invoice, action: str) -> None:
    allowed, new_status = TRANSITIONS[action]
    if invoice.status not in allowed:
        raise AppError(
            409, "invalid_status", f"Cannot {action.replace('_', ' ')} a {invoice.status} invoice"
        )
    before = invoice.status
    invoice.status = new_status
    if action == "send":
        invoice.sent_at = utcnow()
    elif action == "mark_paid":
        invoice.paid_at, invoice.paid_by = utcnow(), actor_id
    audit(
        db,
        actor_id,
        f"invoice.{action}",
        "invoice",
        invoice.id,
        {"status": before},
        {"status": new_status},
    )


def display_status(invoice: Invoice, today: date | None = None) -> str:
    # "overdue" is derived instead of stored, so it is always correct without a nightly job.
    if invoice.status == "sent" and invoice.due_date < (today or today_bkk()):
        return "overdue"
    return invoice.status


def due_date_for(period: date) -> date:
    return period.replace(day=10)


def generate_invoices(db: Session, period: date) -> tuple[int, int]:
    """Create one draft invoice per enrolled student for the month. Safe to run repeatedly."""
    rows = db.execute(
        select(Enrollment.student_id, SchoolClass)
        .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
        .where(SchoolClass.active)
        .order_by(SchoolClass.name)
    ).all()
    classes_by_student: dict[UUID, list[SchoolClass]] = defaultdict(list)
    for student_id, cls in rows:
        classes_by_student[student_id].append(cls)

    already = set(db.scalars(select(Invoice.student_id).where(Invoice.period == period)))
    created = 0
    for student_id, classes in classes_by_student.items():
        if student_id in already:
            continue
        invoice = Invoice(
            student_id=student_id,
            period=period,
            due_date=due_date_for(period),
            total_satang=sum(c.monthly_fee_satang for c in classes),
        )
        db.add(invoice)
        db.flush()
        for cls in classes:
            db.add(
                InvoiceItem(
                    invoice_id=invoice.id,
                    class_id=cls.id,
                    description=f"{cls.name} ({period:%B %Y})",
                    amount_satang=cls.monthly_fee_satang,
                )
            )
        created += 1
    db.flush()
    return created, len(already & classes_by_student.keys())
