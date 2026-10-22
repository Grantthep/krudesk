"""Request dependencies: who is calling, which school, which role, and pagination."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar
from uuid import UUID

from fastapi import Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db import DbSession, set_context
from app.errors import AppError, forbidden
from app.models import AuthSession, Membership, User
from app.security import hash_token, utcnow

COOKIE = "krudesk_session"


@dataclass
class Auth:
    db: Session
    user: User
    session: AuthSession


@dataclass
class Ctx(Auth):
    tenant_id: UUID
    role: str


def get_auth(request: Request, db: DbSession) -> Auth:
    token = request.cookies.get(COOKIE)
    session = db.get(AuthSession, hash_token(token)) if token else None
    if not session or session.expires_at <= utcnow():
        raise AppError(401, "unauthorized", "Please log in")
    user = db.get(User, session.user_id)
    # From here on, every query in this transaction is filtered by RLS to this school.
    set_context(db, session.active_tenant_id, user.id)
    return Auth(db, user, session)


def get_ctx(auth: Auth = Depends(get_auth)) -> Ctx:
    tenant_id = auth.session.active_tenant_id
    membership = tenant_id and auth.db.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_id, Membership.user_id == auth.user.id
        )
    )
    if not membership:
        raise AppError(403, "no_active_school", "Choose a school you belong to first")
    return Ctx(auth.db, auth.user, auth.session, tenant_id, membership.role)


def require(*roles: str) -> Callable[..., Ctx]:
    """Role guard used on every endpoint. The UI hides buttons; this is what actually enforces."""

    def dependency(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if ctx.role not in roles:
            raise forbidden()
        return ctx

    return dependency


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


@dataclass
class PageParams:
    limit: int
    offset: int

    def fetch(
        self, db: Session, stmt: Select, convert: Callable[[list[Any]], list] | None = None
    ) -> dict:
        total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
        rows = db.execute(stmt.limit(self.limit).offset(self.offset)).all()
        items = convert(rows) if convert else [r[0] for r in rows]
        return {"items": items, "total": total, "limit": self.limit, "offset": self.offset}


def page_params(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> PageParams:
    return PageParams(limit, offset)
