"""Editorial calendar for the US market (proposal v2 §11).

* Slots are US Eastern wall-clock times (default Tue/Wed/Thu 09:00 ET), converted with zoneinfo, so a slot stays
  at 09:00 ET across daylight-saving changes; everything is stored and executed in UTC.
* At most `posts_per_week` posts per ISO week (ET), at least `blog_min_gap_hours` apart, none on US federal
  holidays. Time-sensitive posts may use any weekday morning.
* A slot already taken is refused and the next free slot is offered.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ContentItem, PlatformSetting
from app.security import utcnow

DAYS = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
CADENCE_KEY = "blog_cadence"


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().audience_timezone)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def us_federal_holidays(year: int) -> set[date]:
    """The 11 US federal holidays (5 U.S.C. 6103), with weekend observance."""
    fixed = [date(year, 1, 1), date(year, 6, 19), date(year, 7, 4), date(year, 11, 11), date(year, 12, 25)]
    return {_observed(d) for d in fixed} | {
        _nth_weekday(year, 1, 0, 3),   # Martin Luther King Jr. Day
        _nth_weekday(year, 2, 0, 3),   # Washington's Birthday
        _last_weekday(year, 5, 0),     # Memorial Day
        _nth_weekday(year, 9, 0, 1),   # Labor Day
        _nth_weekday(year, 10, 0, 2),  # Columbus Day
        _nth_weekday(year, 11, 3, 4),  # Thanksgiving Day
    } | ({date(year + 1, 1, 1) - timedelta(days=1)} if date(year + 1, 1, 1).weekday() == 5 else set())


def is_holiday(d: date) -> bool:
    return d in us_federal_holidays(d.year)


def posts_per_week(db: Session) -> int:
    row = db.get(PlatformSetting, CADENCE_KEY)
    return int(row.value.get("posts_per_week")) if row else get_settings().blog_posts_per_week


def slots() -> list[tuple[int, time]]:
    out = []
    for part in get_settings().blog_slots.split(","):
        day, hm = part.strip().split()
        h, m = hm.split(":")
        out.append((DAYS[day], time(int(h), int(m))))
    return sorted(out)


def taken(db: Session, exclude_item_id: int | None = None) -> list[datetime]:
    q = select(ContentItem.scheduled_for).where(
        ContentItem.channel == "blog", ContentItem.scheduled_for.is_not(None), ContentItem.is_sample.is_(False),
        ContentItem.status.in_(("pending", "approved", "published")))
    if exclude_item_id:
        q = q.where(ContentItem.id != exclude_item_id)
    return [t for t in db.scalars(q) if t is not None]


def problems(db: Session, when: datetime, *, exclude_item_id: int | None = None,
             booked: list[datetime] | None = None) -> list[str]:
    """Why a proposed publish time is not allowed (empty list: allowed)."""
    s = get_settings()
    out = []
    local = when.astimezone(tz())
    if when <= utcnow():
        out.append("in the past")
    if is_holiday(local.date()):
        out.append(f"{local:%-d %b} is a US federal holiday")
    others = (booked if booked is not None else taken(db, exclude_item_id))
    gap = timedelta(hours=s.blog_min_gap_hours)
    clash = [t for t in others if abs(t - when) < gap]
    if clash:
        out.append(f"less than {s.blog_min_gap_hours} hours from another post "
                   f"({clash[0].astimezone(tz()):%a %-d %b %H:%M} ET)")
    week = local.isocalendar()[:2]
    same_week = [t for t in others if t.astimezone(tz()).isocalendar()[:2] == week]
    if len(same_week) >= posts_per_week(db):
        out.append(f"the week already has {len(same_week)} post(s); the cadence is {posts_per_week(db)} a week")
    return out


def next_slot(db: Session, after: datetime | None = None, *, timing: str = "evergreen",
              exclude_item_id: int | None = None, booked: list[datetime] | None = None) -> datetime:
    """The first free slot after `after` (default: 24 hours from now, so there is time to review)."""
    after = after or (utcnow() + timedelta(hours=24))
    others = booked if booked is not None else taken(db, exclude_item_id)
    start = after.astimezone(tz()).date()
    morning = slots()[0][1]
    for offset in range(400):
        d = start + timedelta(days=offset)
        if timing == "timely":
            day_slots = [morning] if d.weekday() < 5 else []
        else:
            day_slots = [t for wd, t in slots() if wd == d.weekday()]
        for t in day_slots:
            when = datetime.combine(d, t, tz())
            if when <= after:
                continue
            if not problems(db, when, booked=others):
                return when.astimezone(ZoneInfo("UTC"))
    raise RuntimeError("No free slot in the next 400 days")


def fmt_et_pt(when: datetime | None) -> str:
    if when is None:
        return "not scheduled"
    et = when.astimezone(tz())
    pt = when.astimezone(ZoneInfo("America/Los_Angeles"))
    return f"{et:%a %-d %b %Y, %-I:%M %p} ET ({pt:%-I:%M %p} PT)"
