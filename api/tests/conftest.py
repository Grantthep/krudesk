"""Tests run against real PostgreSQL (RLS doesn't exist in SQLite), in a separate database."""

import tempfile
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.engine import make_url

from app.config import settings

TEST_DB = "krudesk_test"
# Point the app at the test database BEFORE app.db creates its engine.
settings.database_url = (
    make_url(settings.database_url).set(database=TEST_DB).render_as_string(hide_password=False)
)
settings.migration_database_url = (
    make_url(settings.migration_database_url)
    .set(database=TEST_DB)
    .render_as_string(hide_password=False)
)
settings.upload_dir = tempfile.mkdtemp(prefix="krudesk-uploads-")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db import SessionLocal, engine
from app.main import app
from app.schedule import today_bkk
from app.seed import DEMO_PASSWORD, SeededSchool, seed

API_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def owner_engine():
    admin = create_engine(
        make_url(settings.migration_database_url).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    admin.dispose()
    command.upgrade(Config(str(API_DIR / "alembic.ini")), "head")
    owner = create_engine(settings.migration_database_url)
    yield owner
    owner.dispose()
    engine.dispose()


@pytest.fixture
def world(owner_engine) -> dict[str, SeededSchool]:
    """Fresh copy of the two demo schools for every test."""
    with owner_engine.begin() as conn:
        tables = conn.scalars(
            text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename <> 'alembic_version'"
            )
        ).all()
        conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        schools = seed(db)
        db.commit()
    return schools


@pytest.fixture
def client(owner_engine) -> TestClient:
    return TestClient(app)


@pytest.fixture
def login(owner_engine):
    """login(email) -> a TestClient carrying that user's session cookie."""

    def _login(email: str, password: str = DEMO_PASSWORD) -> TestClient:
        c = TestClient(app)
        r = c.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return c

    return _login


# Demo accounts (see app/seed.py)
OWNER_A = "owner@sukhumvit.example.com"
OWNER_B = "owner@chiangmai.example.com"
SOMCHAI = "somchai@sukhumvit.example.com"  # teacher A
PLOY = "ploy@example.com"  # teacher at A, parent at B
NIDA = "nida@example.com"  # parent A (Pai, Krit)
TOM = "tom@example.com"  # parent A (Mew)
ARTHIT = "arthit@chiangmai.example.com"  # teacher B


def last_session_day(weekdays: set[int], before: date | None = None) -> date:
    """Most recent date (today or earlier) falling on one of the class's weekdays."""
    day = before or today_bkk()
    while day.weekday() not in weekdays:
        day -= timedelta(days=1)
    return day
