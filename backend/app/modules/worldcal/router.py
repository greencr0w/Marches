"""The world's calendar and today's in-world date."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.worldcal import calendar as wc

router = APIRouter(tags=["world calendar"])


class Month(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    days: int = Field(ge=1, le=400)


class DateIn(BaseModel):
    year: int = Field(ge=1, le=100_000)
    month: int = Field(ge=1)
    day: int = Field(ge=1)


class CalendarIn(BaseModel):
    months: list[Month] = Field(min_length=1, max_length=40)
    weekdays: list[str] = Field(default_factory=list, max_length=20)
    era: str = Field("", max_length=20)  # "DR", "AC"...
    first_weekday: int = Field(0, ge=0, le=19)  # weekday of the very first day
    # real: one world day passes per real day; manual: DMs move the date on (e.g. after a session).
    pace: Literal["real", "manual"] = "manual"
    today: DateIn

    @field_validator("weekdays")
    @classmethod
    def _wd(cls, v: list[str]) -> list[str]:
        return [" ".join(x.split())[:30] for x in v if x.strip()]


class AdvanceIn(BaseModel):
    days: int | None = Field(None, ge=-3650, le=3650)
    to: DateIn | None = None


class CalendarOut(BaseModel):
    configured: bool
    months: list[Month] = []
    weekdays: list[str] = []
    era: str = ""
    first_weekday: int = 0
    pace: str = "manual"
    today_day: int | None = None
    today: dict | None = None  # year, month, month_name, day, weekday
    today_label: str | None = None
    presets: dict = {}
    can_edit: bool = False
    can_advance: bool = False


def _out(c, m) -> CalendarOut:
    cal = c.world_calendar or {}
    n = wc.today(cal, c.timezone)
    base = {"presets": wc.PRESETS, "can_edit": m.is_admin, "can_advance": m.is_dm}
    if not wc.configured(cal):
        return CalendarOut(configured=False, **base)
    return CalendarOut(configured=True, months=cal["months"], weekdays=cal.get("weekdays", []), era=cal.get("era", ""),
                       first_weekday=cal.get("first_weekday", 0), pace=cal.get("pace", "manual"), today_day=n,
                       today=wc.parts(cal, n), today_label=wc.label(cal, n), **base)


@router.get("/campaigns/{campaign_id}/world-calendar", response_model=CalendarOut)
def get_calendar(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> CalendarOut:
    m = get_membership(db, campaign_id, user)
    return _out(m.campaign, m)


def _set_today(c, cal: dict, n: int) -> None:
    from app.modules.worldcal.calendar import _real_date

    cal["current_day"] = max(0, n)
    cal["anchor_real"] = _real_date(None, c.timezone).isoformat()


@router.put("/campaigns/{campaign_id}/world-calendar", response_model=CalendarOut)
def put_calendar(campaign_id: uuid.UUID, body: CalendarIn, user: CurrentUser, db: DB) -> CalendarOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    cal = body.model_dump(exclude={"today"})
    try:
        n = wc.to_day(cal, body.today.year, body.today.month, body.today.day)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    _set_today(m.campaign, cal, n)
    m.campaign.world_calendar = cal
    audit(db, "campaign.world_calendar", actor_id=user.id, campaign_id=campaign_id, today=n)
    db.commit()
    publish(campaign_id, "campaign.updated")
    return _out(m.campaign, m)


@router.post("/campaigns/{campaign_id}/world-calendar/advance", response_model=CalendarOut)
def advance(campaign_id: uuid.UUID, body: AdvanceIn, user: CurrentUser, db: DB) -> CalendarOut:
    """DMs move the world's date on by some days, or set it."""
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    cal = dict(m.campaign.world_calendar or {})
    if not wc.configured(cal):
        raise HTTPException(409, "Set up the world calendar first")
    now = wc.today(cal, m.campaign.timezone)
    if body.to is not None:
        try:
            n = wc.to_day(cal, body.to.year, body.to.month, body.to.day)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    elif body.days is not None:
        n = now + body.days
    else:
        raise HTTPException(422, "Say how many days, or which date")
    _set_today(m.campaign, cal, n)
    m.campaign.world_calendar = cal
    audit(db, "campaign.world_date", actor_id=user.id, campaign_id=campaign_id, was=now, now=n)
    db.commit()
    publish(campaign_id, "campaign.updated")
    return _out(m.campaign, m)


def advance_after_session(campaign, days: int) -> None:
    cal = dict(campaign.world_calendar or {})
    if wc.configured(cal) and days:
        _set_today(campaign, cal, wc.today(cal, campaign.timezone) + days)
        campaign.world_calendar = cal
