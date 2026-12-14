import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.db import Base, IdMixin, JSONType, utcnow


class AuditLog(IdMixin, Base):
    __tablename__ = "audit_logs"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(50))
    target_id: Mapped[str | None] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


def audit(
    db: Session,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    campaign_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: Any = None,
    **data: Any,
) -> None:
    """Record an audit entry in the caller's transaction (committed with the change it describes)."""
    db.add(
        AuditLog(
            action=action,
            actor_id=actor_id,
            campaign_id=campaign_id,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            data={k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in data.items()},
        )
    )
