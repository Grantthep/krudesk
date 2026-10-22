from datetime import time
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session

from app.deps import Ctx, Page, PageParams, get_ctx, page_params, require
from app.errors import not_found
from app.models import ClassSchedule, Enrollment, SchoolClass, Student, StudentParent, User
from app.routers.students import ensure_member_role, get_visible_student

router = APIRouter(prefix="/classes", tags=["classes"])


class Slot(BaseModel):
    weekday: int = Field(ge=0, le=6, description="0 = Monday")
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def check_order(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class ClassIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    subject: str | None = Field(None, max_length=60)
    teacher_user_id: UUID | None = None
    monthly_fee_satang: int = Field(ge=0, le=100_000_000)
    schedule: list[Slot] = []


class ClassPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    subject: str | None = Field(None, max_length=60)
    teacher_user_id: UUID | None = None
    monthly_fee_satang: int | None = Field(None, ge=0, le=100_000_000)
    active: bool | None = None


class StudentBrief(BaseModel):
    id: UUID
    full_name: str
    nickname: str | None


class ClassOut(BaseModel):
    id: UUID
    name: str
    subject: str | None
    teacher_user_id: UUID | None
    teacher_name: str | None
    monthly_fee_satang: int
    active: bool
    schedule: list[Slot]
    student_count: int


class ClassDetail(ClassOut):
    students: list[StudentBrief]


def visible_classes(ctx: Ctx) -> Select:
    stmt = select(SchoolClass)
    if ctx.role == "teacher":
        stmt = stmt.where(SchoolClass.teacher_user_id == ctx.user.id)
    elif ctx.role == "parent":
        children = select(StudentParent.student_id).where(
            StudentParent.parent_user_id == ctx.user.id
        )
        stmt = stmt.where(
            SchoolClass.id.in_(
                select(Enrollment.class_id).where(Enrollment.student_id.in_(children))
            )
        )
    return stmt


def get_visible_class(ctx: Ctx, class_id: UUID) -> SchoolClass:
    cls = ctx.db.scalar(visible_classes(ctx).where(SchoolClass.id == class_id))
    if not cls:
        raise not_found("Class")
    return cls


def slots_by_class(db: Session, class_ids: list[UUID]) -> dict[UUID, list[Slot]]:
    out: dict[UUID, list[Slot]] = {}
    for s in db.scalars(
        select(ClassSchedule)
        .where(ClassSchedule.class_id.in_(class_ids))
        .order_by(ClassSchedule.weekday, ClassSchedule.start_time)
    ):
        out.setdefault(s.class_id, []).append(
            Slot(weekday=s.weekday, start_time=s.start_time, end_time=s.end_time)
        )
    return out


def to_out(db: Session, classes: list[SchoolClass]) -> list[ClassOut]:
    ids = [c.id for c in classes]
    slots = slots_by_class(db, ids)
    counts = dict(
        db.execute(
            select(Enrollment.class_id, func.count())
            .where(Enrollment.class_id.in_(ids))
            .group_by(Enrollment.class_id)
        ).all()
    )
    teacher_ids = {c.teacher_user_id for c in classes if c.teacher_user_id}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(teacher_ids))).all())
    return [
        ClassOut(
            id=c.id,
            name=c.name,
            subject=c.subject,
            teacher_user_id=c.teacher_user_id,
            teacher_name=names.get(c.teacher_user_id),
            monthly_fee_satang=c.monthly_fee_satang,
            active=c.active,
            schedule=slots.get(c.id, []),
            student_count=counts.get(c.id, 0),
        )
        for c in classes
    ]


def to_detail(db: Session, cls: SchoolClass) -> ClassDetail:
    students = db.scalars(
        select(Student)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .where(Enrollment.class_id == cls.id)
        .order_by(Student.full_name)
    )
    return ClassDetail(
        **to_out(db, [cls])[0].model_dump(),
        students=[
            StudentBrief(id=s.id, full_name=s.full_name, nickname=s.nickname) for s in students
        ],
    )


def replace_schedule(db: Session, class_id: UUID, slots: list[Slot]) -> None:
    db.execute(delete(ClassSchedule).where(ClassSchedule.class_id == class_id))
    db.add_all(ClassSchedule(class_id=class_id, **s.model_dump()) for s in slots)
    db.flush()


@router.get("", response_model=Page[ClassOut])
def list_classes(ctx: Ctx = Depends(get_ctx), page: PageParams = Depends(page_params)):
    stmt = visible_classes(ctx).order_by(SchoolClass.active.desc(), SchoolClass.name)
    return page.fetch(ctx.db, stmt, lambda rows: to_out(ctx.db, [r[0] for r in rows]))


@router.post("", response_model=ClassDetail, status_code=201)
def create_class(body: ClassIn, ctx: Ctx = Depends(require("owner"))):
    if body.teacher_user_id:
        ensure_member_role(ctx.db, body.teacher_user_id, {"teacher", "owner"}, "teacher")
    cls = SchoolClass(**body.model_dump(exclude={"schedule"}))
    ctx.db.add(cls)
    ctx.db.flush()
    replace_schedule(ctx.db, cls.id, body.schedule)
    return to_detail(ctx.db, cls)


@router.get("/{class_id}", response_model=ClassDetail)
def get_class(class_id: UUID, ctx: Ctx = Depends(get_ctx)):
    return to_detail(ctx.db, get_visible_class(ctx, class_id))


@router.patch("/{class_id}", response_model=ClassDetail)
def update_class(class_id: UUID, body: ClassPatch, ctx: Ctx = Depends(require("owner"))):
    cls = get_visible_class(ctx, class_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("teacher_user_id"):
        ensure_member_role(ctx.db, changes["teacher_user_id"], {"teacher", "owner"}, "teacher")
    for key, value in changes.items():
        setattr(cls, key, value)
    ctx.db.flush()
    return to_detail(ctx.db, cls)


@router.delete("/{class_id}", status_code=204)
def delete_class(class_id: UUID, ctx: Ctx = Depends(require("owner"))):
    ctx.db.delete(get_visible_class(ctx, class_id))
    ctx.db.flush()


@router.put("/{class_id}/schedule", response_model=ClassDetail)
def set_schedule(class_id: UUID, slots: list[Slot], ctx: Ctx = Depends(require("owner"))):
    cls = get_visible_class(ctx, class_id)
    replace_schedule(ctx.db, cls.id, slots)
    return to_detail(ctx.db, cls)


@router.put("/{class_id}/enrollments/{student_id}", status_code=204)
def enroll(class_id: UUID, student_id: UUID, ctx: Ctx = Depends(require("owner"))):
    get_visible_class(ctx, class_id)
    get_visible_student(ctx, student_id)
    if not ctx.db.get(Enrollment, (class_id, student_id)):
        ctx.db.add(Enrollment(class_id=class_id, student_id=student_id))


@router.delete("/{class_id}/enrollments/{student_id}", status_code=204)
def unenroll(class_id: UUID, student_id: UUID, ctx: Ctx = Depends(require("owner"))):
    enrollment = ctx.db.get(Enrollment, (class_id, student_id))
    if not enrollment:
        raise not_found("Enrollment")
    ctx.db.delete(enrollment)
