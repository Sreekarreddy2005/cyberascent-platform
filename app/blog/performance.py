"""Per-URL performance of published blog posts, index checks, and decay-driven refresh tickets (proposal v2 §18).

Read-only. Search Console (US only: country = usa) gives daily clicks and impressions per post URL; GA4 gives
engaged sessions per page path; URL Inspection is run once on day 3 and once on day 10 after publishing.
Everything lands in a `blog_perf` snapshot (metric_rows), so history accumulates week by week. Since 12 Dec it
also keeps each post's top US search queries (`blog_url_query`, what people searched when they saw it) and the
visits it sent to course pages (`blog_url_course`, GA4 page referrer), which the weekly review (learning.py) reads.

Decay rule (deliberately simple, revisited at the monthly calibration): a post at least 8 weeks old whose US clicks
over the last 28 days fell 30% or more against the 28 days before, with at least 100 US impressions in that earlier
window, raises one refresh ticket per post per month (an alert in the portal; the refresh itself goes through
Gate 1 and Gate 2 like any article). Small numbers never raise tickets: noise is not decay.
"""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.models import Alert, ContentItem, MetricRow, Snapshot
from app.security import utcnow

US = [{"dimension": "country", "operator": "equals", "expression": "usa"}]
DECAY_MIN_AGE_DAYS = 56
DECAY_MIN_IMPRESSIONS = 100
DECAY_DROP = 0.30
INSPECT_ON_DAYS = (3, 10)


def published_posts(db: Session) -> list[tuple[ContentItem, str]]:
    # Revisions (kind blog_revision) are applied to the original post: counting them too would double its numbers.
    items = db.scalars(select(ContentItem).where(ContentItem.channel == "blog", ContentItem.status == "published",
                                                 ContentItem.kind == "blog_post",
                                                 ContentItem.is_sample.is_(False))).all()
    return [(i, i.current_version.meta.get("canonical_url")) for i in items
            if i.current_version and i.current_version.meta.get("canonical_url")]


def _published_on(item: ContentItem) -> date:
    return (item.scheduled_for or item.updated_at).date()


def collect(db: Session, *, gsc=None, ga4=None, today: date | None = None) -> dict:
    """Pull the last 56 days per published URL. `gsc`/`ga4` are API clients (injected in tests)."""
    from app.baseline import capture
    today = today or utcnow().date()
    posts = published_posts(db)
    end = today - timedelta(days=3)  # Search Console settles after 2-3 days
    start = end - timedelta(days=DECAY_MIN_AGE_DAYS - 1)
    snap = Snapshot(source="blog_perf", period_start=start, period_end=end, is_baseline=False,
                    summary={"posts": len(posts)})
    db.add(snap)
    db.flush()
    if not posts:
        return {"snapshot": snap.id, "posts": 0}
    gsc = gsc or capture._service("searchconsole", "v1")
    site = capture._gsc_site(gsc)
    rows = 0
    for item, url in posts:
        flt = US + [{"dimension": "page", "operator": "equals", "expression": url}]
        for r in capture._gsc_query(gsc, site, start, end, ["date"], 1000, filters=flt):
            db.add(MetricRow(snapshot_id=snap.id, grain="blog_url_us", key=url, day=date.fromisoformat(r["keys"][0]),
                             values={"clicks": r["clicks"], "impressions": r["impressions"],
                                     "position": r["position"], "item_id": item.id}))
            rows += 1
        for r in capture._gsc_query(gsc, site, end - timedelta(days=27), end, ["query"], 50, filters=flt):
            db.add(MetricRow(snapshot_id=snap.id, grain="blog_url_query", key=url, day=end,
                             values={"query": r["keys"][0], "clicks": r["clicks"], "impressions": r["impressions"],
                                     "position": r["position"], "item_id": item.id}))
        age = (today - _published_on(item)).days
        if age in INSPECT_ON_DAYS or (age > max(INSPECT_ON_DAYS) and not _inspected(db, url)):
            res = gsc.urlInspection().index().inspect(body={"inspectionUrl": url, "siteUrl": site}).execute()
            idx = res.get("inspectionResult", {}).get("indexStatusResult", {})
            db.add(MetricRow(snapshot_id=snap.id, grain="blog_index", key=url, day=today,
                             values={"verdict": idx.get("verdict"), "coverage": idx.get("coverageState"),
                                     "age_days": age, "item_id": item.id}))
    paths = {url.split("cyberascent.com", 1)[-1]: url for _, url in posts}
    try:
        ga4 = ga4 or capture._service("analyticsdata", "v1beta")
        for keys, v in capture._ga_report(ga4, get_settings().ga4_property, ["date", "pagePath"],
                                          ["engagedSessions", "screenPageViews", "userEngagementDuration"],
                                          start=start.isoformat(), end=end.isoformat(), limit=100000):
            if keys[1] in paths:
                d = keys[0]
                db.add(MetricRow(snapshot_id=snap.id, grain="blog_url_ga4", key=paths[keys[1]],
                                 day=date(int(d[:4]), int(d[4:6]), int(d[6:])), values=v))
        # Blog → course: course-page views whose referrer is one of our posts (the conversion step we can see now).
        for keys, v in capture._ga_report(ga4, get_settings().ga4_property, ["date", "pageReferrer", "pagePath"],
                                          ["screenPageViews"], start=start.isoformat(), end=end.isoformat(),
                                          limit=100000):
            ref = keys[1].split("?", 1)[0].rstrip("/")
            url = next((u for u in paths.values() if u.rstrip("/") == ref), None)
            if url and keys[2].startswith("/course/"):
                d = keys[0]
                db.add(MetricRow(snapshot_id=snap.id, grain="blog_url_course", key=url,
                                 day=date(int(d[:4]), int(d[4:6]), int(d[6:])),
                                 values={"views": v.get("screenPageViews", 0), "course_path": keys[2]}))
    except Exception as e:  # noqa: BLE001 — GA4 is a second source; Search Console data is still kept
        snap.summary = {**snap.summary, "ga4_error": f"{type(e).__name__}: {str(e)[:200]}"}
    snap.summary = {**snap.summary, "gsc_rows": rows, "site": site}
    db.flush()
    return {"snapshot": snap.id, "posts": len(posts), "gsc_rows": rows}


