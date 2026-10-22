from datetime import date, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import Ctx, Page, PageParams, page_params, require
from app.errors import AppError, not_found
from app.invoicing import display_status, generate_invoices, transition
from app.models import Invoice, InvoiceItem, PaymentSlip, Student, StudentParent, Tenant
from app.promptpay import build_payload
from app.schedule import today_bkk

router = APIRouter(prefix="/invoices", tags=["invoices"])

MAX_SLIP_BYTES = 5 * 1024 * 1024
# Detect the type from the file's first bytes, never from the client's Content-Type header.
IMAGE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": ("image/png", "png"),
    b"\xff\xd8\xff": ("image/jpeg", "jpg"),
}

StatusFilter = Literal["draft", "sent", "slip_uploaded", "paid", "overdue"]
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class GenerateIn(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN, examples=["2026-10"])


class GenerateOut(BaseModel):
    created: int
    skipped: int


class ItemOut(BaseModel):
    class_id: UUID | None
    description: str
    amount_satang: int


class SlipOut(BaseModel):
    id: UUID
    content_type: str
    uploaded_at: datetime


class InvoiceOut(BaseModel):
    id: UUID
    student_id: UUID
    student_name: str
    period: date
    status: str
    due_date: date
    total_satang: int
    sent_at: datetime | None
    paid_at: datetime | None


class InvoiceDetail(InvoiceOut):
    school_name: str
    items: list[ItemOut]
    slips: list[SlipOut]
    promptpay_payload: str | None


def month_start(month: str) -> date:
    year, mon = month.split("-")
    return date(int(year), int(mon), 1)


def visible_invoices(ctx: Ctx) -> Select:
    stmt = select(Invoice, Student.full_name).join(Student, Student.id == Invoice.student_id)
    if ctx.role == "parent":
        children = select(StudentParent.student_id).where(
            StudentParent.parent_user_id == ctx.user.id
        )
        stmt = stmt.where(Invoice.student_id.in_(children))
    return stmt


def get_visible_invoice(ctx: Ctx, invoice_id: UUID) -> tuple[Invoice, str]:
    row = ctx.db.execute(visible_invoices(ctx).where(Invoice.id == invoice_id)).first()
    if not row:
        raise not_found("Invoice")
    return row[0], row[1]


def to_out(invoice: Invoice, student_name: str) -> InvoiceOut:
    return InvoiceOut(
        id=invoice.id,
        student_id=invoice.student_id,
        student_name=student_name,
        period=invoice.period,
        status=display_status(invoice),
        due_date=invoice.due_date,
        total_satang=invoice.total_satang,
        sent_at=invoice.sent_at,
        paid_at=invoice.paid_at,
    )


def to_detail(db: Session, invoice: Invoice, student_name: str) -> InvoiceDetail:
    school = db.get(Tenant, invoice.tenant_id)
    items = db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id))
    slips = db.scalars(
        select(PaymentSlip)
        .where(PaymentSlip.invoice_id == invoice.id)
        .order_by(PaymentSlip.uploaded_at.desc())
    )
    payable = school.promptpay_id and invoice.status != "paid" and invoice.total_satang > 0
    return InvoiceDetail(
        **to_out(invoice, student_name).model_dump(),
        school_name=school.name,
        items=[
            ItemOut(class_id=i.class_id, description=i.description, amount_satang=i.amount_satang)
            for i in items
        ],
        slips=[
            SlipOut(id=s.id, content_type=s.content_type, uploaded_at=s.uploaded_at) for s in slips
        ],
        promptpay_payload=build_payload(school.promptpay_id, invoice.total_satang)
        if payable
        else None,
    )


@router.post("/generate", response_model=GenerateOut)
def generate(body: GenerateIn, ctx: Ctx = Depends(require("owner"))):
    created, skipped = generate_invoices(ctx.db, month_start(body.month))
    return GenerateOut(created=created, skipped=skipped)


