from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import audit
from app.deps import Ctx, get_ctx, require
from app.errors import AppError
from app.models import (
    Attendance,
    ClassSchedule,
    Enrollment,
    LessonNote,
    SchoolClass,
    Student,
    User,
)
from app.routers.classes import StudentBrief, get_visible_class, visible_classes
from app.routers.students import visible_students
from app.schedule import at_bkk, days_matching, today_bkk

router = APIRouter(tags=["attendance"])

Status = Literal["present", "absent", "late"]


class AttendanceRow(BaseModel):
    student_id: UUID
    full_name: str
    nickname: str | None
    status: Status | None


class SessionAttendance(BaseModel):
    class_id: UUID
    class_name: str
    session_date: date
    note: str | None
    records: list[AttendanceRow]


class Mark(BaseModel):
    student_id: UUID
    status: Status


class AttendanceIn(BaseModel):
    records: list[Mark] = Field(min_length=1)


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class SessionOut(BaseModel):
    class_id: UUID
    class_name: str
    session_date: date
    starts_at: datetime  # timezone-aware, +07:00
    ends_at: datetime
    teacher_name: str | None
    students: list[StudentBrief]


class ReportRow(BaseModel):
    student_id: UUID
    student_name: str
    class_id: UUID
    class_name: str
    present: int
    late: int
    absent: int
    attendance_rate: float  # (present + late) / sessions recorded


def check_session_day(db: Session, cls: SchoolClass, day: date) -> None:
    weekdays = set(
        db.scalars(select(ClassSchedule.weekday).where(ClassSchedule.class_id == cls.id))
    )
    if day.weekday() not in weekdays:
        raise AppError(422, "not_a_session_day", f"{cls.name} has no session on {day:%A %d %b}")


def session_attendance(db: Session, cls: SchoolClass, day: date) -> SessionAttendance:
    students = db.scalars(
        select(Student)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .where(Enrollment.class_id == cls.id)
        .order_by(Student.full_name)
    ).all()
    statuses = dict(
        db.execute(
            select(Attendance.student_id, Attendance.status).where(
                Attendance.class_id == cls.id, Attendance.session_date == day
            )
        ).all()
    )
    note = db.scalar(
        select(LessonNote.body).where(LessonNote.class_id == cls.id, LessonNote.session_date == day)
    )
    return SessionAttendance(
        class_id=cls.id,
        class_name=cls.name,
        session_date=day,
        note=note,
        records=[
            AttendanceRow(
                student_id=s.id,
                full_name=s.full_name,
                nickname=s.nickname,
                status=statuses.get(s.id),
            )
            for s in students
        ],
    )


def writable_session(ctx: Ctx, class_id: UUID, day: date) -> SchoolClass:
    cls = get_visible_class(ctx, class_id)  # teachers only see their own classes -> 404
    check_session_day(ctx.db, cls, day)
    if day > today_bkk():
        raise AppError(422, "future_session", "You can't record a session that hasn't happened")
    return cls


@router.get("/classes/{class_id}/sessions/{day}/attendance", response_model=SessionAttendance)
def get_attendance(class_id: UUID, day: date, ctx: Ctx = Depends(require("owner", "teacher"))):
    cls = get_visible_class(ctx, class_id)
    check_session_day(ctx.db, cls, day)
    return session_attendance(ctx.db, cls, day)


@router.put("/classes/{class_id}/sessions/{day}/attendance", response_model=SessionAttendance)
def mark_attendance(
    class_id: UUID, day: date, body: AttendanceIn, ctx: Ctx = Depends(require("owner", "teacher"))
):
    cls = writable_session(ctx, class_id, day)
    db = ctx.db
    enrolled = set(db.scalars(select(Enrollment.student_id).where(Enrollment.class_id == cls.id)))
    existing = {
        a.student_id: a
        for a in db.scalars(
            select(Attendance).where(Attendance.class_id == cls.id, Attendance.session_date == day)
        )
    }
    for mark in body.records:
        if mark.student_id not in enrolled:
            raise AppError(422, "not_enrolled", "A student in the list is not in this class")
        record = existing.get(mark.student_id)
        if record is None:
            db.add(
                Attendance(
                    class_id=cls.id,
                    student_id=mark.student_id,
                    session_date=day,
                    status=mark.status,
                    marked_by=ctx.user.id,
                )
            )
        elif record.status != mark.status:
            audit(
                db,
                ctx.user.id,
                "attendance.edited",
                "attendance",
                record.id,
                {"status": record.status, "date": str(day)},
                {"status": mark.status, "date": str(day)},
            )
            record.status, record.marked_by = mark.status, ctx.user.id
    db.flush()
    return session_attendance(db, cls, day)


