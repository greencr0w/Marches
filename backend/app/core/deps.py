import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import read_session
from app.modules.campaigns.models import Campaign, CampaignMember, Role
from app.modules.users.models import User

DB = Annotated[Session, Depends(get_db)]


def user_from_request(request: Request, db: Session) -> User | None:
    sess = read_session(request)
    if sess is None:
        return None
    user = db.get(User, sess[0])
    if user is None or user.session_version != sess[1]:
        return None
    return user


def get_current_user(request: Request, db: DB) -> User:
    user = user_from_request(request, db)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


class Membership:
    """The caller's standing in one campaign. Superusers act as campaign admins everywhere."""

    def __init__(self, campaign: Campaign, user: User, role: Role):
        self.campaign = campaign
        self.user = user
        self.role = role

    @property
    def is_dm(self) -> bool:
        return self.role.rank >= Role.dm.rank

    @property
    def is_admin(self) -> bool:
        return self.role is Role.admin


def get_membership(db: Session, campaign_id: uuid.UUID, user: User) -> Membership:
    campaign = db.get(Campaign, campaign_id)
    # 404 for non-members too, so campaign ids can't be probed.
    if campaign is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")
    member = (
        db.query(CampaignMember).filter_by(campaign_id=campaign_id, user_id=user.id).one_or_none()
    )
    if member is not None:
        return Membership(campaign, user, Role(member.role))
    if user.is_superuser:
        return Membership(campaign, user, Role.admin)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")


def require(m: Membership, role: Role) -> None:
    if m.role.rank < role.rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {role.value} role")
