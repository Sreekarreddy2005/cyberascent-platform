"""Search intelligence (Wave 3 measurement layer): read-only pulls from Search Console and GA4 into an `seo`
snapshot, and the analysis the growth agent and the portal read from it.

US only for search demand (client decision, 8 Dec 2026). All countries are kept beside it so the dashboard can
show the mix honestly. Nothing here estimates search volume: impressions are our own impressions, labelled so.
"""
import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.baseline.capture import TRACKING_PLAN
from app.config import get_settings
from app.models import MetricRow, Snapshot
from app.security import utcnow
from app.seo.families import branded, family_of

US = [{"dimension": "country", "operator": "equals", "expression": "usa"}]
AI_SOURCES = re.compile(r"chatgpt|openai|perplexity|claude\.ai|anthropic|gemini\.google|bard|copilot|"
                        r"you\.com|phind|meta\.ai|deepseek|grok|mistral", re.IGNORECASE)
# Indicative organic click-through by position (public industry studies; used only to rank, never reported as a
# forecast). Positions beyond 20 are treated as no clicks.
CTR_CURVE = {1: .28, 2: .15, 3: .10, 4: .07, 5: .05, 6: .04, 7: .03, 8: .025, 9: .02, 10: .02}


def expected_ctr(position: float) -> float:
    p = max(1, round(position or 99))
    return CTR_CURVE.get(p, .01 if p <= 20 else 0.0)


def _path(url: str) -> str:
    return re.sub(r"^https?://[^/]+", "", url or "") or "/"


# --- collection -------------------------------------------------------------------------------------------

