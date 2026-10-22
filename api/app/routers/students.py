from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.deps import Ctx, Page, PageParams, get_ctx, page_params, require
from app.errors import AppError, not_found
from app.models import (
    Attendance,
    Enrollment,
    Membership,
    SchoolClass,
    Student,
    StudentParent,
    User,
)

router = APIRouter(prefix="/students", tags=["students"])


class ParentRef(BaseModel):
    user_id: UUID
    full_name: str
    email: str


class StudentOut(BaseModel):
    id: UUID
    full_name: str
    nickname: str | None
    parents: list[ParentRef]


class StudentIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    nickname: str | None = Field(None, max_length=60)
    parent_user_ids: list[UUID] = []


class StudentPatch(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=120)
    nickname: str | None = Field(None, max_length=60)


class AttendanceEntry(BaseModel):
    session_date: date
    class_id: UUID
    class_name: str
    status: str


def visible_students(ctx: Ctx) -> Select:
    """RLS already limits rows to the school; this narrows them further by role."""
    stmt = select(Student)
    if ctx.role == "parent":
        own = select(StudentParent.student_id).where(StudentParent.parent_user_id == ctx.user.id)
        stmt = stmt.where(Student.id.in_(own))
    elif ctx.role == "teacher":
        taught = (
            select(Enrollment.student_id)
            .join(SchoolClass, SchoolClass.id == Enrollment.class_id)
            .where(SchoolClass.teacher_user_id == ctx.user.id)
        )
        stmt = stmt.where(Student.id.in_(taught))
    return stmt


def get_visible_student(ctx: Ctx, student_id: UUID) -> Student:
    student = ctx.db.scalar(visible_students(ctx).where(Student.id == student_id))
    if not student:
        raise not_found("Student")
    return student


def to_out(db: Session, students: list[Student]) -> list[StudentOut]:
    rows = db.execute(
        select(StudentParent.student_id, User)
        .join(User, User.id == StudentParent.parent_user_id)
        .where(StudentParent.student_id.in_([s.id for s in students]))
        .order_by(User.full_name)
    ).all()
    parents: dict[UUID, list[ParentRef]] = {}
    for student_id, u in rows:
        parents.setdefault(student_id, []).append(
            ParentRef(user_id=u.id, full_name=u.full_name, email=u.email)
        )
    return [
        StudentOut(
            id=s.id, full_name=s.full_name, nickname=s.nickname, parents=parents.get(s.id, [])
        )
        for s in students
    ]


def ensure_member_role(db: Session, user_id: UUID, roles: set[str], label: str) -> None:
    role = db.scalar(select(Membership.role).where(Membership.user_id == user_id))
    if role not in roles:
        raise AppError(422, f"not_a_{label}", f"That user is not a {label} in this school")


@router.get("", response_model=Page[StudentOut])
def list_students(
    q: str | None = Query(None, max_length=100),
    ctx: Ctx = Depends(get_ctx),
    page: PageParams = Depends(page_params),
):
    stmt = visible_students(ctx).order_by(Student.full_name)
    if q:
        stmt = stmt.where(Student.full_name.ilike(f"%{q}%") | Student.nickname.ilike(f"%{q}%"))
    return page.fetch(ctx.db, stmt, lambda rows: to_out(ctx.db, [r[0] for r in rows]))


@router.post("", response_model=StudentOut, status_code=201)
def create_student(body: StudentIn, ctx: Ctx = Depends(require("owner"))):
    student = Student(full_name=body.full_name, nickname=body.nickname)
    ctx.db.add(student)
    ctx.db.flush()
    for parent_id in body.parent_user_ids:
        ensure_member_role(ctx.db, parent_id, {"parent"}, "parent")
        ctx.db.add(StudentParent(student_id=student.id, parent_user_id=parent_id))
    ctx.db.flush()
    return to_out(ctx.db, [student])[0]


@router.get("/{student_id}", response_model=StudentOut)
def get_student(student_id: UUID, ctx: Ctx = Depends(get_ctx)):
    return to_out(ctx.db, [get_visible_student(ctx, student_id)])[0]


@router.patch("/{student_id}", response_model=StudentOut)
def update_student(student_id: UUID, body: StudentPatch, ctx: Ctx = Depends(require("owner"))):
    student = get_visible_student(ctx, student_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(student, key, value)
    ctx.db.flush()
    return to_out(ctx.db, [student])[0]


@router.delete("/{student_id}", status_code=204)
def delete_student(student_id: UUID, ctx: Ctx = Depends(require("owner"))):
    ctx.db.delete(get_visible_student(ctx, student_id))
    ctx.db.flush()  # surfaces the invoice FK (RESTRICT) as a 409 here


@router.put("/{student_id}/parents/{user_id}", status_code=204)
def link_parent(student_id: UUID, user_id: UUID, ctx: Ctx = Depends(require("owner"))):
    get_visible_student(ctx, student_id)
    ensure_member_role(ctx.db, user_id, {"parent"}, "parent")
    if not ctx.db.get(StudentParent, (student_id, user_id)):
        ctx.db.add(StudentParent(student_id=student_id, parent_user_id=user_id))


@router.delete("/{student_id}/parents/{user_id}", status_code=204)
def unlink_parent(student_id: UUID, user_id: UUID, ctx: Ctx = Depends(require("owner"))):
    link = ctx.db.get(StudentParent, (student_id, user_id))
    if not link:
        raise not_found("Parent link")
    ctx.db.delete(link)


@router.get("/{student_id}/attendance", response_model=list[AttendanceEntry])
def student_attendance(
    student_id: UUID,
    from_: date = Query(alias="from"),
    to: date = Query(),
    ctx: Ctx = Depends(require("owner", "parent")),
):
    get_visible_student(ctx, student_id)
    rows = ctx.db.execute(
        select(Attendance, SchoolClass.name)
        .join(SchoolClass, SchoolClass.id == Attendance.class_id)
        .where(Attendance.student_id == student_id, Attendance.session_date.between(from_, to))
        .order_by(Attendance.session_date.desc(), SchoolClass.name)
    ).all()
    return [
        AttendanceEntry(
            session_date=a.session_date, class_id=a.class_id, class_name=name, status=a.status
        )
        for a, name in rows
    ]
