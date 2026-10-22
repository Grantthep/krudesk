"""Demo data: two schools with every role, so a recruiter can log in and try everything.

Run: python -m app.seed   (does nothing if the demo data already exists)
The test suite uses the same function, so the demo data is also the test fixture.
"""

import random
import secrets
import struct
import zlib
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from functools import cache
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, set_context
from app.invoicing import generate_invoices, transition
from app.models import (
    Attendance,
    ClassSchedule,
    Enrollment,
    Invite,
    Invoice,
    LessonNote,
    Membership,
    PaymentSlip,
    SchoolClass,
    Student,
    StudentParent,
    Tenant,
    User,
)
from app.schedule import days_matching, today_bkk
from app.security import hash_password, hash_token, utcnow

DEMO_PASSWORD = "demo1234"


@cache
def demo_slip_png(width: int = 240, height: int = 360) -> bytes:
    """A slip-looking placeholder image (green bank header, grey 'text' lines), stdlib only."""
    green, grey, dark = (21, 128, 61), (203, 213, 225), (51, 65, 85)
    # (top, left, right, height, colour)
    bars = [
        (80, 30, 210, 10, grey),
        (100, 30, 150, 10, grey),
        (140, 30, 120, 8, grey),
        (156, 30, 190, 14, dark),
        (200, 30, 210, 8, grey),
        (216, 30, 170, 8, grey),
        (260, 60, 180, 22, dark),
        (310, 30, 210, 8, grey),
    ]
    rows = []
    for y in range(height):
        row = bytearray([0])  # PNG filter type 0 for this scanline
        for x in range(width):
            rgb = green if y < 50 else (255, 255, 255)
            for top, left, right, h, colour in bars:
                if top <= y < top + h and left <= x < right:
                    rgb = colour
            row += bytes(rgb)
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + chunk(b"IEND", b"")
    )


SCHOOLS = [
    {
        "key": "a",
        "name": "Sukhumvit Tutoring Center",
        "promptpay_id": "0812345678",
        "owner": ("owner@sukhumvit.example.com", "Anan Wattana"),
        "teachers": [
            ("somchai@sukhumvit.example.com", "Kru Somchai"),
            ("ploy@example.com", "Kru Ploy"),  # also a parent at school B
        ],
        "parents": [("nida@example.com", "Nida Srisuk"), ("tom@example.com", "Tom Chaiyaporn")],
        # (full name, nickname, parent email)
        "students": [
            ("Pailin Srisuk", "Pai", "nida@example.com"),
            ("Krit Srisuk", "Krit", "nida@example.com"),
            ("Mew Chaiyaporn", "Mew", "tom@example.com"),
        ],
        # (name, subject, teacher email, fee in baht, [(weekday, start, end)], [nicknames])
        "classes": [
            (
                "P.6 Math",
                "Math",
                "somchai@sukhumvit.example.com",
                2500,
                [(0, "17:00", "18:30"), (2, "17:00", "18:30")],
                ["Pai", "Mew"],
            ),
            (
                "English Conversation",
                "English",
                "ploy@example.com",
                1800,
                [(5, "10:00", "12:00")],
                ["Pai", "Krit"],
            ),
            (
                "Science Lab",
                "Science",
                "somchai@sukhumvit.example.com",
                2000,
                [(3, "16:30", "18:00")],
                ["Krit", "Mew"],
            ),
        ],
    },
    {
        "key": "b",
        "name": "Chiang Mai Bright Kids",
        "promptpay_id": "0105556123456",
        "owner": ("owner@chiangmai.example.com", "Malee Inthanon"),
        "teachers": [("arthit@chiangmai.example.com", "Kru Arthit")],
        "parents": [("ploy@example.com", "Kru Ploy"), ("somsak@example.com", "Somsak Boonmee")],
        "students": [
            ("Fah Rattanakul", "Fah", "ploy@example.com"),
            ("Ton Boonmee", "Ton", "somsak@example.com"),
        ],
        "classes": [
            (
                "O-NET Prep Math",
                "Math",
                "arthit@chiangmai.example.com",
                3000,
                [(1, "18:00", "19:30"), (3, "18:00", "19:30")],
                ["Fah", "Ton"],
            ),
            (
                "Thai Reading",
                "Thai",
                "arthit@chiangmai.example.com",
                1500,
                [(6, "09:00", "10:30")],
                ["Fah"],
            ),
        ],
    },
]


@dataclass
class SeededSchool:
    tenant_id: UUID
    users: dict[str, UUID] = field(default_factory=dict)  # email -> id
    students: dict[str, UUID] = field(default_factory=dict)  # nickname -> id
    classes: dict[str, UUID] = field(default_factory=dict)  # name -> id
    invoices: list[UUID] = field(default_factory=list)
    invite_url: str = ""


