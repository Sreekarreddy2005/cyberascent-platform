"""Measurement baseline (Wave 1): read-only pulls from Search Console and GA4 into baseline_snapshots/metric_rows.

Runs as the `baseline.capture` job. The first successful snapshot per source is marked as the baseline; later
snapshots are compared against it and never replace it.
"""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.jobs.handlers import handler
from app.jobs.queue import PermanentError, RetryableError
from app.models import Job, MetricRow, Snapshot

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly",
          "https://www.googleapis.com/auth/analytics.readonly"]

# LLD supplement §6.2: the six website events the tracking plan defines.
TRACKING_PLAN = {
    "page_view": "Any page loads",
    "course_view": "A course page loads",
    "intent_click": "Enquire, book demo, brochure or WhatsApp clicked",
    "form_start": "An enquiry or demo form is opened",
    "form_submit": "A form is submitted successfully",
    "blog_read": "A blog post is read past a set depth",
}


def _credentials():
    from google.oauth2 import service_account
    path = get_settings().google_key_file
    try:
        return service_account.Credentials.from_service_account_file(path, scopes=SCOPES)
    except FileNotFoundError as e:
        raise PermanentError(f"Google key file not found at {path}") from e


def _service(name: str, version: str):
    from googleapiclient.discovery import build
    return build(name, version, credentials=_credentials(), cache_discovery=False)


def _http_errors(fn):
    from googleapiclient.errors import HttpError

    def wrap(*a, **kw):
        try:
            return fn(*a, **kw)
        except HttpError as e:
            status = getattr(e.resp, "status", 0)
            if status in (401, 403, 404):
                raise PermanentError(f"Google refused access ({status}): {e.reason}") from e
            raise RetryableError(f"Google API error {status}: {e.reason}") from e
    return wrap


def _snapshot(db: Session, source: str, start: date, end: date) -> Snapshot:
    first = db.scalar(select(Snapshot.id).where(Snapshot.source == source, Snapshot.is_baseline.is_(True)))
    snap = Snapshot(source=source, period_start=start, period_end=end, is_baseline=first is None, summary={})
    db.add(snap)
    db.flush()
    return snap


# --- Search Console -------------------------------------------------------------------------------------

def _gsc_site(svc) -> str:
    # Only the main website. Subdomain funnels (e.g. ai-ba.cyberascent.com) are separate properties and are
    # never used as the website baseline.
    sites = [s["siteUrl"] for s in svc.sites().list().execute().get("siteEntry", [])]
    for preferred in ("sc-domain:cyberascent.com", "https://www.cyberascent.com/", "http://www.cyberascent.com/"):
        if preferred in sites:
            return preferred
    raise PermanentError("The service account is not a user on the cyberascent.com Search Console property "
                         f"(it can see: {', '.join(sites) or 'nothing'})")


# A domain property (sc-domain:) also covers subdomains such as ai-ba.cyberascent.com, a separate funnel. The
# website baseline counts only pages on the www host.
WEBSITE_PAGES = {"dimension": "page", "operator": "includingRegex", "expression": r"^https://www\.cyberascent\.com/"}


def _gsc_query(svc, site, start, end, dims, limit=25000, filters=None):
    rows, offset = [], 0
    while True:
        body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": dims,
                "rowLimit": min(limit, 25000), "startRow": offset}
        flt = ([WEBSITE_PAGES] if site.startswith("sc-domain:") else []) + list(filters or [])
        if flt:
            body["dimensionFilterGroups"] = [{"filters": flt}]
        got = svc.searchanalytics().query(siteUrl=site, body=body).execute().get("rows", [])
        rows += got
        if len(got) < 25000 or len(rows) >= limit:
            return rows[:limit]
        offset += len(got)


@_http_errors
def capture_gsc(db: Session) -> dict:
    svc = _service("searchconsole", "v1")
    site = _gsc_site(svc)
    end = date.today() - timedelta(days=3)  # Search Console data settles after ~2–3 days
    start = end - timedelta(days=486)  # the 16 months Search Console keeps
    snap = _snapshot(db, "gsc", start, end)

    def add(grain, key, r, day=None, period=None):
        v = {"clicks": r["clicks"], "impressions": r["impressions"], "ctr": r["ctr"], "position": r["position"]}
        if period:
            v["period"] = period
        db.add(MetricRow(snapshot_id=snap.id, grain=grain, key=key, day=day, values=v))

    daily = _gsc_query(svc, site, start, end, ["date"])
    daily.sort(key=lambda r: r["keys"][0])
    for r in daily:
        add("day", "all", r, day=date.fromisoformat(r["keys"][0]))

    cur_start, prev_end = end - timedelta(days=89), end - timedelta(days=90)
    prev_start = prev_end - timedelta(days=89)
    for period, (a, b) in {"current": (cur_start, end), "previous": (prev_start, prev_end)}.items():
        for dim, limit in (("query", 1000), ("page", 1000), ("device", 10), ("country", 50)):
            for r in _gsc_query(svc, site, a, b, [dim], limit):
                add(dim, r["keys"][0], r, period=period)
        # The target market is the US only (client decision, 8 Dec 2026): keep US queries and pages separately.
        us = [{"dimension": "country", "operator": "equals", "expression": "usa"}]
        for dim in ("query", "page"):
            for r in _gsc_query(svc, site, a, b, [dim], 1000, filters=us):
                add(f"{dim}_us", r["keys"][0], r, period=period)

    clicks = sum(r["clicks"] for r in daily)
    impressions = sum(r["impressions"] for r in daily)
    snap.summary = {"site": site, "pages": "www.cyberascent.com only", "days": len(daily), "clicks": clicks,
                    "impressions": impressions,
                    "first_day": daily[0]["keys"][0] if daily else None,
                    "compare": {"current": [cur_start.isoformat(), end.isoformat()],
                                "previous": [prev_start.isoformat(), prev_end.isoformat()]}}
    return {"snapshot": snap.id, "site": site, "days": len(daily), "clicks": clicks, "impressions": impressions}


