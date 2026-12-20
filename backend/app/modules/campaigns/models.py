import enum
import secrets
import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, JSONType, TimestampMixin
from app.modules.users.models import User


class Role(enum.StrEnum):
    player = "player"
    dm = "dm"
    admin = "admin"

    @property
    def rank(self) -> int:
        return {"player": 1, "dm": 2, "admin": 3}[self.value]


def new_join_code() -> str:
    return secrets.token_urlsafe(9)


class Campaign(IdMixin, TimestampMixin, Base):
    __tablename__ = "campaigns"

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    ruleset_key: Mapped[str] = mapped_column(String(50), default="dnd5e_2014")
    join_code: Mapped[str] = mapped_column(String(32), unique=True, default=new_join_code)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # IANA zone used to enter and display session times; each viewer also sees their own local time.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")

    # Character rules
    char_auto_approve: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    char_limit_per_player: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    default_starting_xp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    default_starting_gold: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # xp = level comes from XP; milestone = level comes from levels the DM hands out (ledger "lvl").
    progression: Mapped[str] = mapped_column(String(10), default="xp", server_default="xp")
    # Dice formula for rolling ability scores in Marches (rolled six times); empty turns stat rolling off.
    stat_roll_formula: Mapped[str] = mapped_column(String(40), default="4d6kh3", server_default="4d6kh3")
    # Players roll hit points for each new level in Marches (posted to Discord when it is linked).
    hp_rolls: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    # Adventure rules
    signup_requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # fifo = first come first served; fewest_recent = fewest sessions in the last 30 days, then first come
    waitlist_policy: Mapped[str] = mapped_column(String(20), default="fifo", server_default="fifo")
    # Players may propose adventures for a DM to claim.
    player_proposals: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    # Discord settings (ids as strings): guild_id, adventure_forum_id, character_forum_id,
    # rewards_channel_id, recap_channel_id, proposals_channel_id, rolls_channel_id, ping_role_id, events (bool), role_map {role: discord role id}.
    discord: Mapped[dict] = mapped_column(JSONType, default=dict, server_default="{}")
    # Table safety: {"lines": [...], "veils": [...], "tools": "how we pause or skip", "content_notes": [...]}
    safety: Mapped[dict] = mapped_column(JSONType, default=dict, server_default="{}")
    # In-world calendar (see worldcal.calendar): months, weekdays, era, pace, current_day, anchor_real.
    world_calendar: Mapped[dict] = mapped_column(JSONType, default=dict, server_default="{}")

    members: Mapped[list["CampaignMember"]] = relationship(back_populates="campaign", cascade="all, delete-orphan")


class CampaignMember(IdMixin, TimestampMixin, Base):
    __tablename__ = "campaign_members"
    __table_args__ = (UniqueConstraint("campaign_id", "user_id", name="uq_campaign_members_campaign_user"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default=Role.player.value)
    # Opt-in: tell me when an adventure opens that one of my characters can join.
    notify_new_adventures: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # The member's own limits {"lines": [...], "veils": [...], "note": ""}: seen by them and the DMs only.
    safety: Mapped[dict] = mapped_column(JSONType, default=dict, server_default="{}")

    campaign: Mapped[Campaign] = relationship(back_populates="members")
    user: Mapped[User] = relationship()