def collect(db: Session, *, gsc=None, ga4=None, admin=None, today: date | None = None) -> dict:
    """One `seo` snapshot: US query×page, US pages and queries (current and previous 90 days), all-country pages
    and countries, GA4 landing pages by channel, events by page, sources (AI referrals), key events.
    Clients are injected in tests."""
    from app.baseline import capture
    today = today or utcnow().date()
    end = today - timedelta(days=3)
    cur = (end - timedelta(days=89), end)
    prev = (cur[0] - timedelta(days=90), cur[0] - timedelta(days=1))
    snap = Snapshot(source="seo", period_start=prev[0], period_end=end, is_baseline=False, summary={})
    db.add(snap)
    db.flush()

    def add(grain, key, values, day=None):
        db.add(MetricRow(snapshot_id=snap.id, grain=grain, key=key[:2000], day=day, values=values))

    def gv(r, period=None):
        v = {"clicks": r["clicks"], "impressions": r["impressions"], "ctr": r["ctr"], "position": r["position"]}
        if period:
            v["period"] = period
        return v

    gsc = gsc or capture._service("searchconsole", "v1")
    site = capture._gsc_site(gsc)
    n = defaultdict(int)
    for period, (a, b) in {"current": cur, "previous": prev}.items():
        for r in capture._gsc_query(gsc, site, a, b, ["query", "page"], 5000, filters=US):
            add("qp_us", r["keys"][0] + "\t" + r["keys"][1], gv(r, period))
            n["qp_us"] += 1
        for r in capture._gsc_query(gsc, site, a, b, ["page"], 2000, filters=US):
            add("page_us", r["keys"][0], gv(r, period))
        for r in capture._gsc_query(gsc, site, a, b, ["query"], 2000, filters=US):
            add("query_us", r["keys"][0], gv(r, period))
    for r in capture._gsc_query(gsc, site, cur[0], cur[1], ["page"], 2000):
        add("page_all", r["keys"][0], gv(r))
    for r in capture._gsc_query(gsc, site, cur[0], cur[1], ["country"], 60):
        add("country", r["keys"][0], gv(r))
    for r in capture._gsc_query(gsc, site, end - timedelta(days=179), end, ["date"], 400, filters=US):
        add("day_us", "all", gv(r), day=date.fromisoformat(r["keys"][0]))

    summary = {"site": site, "current": [cur[0].isoformat(), cur[1].isoformat()],
               "previous": [prev[0].isoformat(), prev[1].isoformat()], "qp_us_rows": n["qp_us"]}
    prop = get_settings().ga4_property
    try:
        ga4 = ga4 or capture._service("analyticsdata", "v1beta")
        start = cur[0].isoformat()
        stop = (today - timedelta(days=1)).isoformat()
        for keys, v in capture._ga_report(ga4, prop, ["landingPage", "sessionDefaultChannelGroup"],
                                          ["sessions", "engagedSessions", "keyEvents"], start=start, end=stop):
            add("ga_landing", keys[0] + "\t" + keys[1], v)
        for keys, v in capture._ga_report(ga4, prop, ["pagePath", "eventName"], ["eventCount"], start=start,
                                          end=stop, limit=50000):
            if keys[1] in TRACKING_PLAN:
                add("ga_page_event", keys[1] + "\t" + keys[0], v)
        for keys, v in capture._ga_report(ga4, prop, ["sessionSource", "sessionMedium"],
                                          ["sessions", "engagedSessions", "keyEvents"], start=start, end=stop,
                                          limit=2000):
            add("ga_source", keys[0] + " / " + keys[1], {**v, "ai": bool(AI_SOURCES.search(keys[0]))})
        for keys, v in capture._ga_report(ga4, prop, ["date", "sessionSource"], ["sessions", "engagedSessions"],
                                          start=start, end=stop, limit=50000):
            if AI_SOURCES.search(keys[1]):
                d = keys[0]
                add("ga_ai_day", keys[1], v, day=date(int(d[:4]), int(d[4:6]), int(d[6:])))
        for keys, v in capture._ga_report(ga4, prop, ["country"], ["sessions", "engagedSessions"], start=start,
                                          end=stop, limit=100):
            add("ga_country", keys[0], v)
        for keys, v in capture._ga_report(ga4, prop, ["sessionDefaultChannelGroup"],
                                          ["sessions", "engagedSessions", "keyEvents"], start=start, end=stop,
                                          limit=50):
            add("ga_channel", keys[0], v)
        summary["ga4_window"] = [start, stop]
    except Exception as e:  # noqa: BLE001 — GA4 is a second source; the search data is still kept
        summary["ga4_error"] = f"{type(e).__name__}: {str(e)[:200]}"
    try:
        admin = admin or capture._service("analyticsadmin", "v1beta")
        summary["key_events"] = [k["eventName"] for k in admin.properties().keyEvents()
                                 .list(parent=f"properties/{prop}").execute().get("keyEvents", [])]
    except Exception as e:  # noqa: BLE001 — Viewer may not read admin settings
        summary["key_events"] = None
        summary["key_events_error"] = str(e)[:200]
    snap.summary = summary
    db.flush()
    audit.record(db, "seo.collected", actor="agent:seo", entity_type="snapshot", entity_id=snap.id,
                 detail={k: v for k, v in summary.items() if k != "key_events"})
    return {"snapshot": snap.id, **{k: summary[k] for k in ("site", "qp_us_rows")}}


# --- read model -------------------------------------------------------------------------------------------

def latest(db: Session) -> Snapshot | None:
    return db.scalar(select(Snapshot).where(Snapshot.source == "seo").order_by(Snapshot.captured_at.desc(),
                                                                              Snapshot.id.desc()).limit(1))


def rows(db: Session, snap: Snapshot, grain: str, period: str | None = None) -> list[MetricRow]:
    out = db.scalars(select(MetricRow).where(MetricRow.snapshot_id == snap.id, MetricRow.grain == grain)).all()
    return [r for r in out if period is None or r.values.get("period") == period]


def _bucket(position: float) -> str:
    return "1–3" if position <= 3 else "4–10" if position <= 10 else "11–20" if position <= 20 else \
        "21–50" if position <= 50 else "50+"


