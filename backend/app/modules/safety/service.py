import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.campaigns.models import CampaignMember


def my_limits(db: Session, campaign_id: uuid.UUID, user_id: uuid.UUID) -> dict:
    return db.scalar(select(CampaignMember.safety).where(
        CampaignMember.campaign_id == campaign_id, CampaignMember.user_id == user_id)) or {}


def clean(items: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for t in items:
        t = " ".join(t.split())[:60]
        if t and t.casefold() not in seen:
            seen[t.casefold()] = t
    return list(seen.values())
