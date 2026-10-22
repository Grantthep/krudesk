from collections.abc import Iterator
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import DateTime, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


def get_db() -> Iterator[Session]:
    """One transaction per request: commit on success, roll back on any error."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# scope="function": commit happens before the response is sent, not after (FastAPI's default),
# so a client never sees 200 for a write that then fails to commit.
DbSession = Annotated[Session, Depends(get_db, scope="function")]


def set_context(db: Session, tenant_id: UUID | None, user_id: UUID | None) -> None:
    # is_local=true behaves like SET LOCAL: the values vanish at commit/rollback,
    # so a pooled connection can never carry one request's tenant into the next.
    db.execute(
        text("SELECT set_config('app.tenant_id', :t, true), set_config('app.user_id', :u, true)"),
        {"t": str(tenant_id or ""), "u": str(user_id or "")},
    )