def _user(db: Session, email: str, name: str, password_hash: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        user = User(email=email, full_name=name, password_hash=password_hash)
        db.add(user)
        db.flush()
    return user


def _hm(s: str) -> time:
    return time.fromisoformat(s)


def seed_school(db: Session, spec: dict, password_hash: str, today: date) -> SeededSchool:
    rng = random.Random(spec["key"])  # deterministic demo data
    school = SeededSchool(tenant_id=uuid4())
    set_context(db, school.tenant_id, None)
    db.add(Tenant(id=school.tenant_id, name=spec["name"], promptpay_id=spec["promptpay_id"]))
    db.flush()

    people = (
        [(spec["owner"], "owner")]
        + [(t, "teacher") for t in spec["teachers"]]
        + [(p, "parent") for p in spec["parents"]]
    )
    for (email, name), role in people:
        user = _user(db, email, name, password_hash)
        school.users[email] = user.id
        db.add(Membership(user_id=user.id, role=role))
    db.flush()
    owner_id = school.users[spec["owner"][0]]

    for full_name, nickname, parent_email in spec["students"]:
        student = Student(full_name=full_name, nickname=nickname)
        db.add(student)
        db.flush()
        school.students[nickname] = student.id
        db.add(StudentParent(student_id=student.id, parent_user_id=school.users[parent_email]))

    for name, subject, teacher, fee, slots, nicknames in spec["classes"]:
        cls = SchoolClass(
            name=name,
            subject=subject,
            teacher_user_id=school.users[teacher],
            monthly_fee_satang=fee * 100,
        )
        db.add(cls)
        db.flush()
        school.classes[name] = cls.id
        for weekday, start, end in slots:
            db.add(
                ClassSchedule(
                    class_id=cls.id, weekday=weekday, start_time=_hm(start), end_time=_hm(end)
                )
            )
        for nick in nicknames:
            db.add(Enrollment(class_id=cls.id, student_id=school.students[nick]))
        db.flush()

        # Two weeks of attendance history plus a lesson note per session.
        for day in days_matching([s[0] for s in slots], today - timedelta(days=14), today):
            for nick in nicknames:
                status = rng.choices(["present", "late", "absent"], [8, 1, 1])[0]
                db.add(
                    Attendance(
                        class_id=cls.id,
                        student_id=school.students[nick],
                        session_date=day,
                        status=status,
                        marked_by=school.users[teacher],
                    )
                )
            db.add(
                LessonNote(
                    class_id=cls.id,
                    session_date=day,
                    author_id=school.users[teacher],
                    body=f"{subject}: practiced unit exercises, homework p.{day.day}",
                )
            )
    db.flush()

    # Last month: first student paid, the rest left unpaid (so they show as overdue).
    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    for period in (last_month, this_month):
        generate_invoices(db, period)
        invoices = db.scalars(
            select(Invoice).where(Invoice.period == period).order_by(Invoice.total_satang.desc())
        ).all()
        for i, inv in enumerate(invoices):
            school.invoices.append(inv.id)
            if period == this_month and i == len(invoices) - 1:
                continue  # leave one draft
            transition(db, owner_id, inv, "send")
            if period == last_month and i == 0:
                transition(db, owner_id, inv, "mark_paid")
            elif period == this_month and i == 0:
                parent = db.scalar(
                    select(StudentParent.parent_user_id).where(
                        StudentParent.student_id == inv.student_id
                    )
                )
                relative = Path(str(school.tenant_id)) / f"{uuid4()}.png"
                target = Path(settings.upload_dir) / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(demo_slip_png())
                transition(db, parent, inv, "upload_slip")
                db.add(
                    PaymentSlip(
                        invoice_id=inv.id,
                        uploaded_by=parent,
                        file_path=relative.as_posix(),
                        content_type="image/png",
                    )
                )

    # One pending invite, so the invite flow can be tried from the seed output.
    token = f"{school.tenant_id}.{secrets.token_urlsafe(32)}"
    db.add(
        Invite(
            email=f"new.teacher.{spec['key']}@example.com",
            role="teacher",
            token_hash=hash_token(token),
            invited_by=owner_id,
            expires_at=utcnow() + timedelta(days=7),
        )
    )
    school.invite_url = f"{settings.public_url}/invite/{token}"
    db.flush()
    return school


def seed(db: Session, today: date | None = None) -> dict[str, SeededSchool]:
    # One hash shared by all demo users (same password) keeps seeding fast; never do this
    # for real accounts.
    password_hash = hash_password(DEMO_PASSWORD)
    today = today or today_bkk()
    return {spec["key"]: seed_school(db, spec, password_hash, today) for spec in SCHOOLS}


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == SCHOOLS[0]["owner"][0])):
            print("Demo data already exists; nothing to do.")
            return
        schools = seed(db)
        db.commit()
    print(f"Seeded {len(schools)} schools. Every demo password is: {DEMO_PASSWORD}\n")
    for spec in SCHOOLS:
        print(spec["name"])
        print(f"  owner    {spec['owner'][0]}")
        for email, _ in spec["teachers"]:
            print(f"  teacher  {email}")
        for email, _ in spec["parents"]:
            print(f"  parent   {email}")
        print(f"  pending invite link: {schools[spec['key']].invite_url}\n")


if __name__ == "__main__":
    main()
