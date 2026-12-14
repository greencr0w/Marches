import uuid
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from app.core.db import utcnow
from app.core.deps import DB, CurrentUser
from app.modules.notifications.models import Notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    campaign_id: uuid.UUID | None
    kind: str
    text: str
    link: str
    read_at: datetime | None


class ReadIn(BaseModel):
    ids: list[uuid.UUID] | None = None  # None = mark all read


@router.get("", response_model=list[NotificationOut])
def list_notifications(user: CurrentUser, db: DB, limit: int = 30) -> list[Notification]:
    return list(db.scalars(
        select(Notification).where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc()).limit(min(max(limit, 1), 100))
    ))


@router.post("/read", status_code=204)
def mark_read(body: ReadIn, user: CurrentUser, db: DB) -> None:
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids is not None:
        stmt = stmt.where(Notification.id.in_(body.ids))
    db.execute(stmt.values(read_at=utcnow()))
    db.commit()
