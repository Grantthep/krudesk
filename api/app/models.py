"""ORM models. The schema itself (constraints, RLS policies) lives in the Alembic migration.

Tenant-owned tables get `tenant_id` from the database default `app_tenant()`, i.e. the
tenant set for the current transaction, so application code never has to pass it.
"""

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import BigInteger, LargeBinary, func, text
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


class TenantMixin:
    tenant_id: Mapped[uuid.UUID] = mapped_column(server_default=text("app_tenant()"))


# ---- global tables (no tenant data, no RLS) ----


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    password_hash: Mapped[str]
    full_name: Mapped[str]
    created_at: Mapped[datetime] = created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID]
    active_tenant_id: Mapped[uuid.UUID | None]
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = created()


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str] = mapped_column(CITEXT)
    ip: Mapped[str]
    attempted_at: Mapped[datetime] = created()


# ---- tenant tables (RLS) ----


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    promptpay_id: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class Membership(TenantMixin, Base):
    __tablename__ = "memberships"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID]
    role: Mapped[str]  # owner | teacher | parent
    created_at: Mapped[datetime] = created()


class Invite(TenantMixin, Base):
    __tablename__ = "invites"
    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(CITEXT)
    role: Mapped[str]
    token_hash: Mapped[str]
    invited_by: Mapped[uuid.UUID | None]
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()


class Student(TenantMixin, Base):
    __tablename__ = "students"
    id: Mapped[uuid.UUID] = uuid_pk()
    full_name: Mapped[str]
    nickname: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class StudentParent(TenantMixin, Base):
    __tablename__ = "student_parents"
    student_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    parent_user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)


class SchoolClass(TenantMixin, Base):
    __tablename__ = "classes"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str]
    subject: Mapped[str | None]
    teacher_user_id: Mapped[uuid.UUID | None]
    monthly_fee_satang: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = created()


class ClassSchedule(TenantMixin, Base):
    __tablename__ = "class_schedules"
    id: Mapped[uuid.UUID] = uuid_pk()
    class_id: Mapped[uuid.UUID]
    weekday: Mapped[int]  # 0 = Monday, like date.weekday()
    start_time: Mapped[time]  # Asia/Bangkok wall-clock time
    end_time: Mapped[time]


class Enrollment(TenantMixin, Base):
    __tablename__ = "enrollments"
    class_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    enrolled_on: Mapped[date] = mapped_column(server_default=func.current_date())


class Attendance(TenantMixin, Base):
    __tablename__ = "attendance"
    id: Mapped[uuid.UUID] = uuid_pk()
    class_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID]
    session_date: Mapped[date]
    status: Mapped[str]  # present | absent | late
    marked_by: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class LessonNote(TenantMixin, Base):
    __tablename__ = "lesson_notes"
    id: Mapped[uuid.UUID] = uuid_pk()
    class_id: Mapped[uuid.UUID]
    session_date: Mapped[date]
    author_id: Mapped[uuid.UUID | None]
    body: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Invoice(TenantMixin, Base):
    __tablename__ = "invoices"
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID]
    period: Mapped[date]  # first day of the billed month
    status: Mapped[str] = mapped_column(default="draft")  # draft | sent | slip_uploaded | paid
    due_date: Mapped[date]
    total_satang: Mapped[int]
    sent_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    paid_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = created()


class InvoiceItem(TenantMixin, Base):
    __tablename__ = "invoice_items"
    id: Mapped[uuid.UUID] = uuid_pk()
    invoice_id: Mapped[uuid.UUID]
    class_id: Mapped[uuid.UUID | None]
    description: Mapped[str]
    amount_satang: Mapped[int]


class PaymentSlip(TenantMixin, Base):
    __tablename__ = "payment_slips"
    id: Mapped[uuid.UUID] = uuid_pk()
    invoice_id: Mapped[uuid.UUID]
    uploaded_by: Mapped[uuid.UUID | None]
    # Deferred: only the download endpoint loads the bytes, never the invoice lists.
    image: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    content_type: Mapped[str]
    uploaded_at: Mapped[datetime] = created()


class AuditLog(TenantMixin, Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_user_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    entity_type: Mapped[str]
    entity_id: Mapped[uuid.UUID | None]
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()
