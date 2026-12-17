"""Discord -> Marches: a DM role given or taken away by hand in Discord changes the Marches role.

Marches -> Discord is the outbox's "member" item (service.member_payload). This is the other way,
for the DM role only. Admin is never granted from Discord: anyone with Manage Roles there could
otherwise make themselves a Marches admin. A campaign admin's role is never changed from Discord.

When the Discord user hasn't signed in to Marches or joined the campaign yet, the change is
remembered in campaign.discord["pending_dm"] and applied when they join.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.modules.campaigns.models import Campaign, CampaignMember, Role
from app.modules.discord.outbox import cfg, enqueue
from app.modules.users.models import User

PENDING = "pending_dm"


def campaign_for_guild(db: Session, guild_id: str) -> Campaign | None:
    for c in db.scalars(select(Campaign).where(Campaign.archived.is_(False))):
        if cfg(c).get("guild_id") == guild_id:
            return c
    return None


def _set_pending(camp: Campaign, discord_id: str, want_dm: bool) -> None:
    pending = set(cfg(camp).get(PENDING) or [])
    pending = pending | {discord_id} if want_dm else pending - {discord_id}
    camp.discord = {**cfg(camp), PENDING: sorted(pending)}  # new dict so the JSON column saves


def _set_role(db: Session, camp: Campaign, member: CampaignMember, want_dm: bool) -> bool:
    if member.role == Role.admin.value:
        return False
    new = Role.dm.value if want_dm else Role.player.value
    if member.role == new:
        return False
    old, member.role = member.role, new
    audit(db, "member.role", actor_id=None, campaign_id=camp.id, target_type="user", target_id=member.user_id,
          old=old, new=new, via="discord")
    enqueue(db, camp.id, "member", member.user_id)  # brings the player role etc. in line too
    return True


def discord_role_change(db: Session, camp: Campaign, discord_id: str, added: list[str], removed: list[str]) -> str:
    """Apply a Discord role change. Returns what happened: ignored, unchanged, changed or pending."""
    dm_role = (cfg(camp).get("role_map") or {}).get("dm")
    if not dm_role or (dm_role not in added and dm_role not in removed):
        return "ignored"
    want_dm = dm_role in added
    user = db.scalar(select(User).where(User.discord_id == discord_id))
    member = user and db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == camp.id,
                                                              CampaignMember.user_id == user.id))
    if not member:
        _set_pending(camp, discord_id, want_dm)
        return "pending"
    _set_pending(camp, discord_id, False)
    return "changed" if _set_role(db, camp, member, want_dm) else "unchanged"


def apply_pending(db: Session, camp: Campaign, user: User) -> None:
    """Called when someone joins: a DM role they were given in Discord beforehand takes effect."""
    if not user.discord_id or user.discord_id not in (cfg(camp).get(PENDING) or []):
        return
    member = db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == camp.id,
                                                    CampaignMember.user_id == user.id))
    _set_pending(camp, user.discord_id, False)
    if member:
        _set_role(db, camp, member, True)
