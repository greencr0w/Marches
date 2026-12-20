"""An in-world calendar: custom months and weekdays, no leap years. Dates are stored as a day
number (0 = the 1st day of the 1st month of year 1), so any calendar change re-labels them."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.db import utcnow

PRESETS = {
    "earthlike": {
        "months": [{"name": n, "days": d} for n, d in [
            ("January", 31), ("February", 28), ("March", 31), ("April", 30), ("May", 31), ("June", 30),
            ("July", 31), ("August", 31), ("September", 30), ("October", 31), ("November", 30), ("December", 31)]],
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "era": "",
    },
    "thirty": {
        "months": [{"name": n, "days": d} for n, d in [
            ("Deepwinter", 30), ("Midwinter Festival", 1), ("Thaw", 30), ("Seedtime", 30), ("Greengrass", 1),
            ("Blossom", 30), ("Highsun", 30), ("Midsummer", 1), ("Harvest", 30), ("Reaping", 30),
            ("Highharvest", 1), ("Leaffall", 30), ("Rime", 30), ("Moonfeast", 1), ("Longnight", 30)]],
        "weekdays": ["First-day", "Second-day", "Third-day", "Fourth-day", "Fifth-day", "Sixth-day",
                     "Seventh-day", "Eighth-day", "Ninth-day", "Tenth-day"],
        "era": "",
    },
}


def configured(cal: dict | None) -> bool:
    return bool(cal and cal.get("months"))


def year_length(cal: dict) -> int:
    return sum(m["days"] for m in cal["months"])


def to_day(cal: dict, year: int, month: int, day: int) -> int:
    """month is 1-based."""
    months = cal["months"]
    if not 1 <= month <= len(months) or not 1 <= day <= months[month - 1]["days"]:
        raise ValueError("No such date in this calendar")
    return (year - 1) * year_length(cal) + sum(m["days"] for m in months[: month - 1]) + day - 1


def parts(cal: dict, n: int) -> dict:
    ylen = year_length(cal)
    year, rest = divmod(n, ylen)
    for i, m in enumerate(cal["months"]):
        if rest < m["days"]:
            break
        rest -= m["days"]
    wd = cal.get("weekdays") or []
    weekday = wd[(n + int(cal.get("first_weekday", 0))) % len(wd)] if wd else ""
    return {"year": year + 1, "month": i + 1, "month_name": cal["months"][i]["name"], "day": rest + 1,
            "weekday": weekday, "single_day_month": cal["months"][i]["days"] == 1}


def label(cal: dict | None, n: int | None) -> str | None:
    if n is None or not configured(cal):
        return None
    p = parts(cal, n)
    era = f" {cal['era']}" if cal.get("era") else ""
    when = p["month_name"] if p["single_day_month"] else f"{p['day']} {p['month_name']}"
    return f"{p['weekday'] + ', ' if p['weekday'] else ''}{when}, year {p['year']}{era}"


def _real_date(dt: datetime | None, tz: str) -> date:
    return (dt or utcnow()).astimezone(ZoneInfo(tz)).date()


def today(cal: dict | None, tz: str, at: datetime | None = None) -> int | None:
    """The world's date now (or at a real moment, for "real" pace: one world day per real day)."""
    if not configured(cal):
        return None
    if cal.get("pace") == "real" and cal.get("anchor_real"):
        delta = (_real_date(at, tz) - date.fromisoformat(cal["anchor_real"])).days
        return max(0, int(cal.get("current_day", 0)) + delta)
    return int(cal.get("current_day", 0))