# --- GA4 ------------------------------------------------------------------------------------------------

def _ga_report(svc, prop, dims, metrics, start="400daysAgo", end="yesterday", limit=10000):
    body = {"dateRanges": [{"startDate": start, "endDate": end}],
            "dimensions": [{"name": d} for d in dims], "metrics": [{"name": m} for m in metrics],
            "limit": limit}
    res = svc.properties().runReport(property=f"properties/{prop}", body=body).execute()
    out = []
    for row in res.get("rows", []):
        keys = [d["value"] for d in row.get("dimensionValues", [])]
        vals = {m: float(v["value"]) for m, v in zip(metrics, row.get("metricValues", []))}
        out.append((keys, vals))
    return out


@_http_errors
def capture_ga4(db: Session) -> dict:
    prop = get_settings().ga4_property
    svc = _service("analyticsdata", "v1beta")
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=399)
    snap = _snapshot(db, "ga4", start, end)

    daily = _ga_report(svc, prop, ["date"], ["sessions", "totalUsers", "engagedSessions", "screenPageViews",
                                             "keyEvents"])
    daily.sort(key=lambda kv: kv[0][0])
    for keys, v in daily:
        d = keys[0]
        db.add(MetricRow(snapshot_id=snap.id, grain="day", key="all",
                         day=date(int(d[:4]), int(d[4:6]), int(d[6:])), values=v))
    def ymd(d):
        return date(int(d[:4]), int(d[4:6]), int(d[6:]))

    # Daily splits, so every dashboard filter can slice any range and compare it with the previous one.
    for keys, v in _ga_report(svc, prop, ["date", "sessionDefaultChannelGroup"], ["sessions", "totalUsers"],
                              limit=100000):
        db.add(MetricRow(snapshot_id=snap.id, grain="channel_day", key=keys[1], day=ymd(keys[0]), values=v))
    for keys, v in _ga_report(svc, prop, ["date", "eventName"], ["eventCount"], limit=100000):
        db.add(MetricRow(snapshot_id=snap.id, grain="event_day", key=keys[1], day=ymd(keys[0]), values=v))
    for grain, dim in (("channel", "sessionDefaultChannelGroup"), ("page", "pagePath"),
                       ("event", "eventName"), ("source", "sessionSourceMedium")):
        metric = ["eventCount"] if grain == "event" else ["sessions", "totalUsers", "keyEvents"]
        for keys, v in _ga_report(svc, prop, [dim], metric, start="90daysAgo", limit=500):
            db.add(MetricRow(snapshot_id=snap.id, grain=grain, key=keys[0], values=v))

    # Tracking gap: which of the six planned events does GA4 receive today, and which are key events?
    seen = {keys[0]: v["eventCount"] for keys, v in _ga_report(svc, prop, ["eventName"], ["eventCount"],
                                                                start="90daysAgo", limit=500)}
    try:
        admin = _service("analyticsadmin", "v1beta")
        key_events = [k["eventName"] for k in admin.properties().keyEvents()
                      .list(parent=f"properties/{prop}").execute().get("keyEvents", [])]
    except Exception as e:  # Viewer may not read admin settings everywhere; report, don't fail the baseline
        key_events = None
        audit.record(db, "baseline.key_events_unreadable", actor="system:baseline", detail={"error": str(e)[:300]})
    gap = [{"event": e, "meaning": m, "received_90d": int(seen.get(e, 0)),
            "status": "receiving" if seen.get(e) else "missing"} for e, m in TRACKING_PLAN.items()]
    days_with_data = sum(1 for _, v in daily if v.get("sessions"))
    snap.summary = {"property": prop, "days_with_data": days_with_data,
                    "first_day": daily[0][0][0] if daily else None,
                    "sessions": sum(v["sessions"] for _, v in daily),
                    "users_sum_daily": sum(v["totalUsers"] for _, v in daily),
                    "tracking_gap": gap, "key_events": key_events,
                    "other_events": sorted(k for k in seen if k not in TRACKING_PLAN)}
    return {"snapshot": snap.id, "property": prop, "days_with_data": days_with_data,
            "missing_events": [g["event"] for g in gap if g["status"] == "missing"]}


@handler("baseline.capture")
def baseline_capture(db: Session, job: Job) -> dict:
    source = job.payload.get("source")
    result = capture_gsc(db) if source == "gsc" else capture_ga4(db) if source == "ga4" else None
    if result is None:
        raise PermanentError(f"Unknown baseline source {source}")
    audit.record(db, "baseline.captured", actor="system:baseline", entity_type="snapshot",
                 entity_id=result["snapshot"], detail=result)
    return result
