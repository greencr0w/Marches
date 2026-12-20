"""Calendar feeds (iCal), repeating adventures and time polls."""

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.modules.adventures.models import Adventure, AdventureStatus
from app.modules.campaigns.models import Campaign
from app.modules.scheduling.models import AdventureSeries

# ---- iCal ---------------------------------------------------------------------------------------


def _esc(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line: str) -> str:
    """RFC 5545 lines are at most 75 octets; longer ones continue on lines starting with a space."""
    raw = line.encode()
    if len(raw) <= 75:
        return line
    parts, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur.decode())
            cur = b""
        cur += b
    parts.append(cur.decode())
    return "\r\n ".join(parts)


def _stamp(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def ics(name: str, events: list[dict]) -> str:
    """events: uid, start, end, summary, description, url, cancelled, updated."""
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Marches//Adventures//EN", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(name)}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
        "X-PUBLISHED-TTL:PT1H",
    ]
    now = _stamp(utcnow())
    for e in events:
        lines += [
            "BEGIN:VEVENT", f"UID:{e['uid']}", f"DTSTAMP:{now}", f"DTSTART:{_stamp(e['start'])}",
            f"DTEND:{_stamp(e['end'])}", f"SUMMARY:{_esc(e['summary'])}",
            f"DESCRIPTION:{_esc(e['description'])}", f"URL:{e['url']}",
            f"LAST-MODIFIED:{_stamp(e['updated'])}",
            f"SEQUENCE:{int(e['updated'].timestamp()) // 60 % 2_000_000_000}",
            "STATUS:CANCELLED" if e["cancelled"] else "STATUS:CONFIRMED",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def adventure_event(adv: Adventure, campaign: Campaign, dm_name: str | None, note: str = "") -> dict:
    url = get_settings().public_url.rstrip("/") + f"/c/{adv.campaign_id}/adventures/{adv.id}"
    desc = [f"{campaign.name}", f"DM: {dm_name or 'not set'}", f"Levels {adv.level_min}-{adv.level_max}"]
    if note:
        desc.append(note)
    if adv.summary:
        desc += ["", adv.summary[:1500]]
    desc += ["", url]
    return {
        "uid": f"{adv.id}@marches", "start": adv.starts_at,
        "end": adv.starts_at + timedelta(minutes=adv.duration_minutes),
        "summary": adv.title + (" (cancelled)" if adv.status == AdventureStatus.cancelled.value else ""),
        "description": "\n".join(desc), "url": url,
        "cancelled": adv.status == AdventureStatus.cancelled.value, "updated": adv.updated_at or utcnow(),
    }


# ---- repeating adventures ------------------------------------------------------------------------

MAX_PER_RUN = 10


def occurrence_local(series: AdventureSeries, index: int) -> datetime:
    """The naive local start of occurrence `index`; the wall-clock time stays put across DST changes."""
    anchor = datetime.fromisoformat(series.anchor_local)
    return anchor + timedelta(weeks=series.every_weeks * index)


def to_utc(local: datetime, tz: str) -> datetime:
    return local.replace(tzinfo=ZoneInfo(tz)).astimezone(UTC)


def upcoming(series: AdventureSeries, n: int = 4) -> list[datetime]:
    """The next n local start times the series will create (skips and the end date applied)."""
    out: list[datetime] = []
    idx, made = series.next_index, series.created_count
    while len(out) < n and idx < series.next_index + 200:
        local = occurrence_local(series, idx)
        if series.until and local.date() > series.until:
            break
        if series.max_occurrences and made >= series.max_occurrences:
            break
        if local.date().isoformat() not in (series.skip_dates or []):
            out.append(local)
            made += 1
        idx += 1
    return out


def latest_in(db: Session, series: AdventureSeries) -> Adventure | None:
    return db.scalar(select(Adventure).where(Adventure.series_id == series.id)
                     .order_by(Adventure.starts_at.desc().nulls_last()).limit(1))


def run_series(db: Session, campaign_id: uuid.UUID | None = None, now: datetime | None = None) -> list[Adventure]:
    """Create (and open) the next adventure of each series once its posting time arrives.
    Run by Celery beat and lazily when adventures are read."""
    from app.modules.adventures.service import announce_open, copy_of

    now = now or utcnow()
    stmt = select(AdventureSeries).where(AdventureSeries.ended_at.is_(None), AdventureSeries.paused.is_(False))
    if campaign_id:
        stmt = stmt.where(AdventureSeries.campaign_id == campaign_id)
    made: list[Adventure] = []
    for series in db.scalars(stmt.with_for_update(skip_locked=True)):
        campaign = db.get(Campaign, series.campaign_id)
        for _ in range(MAX_PER_RUN):
            local = occurrence_local(series, series.next_index)
            if (series.until and local.date() > series.until) or (
                series.max_occurrences and series.created_count >= series.max_occurrences
            ):
                series.ended_at = now
                break
            start = to_utc(local, campaign.timezone)
            if start - timedelta(days=series.post_days_before) > now:
                break
            series.next_index += 1
            if local.date().isoformat() in (series.skip_dates or []) or start <= now:
                continue  # skipped by the DM, or missed while the scheduler was down
            template = latest_in(db, series)
            if template is None:
                series.ended_at = now
                break
            adv = copy_of(template, dm_id=series.dm_id or template.dm_id, starts_at=start, series_id=series.id,
                          status=AdventureStatus.open.value, published_at=now)
            db.add(adv)
            db.flush()
            announce_open(db, adv)
            audit(db, "adventure.series_create", actor_id=None, campaign_id=series.campaign_id,
                  target_type="adventure", target_id=adv.id, series=series.id)
            series.created_count += 1
            made.append(adv)
    return made


def skip_ok(value: str) -> str:
    return date.fromisoformat(value).isoformat()
