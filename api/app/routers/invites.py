import logging
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import DbSession, set_context
from app.deps import Ctx, Page, PageParams, page_params, require
from app.errors import AppError, not_found
from app.models import Invite, Membership, Tenant, User
from app.routers.auth import MeOut, me_out, start_session
from app.security import hash_password, hash_token, new_token, utcnow, verify_password

log = logging.getLogger("krudesk")
router = APIRouter(prefix="/invites", tags=["invites"])

Role = Literal["owner", "teacher", "parent"]


class InviteIn(BaseModel):
    email: EmailStr
    role: Role


class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InviteCreated(InviteOut):
    invite_url: str


class InvitePreview(BaseModel):
    school_name: str
    email: str
    role: str
    has_account: bool


class AcceptIn(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(None, min_length=1, max_length=120)


@router.post("", response_model=InviteCreated, status_code=201)
def create_invite(body: InviteIn, ctx: Ctx = Depends(require("owner"))):
    db = ctx.db
    existing_user = db.scalar(select(User.id).where(User.email == body.email))
    if existing_user and db.scalar(
        select(Membership.id).where(Membership.user_id == existing_user)
    ):
        raise AppError(409, "already_member", "This person is already a member of the school")

    # The token carries the school id so we can set the RLS context before looking it up.
    # The random secret part is what makes it unguessable; only its hash is stored.
    token = f"{ctx.tenant_id}.{new_token()}"
    invite = Invite(
        email=body.email,
        role=body.role,
        token_hash=hash_token(token),
        invited_by=ctx.user.id,
        expires_at=utcnow() + timedelta(days=7),
    )
    db.add(invite)
    db.flush()
    db.refresh(invite)
    url = f"{settings.public_url}/invite/{token}"
    log.warning("Invite for %s as %s: %s", body.email, body.role, url)  # dev stand-in for email
    return InviteCreated(**InviteOut.model_validate(invite).model_dump(), invite_url=url)


@router.get("", response_model=Page[InviteOut])
def list_invites(ctx: Ctx = Depends(require("owner")), page: PageParams = Depends(page_params)):
    return page.fetch(ctx.db, select(Invite).order_by(Invite.created_at.desc()))


@router.delete("/{invite_id}", status_code=204)
def delete_invite(invite_id: UUID, ctx: Ctx = Depends(require("owner"))):
    invite = ctx.db.get(Invite, invite_id)
    if not invite:
        raise not_found("Invite")
    ctx.db.delete(invite)


def find_open_invite(db: Session, token: str) -> Invite:
    tenant_part = token.partition(".")[0]
    try:
        tenant_id = UUID(tenant_part)
    except ValueError:
        raise not_found("Invite") from None
    set_context(db, tenant_id, None)
    invite = db.scalar(select(Invite).where(Invite.token_hash == hash_token(token)))
    if not invite or invite.accepted_at or invite.expires_at < utcnow():
        raise not_found("Invite")
    return invite


@router.get("/{token}", response_model=InvitePreview)
def preview_invite(token: str, db: DbSession):
    """Public: the accept page uses this to show which school is inviting."""
    invite = find_open_invite(db, token)
    return InvitePreview(
        school_name=db.get(Tenant, invite.tenant_id).name,
        email=invite.email,
        role=invite.role,
        has_account=db.scalar(select(User.id).where(User.email == invite.email)) is not None,
    )


@router.post("/{token}/accept", response_model=MeOut)
def accept_invite(token: str, body: AcceptIn, response: Response, db: DbSession):
    """New users pick a password; existing users prove who they are with their password."""
    invite = find_open_invite(db, token)
    user = db.scalar(select(User).where(User.email == invite.email))
    if user:
        if not verify_password(user.password_hash, body.password):
            raise AppError(401, "invalid_credentials", "Wrong password for your existing account")
    else:
        if not body.full_name:
            raise AppError(422, "validation_error", "full_name is required for a new account")
        user = User(
            email=invite.email,
            password_hash=hash_password(body.password),
            full_name=body.full_name,
        )
        db.add(user)
        db.flush()
    if db.scalar(select(Membership.id).where(Membership.user_id == user.id)):
        raise AppError(409, "already_member", "You are already a member of this school")

    db.add(Membership(user_id=user.id, role=invite.role))
    invite.accepted_at = utcnow()
    start_session(db, response, user, invite.tenant_id)
    set_context(db, invite.tenant_id, user.id)
    db.flush()
    return me_out(db, user, invite.tenant_id)