def _inspected(db: Session, url: str) -> bool:
    return db.scalar(select(MetricRow.id).where(MetricRow.grain == "blog_index", MetricRow.key == url)
                     .limit(1)) is not None


def _latest_daily(db: Session, url: str) -> dict[date, float]:
    """Clicks per day for a URL, the newest snapshot winning for each day."""
    out: dict[date, float] = {}
    for r in db.scalars(select(MetricRow).where(MetricRow.grain == "blog_url_us", MetricRow.key == url)
                        .order_by(MetricRow.snapshot_id)):
        out[r.day] = (float(r.values.get("clicks", 0)), float(r.values.get("impressions", 0)))
    return out


def decay(db: Session, today: date | None = None) -> list[dict]:
    """Refresh tickets for posts whose US clicks decayed (rule in the module docstring)."""
    today = today or utcnow().date()
    end = today - timedelta(days=3)
    tickets = []
    for item, url in published_posts(db):
        if (today - _published_on(item)).days < DECAY_MIN_AGE_DAYS:
            continue
        days = _latest_daily(db, url)
        recent = [v for d, v in days.items() if end - timedelta(days=27) <= d <= end]
        prior = [v for d, v in days.items() if end - timedelta(days=55) <= d < end - timedelta(days=27)]
        c_now, c_before = sum(v[0] for v in recent), sum(v[0] for v in prior)
        i_before = sum(v[1] for v in prior)
        if i_before < DECAY_MIN_IMPRESSIONS or c_before == 0:
            continue
        drop = 1 - c_now / c_before
        if drop >= DECAY_DROP:
            t = {"item_id": item.id, "url": url, "clicks_recent": c_now, "clicks_prior": c_before,
                 "drop": round(drop, 3), "impressions_prior": i_before}
            res = db.execute(insert(Alert).values(
                kind="blog_refresh", dedupe_key=f"blog_refresh:{item.id}:{today:%Y-%m}",
                message=f"Refresh suggested: “{item.current_version.title[:80]}” lost {drop:.0%} of its US clicks "
                        f"(28 days: {c_now:.0f}, previous 28 days: {c_before:.0f}).")
                .on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(Alert.id)).scalar()
            if res is not None:  # a new ticket this month (rowcount is not reliable for ON CONFLICT here)
                audit.record(db, "blog.refresh_ticket", actor="agent:blog", entity_type="content",
                             entity_id=item.id, detail=t)
                tickets.append(t)
    return tickets
