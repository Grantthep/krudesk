from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.deps import Ctx, Page, PageParams, page_params, require
from app.models import AuditLog, User

router = APIRouter(tags=["audit"])


class AuditOut(BaseModel):
    id: int
    actor_user_id: UUID | None
    actor_name: str | None
    action: str
    entity_type: str
    entity_id: UUID | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    created_at: datetime


@router.get("/audit-log", response_model=Page[AuditOut])
def list_audit_log(
    entity_type: str | None = None,
    ctx: Ctx = Depends(require("owner")),
    page: PageParams = Depends(page_params),
):
    stmt = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    return page.fetch(
        ctx.db,
        stmt,
        lambda rows: [
            AuditOut(
                id=a.id,
                actor_user_id=a.actor_user_id,
                actor_name=name,
                action=a.action,
                entity_type=a.entity_type,
                entity_id=a.entity_id,
                before=a.before,
                after=a.after,
                created_at=a.created_at,
            )
            for a, name in rows
        ],
    )