def us_summary(db: Session, snap: Snapshot | None = None) -> dict:
    snap = snap or latest(db)
    if snap is None:
        return {"state": "empty"}
    out = {"state": "live", "captured_at": snap.captured_at.isoformat(), "window": snap.summary.get("current"),
           "prev_window": snap.summary.get("previous")}
    for period in ("current", "previous"):
        qs = rows(db, snap, "query_us", period)
        nb = [r for r in qs if not branded(r.key)]
        pages = rows(db, snap, "page_us", period)
        out[period] = {
            "clicks": sum(r.values["clicks"] for r in pages), "impressions": sum(r.values["impressions"] for r in pages),
            "nb_clicks": sum(r.values["clicks"] for r in nb), "nb_impressions": sum(r.values["impressions"] for r in nb),
            "queries": len(qs), "nb_queries": len(nb),
            "pages_with_impressions": len(pages),
            "pages_no_clicks": sum(1 for r in pages if r.values["impressions"] and not r.values["clicks"]),
        }
    buckets = {k: 0 for k in ("1–3", "4–10", "11–20", "21–50", "50+")}
    for r in rows(db, snap, "query_us", "current"):
        if not branded(r.key):
            buckets[_bucket(r.values["position"])] += 1
    out["positions"] = [{"name": k, "value": v} for k, v in buckets.items()]
    countries = sorted(rows(db, snap, "country"), key=lambda r: -r.values["clicks"])
    out["countries"] = [{"name": r.key.upper(), "clicks": r.values["clicks"], "impressions": r.values["impressions"]}
                        for r in countries[:8]]
    days = sorted(rows(db, snap, "day_us"), key=lambda r: r.day)
    out["daily"] = [{"d": r.day.isoformat(), "clicks": r.values["clicks"], "impressions": r.values["impressions"]}
                    for r in days]
    return out


def query_pages(db: Session, snap: Snapshot | None = None) -> list[dict]:
    """US query×page rows (current 90 days) with the previous period's position, family and tier."""
    snap = snap or latest(db)
    if snap is None:
        return []
    prev = {r.key: r.values for r in rows(db, snap, "qp_us", "previous")}
    out = []
    for r in rows(db, snap, "qp_us", "current"):
        q, _, page = r.key.partition("\t")
        fam = family_of(q, page)
        out.append({"query": q, "page": page, "path": _path(page), **{k: r.values[k] for k in
                    ("clicks", "impressions", "ctr", "position")},
                    "prev_position": (prev.get(r.key) or {}).get("position"),
                    "branded": branded(q), "family": fam.id if fam else None, "tier": fam.tier if fam else 2})
    return out


def striking_distance(db: Session, min_impressions: int = 10, snap: Snapshot | None = None) -> list[dict]:
    """Non-branded US queries ranking 4–30 for one of our pages: the closest wins."""
    out = []
    for r in query_pages(db, snap):
        if r["branded"] or r["impressions"] < min_impressions or not 3.5 <= r["position"] <= 30:
            continue
        target = max(1.0, r["position"] - 3) if r["position"] <= 10 else max(3.0, r["position"] / 2)
        gain = r["impressions"] * max(0.0, expected_ctr(target) - r["ctr"])  # indicative, for ranking only
        out.append({**r, "potential": round(gain, 1)})
    return sorted(out, key=lambda r: (-r["potential"], r["position"]))


def ga_by_path(db: Session, snap: Snapshot | None = None) -> dict[str, dict]:
    """Per page path: organic landing sessions, all landing sessions, engaged sessions, and tracked events."""
    snap = snap or latest(db)
    out: dict[str, dict] = defaultdict(lambda: defaultdict(float))
    if snap is None:
        return {}
    for r in rows(db, snap, "ga_landing"):
        path, _, channel = r.key.partition("\t")
        d = out[path.split("?", 1)[0] or "/"]
        d["sessions"] += r.values.get("sessions", 0)
        d["engaged"] += r.values.get("engagedSessions", 0)
        if channel == "Organic Search":
            d["organic"] += r.values.get("sessions", 0)
    for r in rows(db, snap, "ga_page_event"):
        event, _, path = r.key.partition("\t")
        out[path.split("?", 1)[0] or "/"][event] += r.values.get("eventCount", 0)
    return {k: dict(v) for k, v in out.items()}