@router.put("/classes/{class_id}/sessions/{day}/note", response_model=SessionAttendance)
def write_note(
    class_id: UUID, day: date, body: NoteIn, ctx: Ctx = Depends(require("owner", "teacher"))
):
    cls = writable_session(ctx, class_id, day)
    note = ctx.db.scalar(
        select(LessonNote).where(LessonNote.class_id == cls.id, LessonNote.session_date == day)
    )
    if note:
        note.body, note.author_id = body.body, ctx.user.id
    else:
        ctx.db.add(
            LessonNote(class_id=cls.id, session_date=day, author_id=ctx.user.id, body=body.body)
        )
    ctx.db.flush()
    return session_attendance(ctx.db, cls, day)


@router.get("/schedule", response_model=list[SessionOut])
def schedule(
    from_: date = Query(alias="from"),
    to: date = Query(),
    ctx: Ctx = Depends(get_ctx),
):
    """Concrete sessions in a date range, for whatever classes the caller can see."""
    if not timedelta(0) <= to - from_ <= timedelta(days=62):
        raise AppError(422, "bad_range", "'to' must be on or after 'from', at most 62 days later")
    classes = ctx.db.scalars(visible_classes(ctx).where(SchoolClass.active)).all()
    ids = [c.id for c in classes]
    slots = ctx.db.scalars(select(ClassSchedule).where(ClassSchedule.class_id.in_(ids))).all()
    teacher_names = dict(
        ctx.db.execute(
            select(User.id, User.full_name).where(
                User.id.in_({c.teacher_user_id for c in classes if c.teacher_user_id})
            )
        ).all()
    )
    students_by_class: dict[UUID, list[StudentBrief]] = {}
    visible = visible_students(ctx).subquery()
    for class_id, s_id, name, nick in ctx.db.execute(
        select(Enrollment.class_id, visible.c.id, visible.c.full_name, visible.c.nickname)
        .join(visible, visible.c.id == Enrollment.student_id)
        .where(Enrollment.class_id.in_(ids))
        .order_by(visible.c.full_name)
    ):
        students_by_class.setdefault(class_id, []).append(
            StudentBrief(id=s_id, full_name=name, nickname=nick)
        )

    by_id = {c.id: c for c in classes}
    sessions = [
        SessionOut(
            class_id=slot.class_id,
            class_name=by_id[slot.class_id].name,
            session_date=day,
            starts_at=at_bkk(day, slot.start_time),
            ends_at=at_bkk(day, slot.end_time),
            teacher_name=teacher_names.get(by_id[slot.class_id].teacher_user_id),
            students=students_by_class.get(slot.class_id, []),
        )
        for slot in slots
        for day in days_matching([slot.weekday], from_, to)
    ]
    return sorted(sessions, key=lambda s: (s.starts_at, s.class_name))


@router.get("/reports/attendance", response_model=list[ReportRow])
def attendance_report(
    from_: date = Query(alias="from"),
    to: date = Query(),
    class_id: UUID | None = None,
    ctx: Ctx = Depends(require("owner")),
):
    count = lambda status: func.count().filter(Attendance.status == status)  # noqa: E731
    stmt = (
        select(
            Attendance.student_id,
            Student.full_name,
            Attendance.class_id,
            SchoolClass.name,
            count("present"),
            count("late"),
            count("absent"),
        )
        .join(Student, Student.id == Attendance.student_id)
        .join(SchoolClass, SchoolClass.id == Attendance.class_id)
        .where(Attendance.session_date.between(from_, to))
        .group_by(Attendance.student_id, Student.full_name, Attendance.class_id, SchoolClass.name)
        .order_by(Student.full_name, SchoolClass.name)
    )
    if class_id:
        stmt = stmt.where(Attendance.class_id == class_id)
    return [
        ReportRow(
            student_id=sid,
            student_name=sname,
            class_id=cid,
            class_name=cname,
            present=p,
            late=late,
            absent=a,
            attendance_rate=round((p + late) / (p + late + a), 3),
        )
        for sid, sname, cid, cname, p, late, a in ctx.db.execute(stmt)
    ]
