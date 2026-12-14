import uuid

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class MediaFile(IdMixin, TimestampMixin, Base):
    __tablename__ = "media_files"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    uploader_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(30))  # tile, map, portrait, attachment
    content_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    # Relative to STORAGE_PATH. Never derived from the uploaded filename.
    path: Mapped[str] = mapped_column(String(300))
    # "members" = any campaign member, "dm" = DMs and admins only.
    visibility: Mapped[str] = mapped_column(String(20), default="members")
