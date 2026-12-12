"""Weekly editorial planning and the editorial calendar (review of 9 Dec).

One rolling weekly run: research collectors → scored topics for next week's slots (the cadence decides how many;
a 7-day calendar is not 7 posts) → each topic with its template, headline, audience, keyword, tags, course and
planned slot → Gate 1 as one weekly batch → drafts for the planned slots → Gate 2 → scheduled publishing.

There is no separate calendar store: the calendar is a view over topics (planned slot) and content items
(scheduled_for), so the scheduler, the approvals and the calendar cannot disagree.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.blog import schedule
from app.models import ContentItem, Job, Topic, User
from app.security import utcnow

# Preferred US Eastern publishing days by posts per week (spread through the week, 48 h apart).
SPREAD = {1: [1], 2: [1, 3], 3: [0, 2, 4]}  # Mon=0: 1 → Tue; 2 → Tue, Thu; 3 → Mon, Wed, Fri
STATUS_ORDER = ["Planned", "Drafting", "Ready for review", "Changes requested", "Approved", "Scheduled",
                "Published", "Failed", "Unpublished"]


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def next_week_start(now: datetime | None = None) -> date:
    today = (now or utcnow()).astimezone(schedule.tz()).date()
    return week_start(today) + timedelta(days=7)


def week_slots(db: Session, start: date, n: int, booked: list[datetime] | None = None) -> list[datetime]:
    """Up to `n` publishing times in the week starting `start` (ET), on the preferred days, moved to the next
    allowed day when a holiday, the 48-hour gap or the cadence rules one out. Existing posts count."""
    booked = list(booked if booked is not None else schedule.taken(db))
    at = schedule.slots()[0][1] if schedule.slots() else time(9, 0)
    out: list[datetime] = []
    for wd in SPREAD.get(n, SPREAD[3])[:n]:
        for extra in range(7 - wd):
            when = datetime.combine(start + timedelta(days=wd + extra), at, schedule.tz())
            if when.weekday() >= 5:
                continue
            if not schedule.problems(db, when, booked=booked):
                out.append(when.astimezone(schedule.ZoneInfo("UTC")))
                booked.append(out[-1])
                break
    return out


def plan_week(db: Session, *, start: date | None = None, user: User | None = None, use_model: bool = True) -> dict:
    """Propose next week's topics for its free slots (Gate 1 batch). Idempotent per week: topics already planned
    for the week fill their slots first, so a re-run only tops up."""
    from app.research.topics import propose_batch
    start = start or next_week_start()
    end = start + timedelta(days=7)
    n = schedule.posts_per_week(db)
    planned = [t for t in db.scalars(select(Topic).where(Topic.status.in_(("proposed", "approved", "drafting"))))
               if _in_week((t.evidence or {}).get("proposed_slot"), start, end)]
    slots = week_slots(db, start, n, booked=schedule.taken(db) + [
        datetime.fromisoformat(t.evidence["proposed_slot"]) for t in planned])
    batch = f"{start:%G-W%V}"
    topics = propose_batch(db, limit=len(slots), batch=batch, use_model=use_model, user=user, slots=slots) \
        if slots else []
    audit.record(db, "blog.week_planned", user=user, actor=None if user else "agent:blog",
                 detail={"week": batch, "posts_per_week": n, "already_planned": [t.id for t in planned],
                         "proposed": [t.id for t in topics]})
    return {"week": batch, "slots": [s.isoformat() for s in slots], "topics": [t.id for t in topics],
            "already_planned": [t.id for t in planned]}


def trend_check(db: Session, *, user: User | None = None, min_score: float = 55.0) -> dict:
    """Mid-week: if a strong time-sensitive topic appeared, recommend one extra article (Gate 1) at the next
    allowed slot, without rebuilding the week."""
    from app.research.topics import propose_batch
    today = utcnow().astimezone(schedule.tz()).date()
    topics = propose_batch(db, limit=1, batch=f"{today:%G-W%V}-trend", user=user, timely_only=True,
                           min_score=min_score)
    return {"topics": [t.id for t in topics]}


def _in_week(iso: str | None, start: date, end: date) -> bool:
    if not iso:
        return False
    d = datetime.fromisoformat(iso).astimezone(schedule.tz()).date()
    return start <= d < end


def status_of(item: ContentItem | None, topic: Topic | None, dead_publish: set[int]) -> str:
    """One of STATUS_ORDER, from the records that already exist (single source of truth)."""
    if topic is not None and topic.status in ("approved", "drafting"):
        return "Drafting"  # first draft or a requested regeneration
    if item is None:
        return {"proposed": "Planned", "failed": "Failed"}.get(topic.status if topic else "", "Planned")
    if item.status == "published":
        return "Published"
    if item.status == "withdrawn":
        return "Unpublished"
    if item.id in dead_publish:
        return "Failed"
    if item.status == "approved":
        return "Scheduled" if item.scheduled_for and item.scheduled_for > utcnow() else "Approved"
    if item.status == "rejected":
        return "Changes requested"
    v = item.current_version
    return "Ready for review" if v is not None and v.checks_passed else "Changes requested"


def entries(db: Session, start: date, days: int = 7) -> list[dict]:
    """Every planned or scheduled blog article whose slot falls in [start, start + days) (ET)."""
    end = start + timedelta(days=days)
    lo = datetime.combine(start, time(0), schedule.tz())
    hi = datetime.combine(end, time(0), schedule.tz())
    items = db.scalars(select(ContentItem).where(ContentItem.channel == "blog", ContentItem.is_sample.is_(False),
                                                 ContentItem.scheduled_for >= lo, ContentItem.scheduled_for < hi)).all()
    by_item = {t.item_id: t for t in db.scalars(select(Topic).where(Topic.item_id.in_([i.id for i in items])))}
    # Failed only if the item's latest publish attempt is dead: a later successful publish or an unpublish wins
    # (9 Dec audit: a withdrawn post showed "Failed" because of an earlier dead attempt).
    latest: dict[int, str] = {}
    for j in db.scalars(select(Job).where(Job.kind == "content.publish").order_by(Job.id)):
        latest[int(j.payload.get("item_id", 0))] = j.status
    dead = {i for i, st in latest.items() if st == "dead"}
    out = []
    for it in items:
        if it.status == "rejected" and by_item.get(it.id) is None:
            continue
        out.append(_entry(it, by_item.get(it.id), dead))
    for t in db.scalars(select(Topic).where(Topic.item_id.is_(None),
                                            Topic.status.in_(("proposed", "approved", "drafting", "failed")))):
        if _in_week((t.evidence or {}).get("proposed_slot"), start, end):
            out.append(_entry(None, t, dead))
    return sorted(out, key=lambda e: e["when"])


def _entry(item: ContentItem | None, topic: Topic | None, dead: set[int]) -> dict:
    v = item.current_version if item is not None else None
    meta = (v.meta if v is not None else {}) or {}
    ev = (topic.evidence if topic is not None else {}) or {}
    from app.blog import templates as T
    tpl = T.by_id(ev.get("template")) or ({"id": meta["template"]["id"], "name": meta["template"]["name"]}
                                          if meta.get("template") else None)
    when = item.scheduled_for if item is not None and item.scheduled_for else \
        datetime.fromisoformat(ev["proposed_slot"]) if ev.get("proposed_slot") else utcnow()
    return {
        "status": status_of(item, topic, dead), "when": when,
        "title": v.title if v is not None else topic.title if topic is not None else "",
        "item": item, "version": v, "topic": topic, "template": tpl,
        "keyword": meta.get("keyword") or (topic.keyword if topic else ""),
        "tags": meta.get("tags") or [], "audience": meta.get("audience") or ev.get("audience"),
        "rationale": topic.rationale if topic is not None else None,
        "signals": ev.get("signals") or [], "score": float(topic.score) if topic is not None else None,
        "confidence": topic.confidence if topic is not None else None,
        "courses": meta.get("courses") or ([ev["course"]] if ev.get("course") else []),
        "meta_title": meta.get("meta_title"), "meta_description": meta.get("meta_description"),
        "image": next((i for i in meta.get("images", []) if i["name"] == "featured"), None),
        "checks": (sum(1 for c in meta.get("validation", []) if not c["ok"] and c["severity"] == "block"),
                   sum(1 for c in meta.get("validation", []) if not c["ok"] and c["severity"] == "warn")),
        "checks_passed": v.checks_passed if v is not None else None,
        "question": meta.get("question"), "words": meta.get("word_count"),
        "run": meta.get("run") or {},
    }