def page_table(db: Session, snap: Snapshot | None = None) -> list[dict]:
    """US search performance per page (current vs previous) joined with GA4 landings and enquiry events."""
    snap = snap or latest(db)
    if snap is None:
        return []
    prev = {r.key: r.values for r in rows(db, snap, "page_us", "previous")}
    ga = ga_by_path(db, snap)
    out = []
    for r in rows(db, snap, "page_us", "current"):
        p = _path(r.key)
        g = ga.get(p, {})
        fam = family_of(p)
        out.append({"url": r.key, "path": p, **{k: r.values[k] for k in ("clicks", "impressions", "position")},
                    "prev_clicks": (prev.get(r.key) or {}).get("clicks"),
                    "prev_impressions": (prev.get(r.key) or {}).get("impressions"),
                    "prev_position": (prev.get(r.key) or {}).get("position"),
                    "organic": g.get("organic", 0), "sessions": g.get("sessions", 0),
                    "form_start": g.get("form_start", 0), "form_submit": g.get("form_submit", 0),
                    "family": fam.id if fam else None, "tier": fam.tier if fam else 2})
    return sorted(out, key=lambda x: -x["impressions"])


def family_demand(db: Session, snap: Snapshot | None = None) -> list[dict]:
    """Per course family: US impressions, clicks, best position and queries; GA4 landings and enquiries."""
    from app.seo.families import FAMILIES
    snap = snap or latest(db)
    if snap is None:
        return []
    agg = {f.id: {"family": f.id, "label": f.label, "tier": f.tier, "impressions": 0, "clicks": 0, "queries": set(),
                  "best_position": None, "urls": set(), "organic": 0.0, "form_start": 0.0, "form_submit": 0.0}
           for f in FAMILIES}
    for r in query_pages(db, snap):
        if r["branded"] or not r["family"]:
            continue
        a = agg[r["family"]]
        a["impressions"] += r["impressions"]
        a["clicks"] += r["clicks"]
        a["queries"].add(r["query"])
        a["urls"].add(r["path"])
        if a["best_position"] is None or r["position"] < a["best_position"]:
            a["best_position"] = r["position"]
    for path, g in ga_by_path(db, snap).items():
        f = family_of(path)
        if f:
            a = agg[f.id]
            a["organic"] += g.get("organic", 0)
            a["form_start"] += g.get("form_start", 0)
            a["form_submit"] += g.get("form_submit", 0)
            a["urls"].add(path)
    out = []
    for a in agg.values():
        out.append({**a, "queries": len(a["queries"]), "urls": sorted(a["urls"])[:12], "url_count": len(a["urls"])})
    return sorted(out, key=lambda x: (x["tier"], -(x["form_start"] * 10 + x["impressions"])))


def ai_referrals(db: Session, snap: Snapshot | None = None) -> dict:
    snap = snap or latest(db)
    if snap is None:
        return {"state": "empty"}
    src = [r for r in rows(db, snap, "ga_source") if r.values.get("ai")]
    total = sum(r.values.get("sessions", 0) for r in rows(db, snap, "ga_source"))
    by = sorted(({"source": r.key, "sessions": r.values.get("sessions", 0),
                  "engaged": r.values.get("engagedSessions", 0), "key_events": r.values.get("keyEvents", 0)}
                 for r in src), key=lambda x: -x["sessions"])
    days = defaultdict(float)
    for r in rows(db, snap, "ga_ai_day"):
        days[r.day] += r.values.get("sessions", 0)
    channel = {r.key: r.values for r in rows(db, snap, "ga_channel")}
    return {"state": "live", "sources": by, "sessions": sum(x["sessions"] for x in by), "all_sessions": total,
            "assistant_channel": (channel.get("AI Assistant") or {}).get("sessions"),
            "daily": [{"d": d.isoformat(), "v": v} for d, v in sorted(days.items())],
            "window": snap.summary.get("ga4_window"), "error": snap.summary.get("ga4_error")}


def key_events(db: Session) -> list | None:
    snap = latest(db)
    return None if snap is None else snap.summary.get("key_events")
