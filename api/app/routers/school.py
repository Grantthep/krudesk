from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app.audit import audit
from app.deps import Ctx, Page, PageParams, get_ctx, page_params, require
from app.errors import AppError, not_found
from app.models import Membership, Tenant, User
from app.promptpay import normalize_id

router = APIRouter(tags=["school"])


class SchoolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    promptpay_id: str | None


class SchoolPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    promptpay_id: str | None = None

    @field_validator("promptpay_id")
    @classmethod
    def check_promptpay(cls, v: str | None) -> str | None:
        return normalize_id(v) if v else None


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    full_name: str
    role: str
    joined_at: datetime


@router.get("/school", response_model=SchoolOut)
def get_school(ctx: Ctx = Depends(get_ctx)):
    return ctx.db.get(Tenant, ctx.tenant_id)


@router.patch("/school", response_model=SchoolOut)
def update_school(body: SchoolPatch, ctx: Ctx = Depends(require("owner"))):
    school = ctx.db.get(Tenant, ctx.tenant_id)
    changes = body.model_dump(exclude_unset=True)
    before = {k: getattr(school, k) for k in changes}
    for key, value in changes.items():
        setattr(school, key, value)
    audit(ctx.db, ctx.user.id, "school.updated", "school", school.id, before, changes)
    return school


@router.get("/members", response_model=Page[MemberOut])
def list_members(
    role: Literal["owner", "teacher", "parent"] | None = None,
    ctx: Ctx = Depends(require("owner")),
    page: PageParams = Depends(page_params),
):
    stmt = select(Membership, User).join(User, User.id == Membership.user_id)
    if role:
        stmt = stmt.where(Membership.role == role)
    stmt = stmt.order_by(Membership.role, User.full_name)
    return page.fetch(
        ctx.db,
        stmt,
        lambda rows: [
            MemberOut(
                user_id=u.id,
                email=u.email,
                full_name=u.full_name,
                role=m.role,
                joined_at=m.created_at,
            )
            for m, u in rows
        ],
    )


@router.delete("/members/{user_id}", status_code=204)
def remove_member(user_id: UUID, ctx: Ctx = Depends(require("owner"))):
    if user_id == ctx.user.id:
        raise AppError(422, "cannot_remove_self", "You cannot remove yourself")
    membership = ctx.db.scalar(select(Membership).where(Membership.user_id == user_id))
    if not membership:
        raise not_found("Member")
    ctx.db.delete(membership)
    audit(ctx.db, ctx.user.id, "member.removed", "user", user_id, {"role": membership.role})