@router.get("", response_model=Page[InvoiceOut])
def list_invoices(
    status: StatusFilter | None = None,
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    student_id: UUID | None = None,
    ctx: Ctx = Depends(require("owner", "parent")),
    page: PageParams = Depends(page_params),
):
    stmt = visible_invoices(ctx).order_by(Invoice.period.desc(), Student.full_name)
    today = today_bkk()
    if status == "overdue":
        stmt = stmt.where(Invoice.status == "sent", Invoice.due_date < today)
    elif status == "sent":
        stmt = stmt.where(Invoice.status == "sent", Invoice.due_date >= today)
    elif status:
        stmt = stmt.where(Invoice.status == status)
    if month:
        stmt = stmt.where(Invoice.period == month_start(month))
    if student_id:
        stmt = stmt.where(Invoice.student_id == student_id)
    return page.fetch(ctx.db, stmt, lambda rows: [to_out(inv, name) for inv, name in rows])


@router.get("/{invoice_id}", response_model=InvoiceDetail)
def get_invoice(invoice_id: UUID, ctx: Ctx = Depends(require("owner", "parent"))):
    return to_detail(ctx.db, *get_visible_invoice(ctx, invoice_id))


def _owner_action(invoice_id: UUID, ctx: Ctx, action: str) -> InvoiceDetail:
    invoice, name = get_visible_invoice(ctx, invoice_id)
    transition(ctx.db, ctx.user.id, invoice, action)
    ctx.db.flush()
    return to_detail(ctx.db, invoice, name)


@router.post("/{invoice_id}/send", response_model=InvoiceDetail)
def send_invoice(invoice_id: UUID, ctx: Ctx = Depends(require("owner"))):
    return _owner_action(invoice_id, ctx, "send")


@router.post("/{invoice_id}/mark-paid", response_model=InvoiceDetail)
def mark_paid(invoice_id: UUID, ctx: Ctx = Depends(require("owner"))):
    return _owner_action(invoice_id, ctx, "mark_paid")


@router.post("/{invoice_id}/reject-slip", response_model=InvoiceDetail)
def reject_slip(invoice_id: UUID, ctx: Ctx = Depends(require("owner"))):
    return _owner_action(invoice_id, ctx, "reject_slip")


@router.post("/{invoice_id}/slip", response_model=InvoiceDetail)
def upload_slip(invoice_id: UUID, file: UploadFile, ctx: Ctx = Depends(require("parent", "owner"))):
    invoice, name = get_visible_invoice(ctx, invoice_id)
    data = file.file.read(MAX_SLIP_BYTES + 1)
    if len(data) > MAX_SLIP_BYTES:
        raise AppError(413, "file_too_large", "Slip images must be 5 MB or smaller")
    kind = next((v for sig, v in IMAGE_SIGNATURES.items() if data.startswith(sig)), None)
    if not kind:
        raise AppError(415, "unsupported_file", "Upload a JPEG or PNG image of the slip")

    transition(ctx.db, ctx.user.id, invoice, "upload_slip")
    content_type, ext = kind
    relative = Path(str(ctx.tenant_id)) / f"{uuid4()}.{ext}"
    # shortcut: local disk storage; move to S3/R2 when running more than one server
    target = Path(settings.upload_dir) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    ctx.db.add(
        PaymentSlip(
            invoice_id=invoice.id,
            uploaded_by=ctx.user.id,
            file_path=relative.as_posix(),
            content_type=content_type,
        )
    )
    ctx.db.flush()
    return to_detail(ctx.db, invoice, name)


@router.get("/{invoice_id}/slip", response_class=FileResponse)
def download_slip(invoice_id: UUID, ctx: Ctx = Depends(require("owner", "parent"))):
    """Slips are served through this check, never as public static files."""
    invoice, _ = get_visible_invoice(ctx, invoice_id)
    slip = ctx.db.scalar(
        select(PaymentSlip)
        .where(PaymentSlip.invoice_id == invoice.id)
        .order_by(PaymentSlip.uploaded_at.desc())
        .limit(1)
    )
    if not slip:
        raise not_found("Slip")
    return FileResponse(Path(settings.upload_dir) / slip.file_path, media_type=slip.content_type)
