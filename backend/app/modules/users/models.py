
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    discord_id: Mapped[str | None] = mapped_column(String(32), unique=True)
    username: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(100))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    # Bump to invalidate every existing session cookie for this user.
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    # Local (non-Discord) accounts only, e.g. a site admin who never uses Discord.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Send notifications as Discord DMs too (Discord accounts only).
    discord_dms: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User {self.username}>"

    @property
    def has_password(self) -> bool:
        return self.password_hash is not None
