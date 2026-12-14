import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import publish_user
from app.modules.notifications.models import Notification


def notify(
    db: Session, user_id: uuid.UUID | None, campaign_id: uuid.UUID, kind: str, text: str, link: str = "",
    **data: Any,
) -> None:
    """Queue a notification in the caller's transaction. Call flush_events after commit."""
    if user_id is None:
        return
    db.add(Notification(user_id=user_id, campaign_id=campaign_id, kind=kind, text=text, link=link,
                        data={k: str(v) for k, v in data.items()}))
    db.info.setdefault("notified", set()).add((campaign_id, user_id))


def flush_events(db: Session) -> None:
    for campaign_id, user_id in db.info.pop("notified", set()):
        publish_user(user_id, "notifications.updated", campaign_id=campaign_id)
