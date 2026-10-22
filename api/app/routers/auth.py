from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import DbSession, set_context
from app.deps import COOKIE, Auth, get_auth
from app.errors import AppError, not_found
from app.models import AuthSession, LoginAttempt, Membership, Tenant, User
from app.promptpay import normalize_id
from app.security import (
    DUMMY_HASH,
    hash_password,
    hash_token,
    new_token,
    utcnow,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

MAX_FAILED_LOGINS = 5
LOGIN_WINDOW = timedelta(minutes=15)


class SignupIn(BaseModel):
    school_name: str = Field(min_length=2, max_length=120)
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    promptpay_id: str | None = None

    @field_validator("promptpay_id")
    @classmethod
    def check_promptpay(cls, v: str | None) -> str | None:
        return normalize_id(v) if v else None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class SwitchIn(BaseModel):
    school_id: UUID


class UserOut(BaseModel):
    id: UUID
    email: str
    full_name: str


class SchoolRole(BaseModel):
    id: UUID
    name: str
    role: str


class MeOut(BaseModel):
    user: UserOut
    active_school: SchoolRole | None
    schools: list[SchoolRole]


def me_out(db: Session, user: User, active_tenant_id: UUID | None) -> MeOut:
    # Relies on the "own memberships" RLS policies, so app.user_id must be set.
    rows = db.execute(
        select(Tenant.id, Tenant.name, Membership.role)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at)
    ).all()
    schools = [SchoolRole(id=r.id, name=r.name, role=r.role) for r in rows]
    return MeOut(
        user=UserOut(id=user.id, email=user.email, full_name=user.full_name),
        active_school=next((s for s in schools if s.id == active_tenant_id), None),
        schools=schools,
    )


def start_session(db: Session, response: Response, user: User, tenant_id: UUID | None) -> None:
    token = new_token()
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            active_tenant_id=tenant_id,
            expires_at=utcnow() + timedelta(days=settings.session_days),
        )
    )
    # HttpOnly: JS can't read it (XSS can't steal it). SameSite=Lax: other sites can't make
    # the browser send it on cross-site POSTs, which blocks CSRF.
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


@router.post("/signup", response_model=MeOut, status_code=201)
def signup(body: SignupIn, response: Response, db: DbSession):
    """Create an owner account together with a new school."""
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise AppError(409, "email_taken", "An account with this email already exists")
    user = User(
        email=body.email, password_hash=hash_password(body.password), full_name=body.full_name
    )
    db.add(user)
    db.flush()
    tenant_id = uuid4()
    # Set the context to the new school first so RLS allows inserting its rows.
    set_context(db, tenant_id, user.id)
    db.add(Tenant(id=tenant_id, name=body.school_name, promptpay_id=body.promptpay_id))
    db.flush()
    db.add(Membership(user_id=user.id, role="owner"))
    start_session(db, response, user, tenant_id)
    db.flush()
    return me_out(db, user, tenant_id)


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: DbSession):
    ip = request.client.host if request.client else "unknown"
    failures = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(
            LoginAttempt.email == body.email,
            LoginAttempt.ip == ip,
            LoginAttempt.attempted_at > utcnow() - LOGIN_WINDOW,
        )
    )
    if failures >= MAX_FAILED_LOGINS:
        raise AppError(
            429,
            "too_many_attempts",
            "Too many failed logins. Try again in 15 minutes.",
            headers={"Retry-After": str(int(LOGIN_WINDOW.total_seconds()))},
        )

    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(user.password_hash if user else DUMMY_HASH, body.password) or not user:
        db.add(LoginAttempt(email=body.email, ip=ip))
        db.commit()  # keep the failed attempt even though the request errors
        raise AppError(401, "invalid_credentials", "Wrong email or password")

    set_context(db, None, user.id)
    first_school = db.scalar(
        select(Membership.tenant_id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at)
        .limit(1)
    )
    start_session(db, response, user, first_school)
    return me_out(db, user, first_school)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DbSession):
    if token := request.cookies.get(COOKIE):
        if session := db.get(AuthSession, hash_token(token)):
            db.delete(session)
    response.delete_cookie(COOKIE)


@router.get("/me", response_model=MeOut)
def me(auth: Auth = Depends(get_auth)):
    return me_out(auth.db, auth.user, auth.session.active_tenant_id)


@router.post("/switch-school", response_model=MeOut)
def switch_school(body: SwitchIn, auth: Auth = Depends(get_auth)):
    is_member = auth.db.scalar(
        select(Membership.id).where(
            Membership.user_id == auth.user.id, Membership.tenant_id == body.school_id
        )
    )
    if not is_member:
        raise not_found("School")
    auth.session.active_tenant_id = body.school_id
    auth.db.flush()
    return me_out(auth.db, auth.user, body.school_id)
