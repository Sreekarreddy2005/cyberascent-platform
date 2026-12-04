"""Read model for the dashboard. Everything is computed from the latest snapshot per source, for a chosen
range and the previous range of the same length, so every tile and chart on a page agrees."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baseline.capture import TRACKING_PLAN
from app.models import MetricRow, Snapshot

RANGES = {"28": "Last 28 days", "90": "Last 90 days", "180": "Last 6 months", "365": "Last 12 months"}
MIN_RECORDS = 5  # below this a rate is not shown (wireframe: "below reporting threshold")


def latest(db: Session, source: str) -> Snapshot | None:
    return db.scalar(select(Snapshot).where(Snapshot.source == source).order_by(Snapshot.captured_at.desc())
                     .limit(1))


def baseline(db: Session, source: str) -> Snapshot | None:
    return db.scalar(select(Snapshot).where(Snapshot.source == source, Snapshot.is_baseline.is_(True)).limit(1))


def _rows(db, snap, grain):
    return db.scalars(select(MetricRow).where(MetricRow.snapshot_id == snap.id, MetricRow.grain == grain)).all()


def _windows(end: date, days: int):
    cur = (end - timedelta(days=days - 1), end)
    prev = (cur[0] - timedelta(days=days), cur[0] - timedelta(days=1))
    return cur, prev


def _bucket(points: list[dict], days: int) -> tuple[list[dict], str]:
    """Daily up to 90 days; weekly totals beyond that, so a long trend reads as a trend, not noise."""
    if days <= 90:
        return points, "day"
    out = []
    for i in range(0, len(points), 7):
        chunk = points[i:i + 7]
        out.append({"d": chunk[0]["d"], "v": sum(p["v"] for p in chunk), "n": len(chunk)})
    return out, "week"


def _pair(cur: list[dict], prev: list[dict], days: int) -> dict:
    c, grain = _bucket(cur, days)
    p, _ = _bucket(prev, days)
    return {"current": c, "previous": p, "grain": grain}


def _delta(cur, prev):
    if prev in (None, 0):
        return None
    return (cur - prev) / prev


def _sum_by(rows, window, metric, key=None):
    a, b = window
    out = defaultdict(float)
    for r in rows:
        if r.day and a <= r.day <= b:
            out[r.key if key else "all"] += r.values.get(metric, 0) or 0
    return out


def site_overview(db: Session, days: int) -> dict:
    snap = latest(db, "ga4")
    if snap is None:
        return {"state": "empty"}
    end = snap.period_end
    cur, prev = _windows(end, days)
    daily = _rows(db, snap, "day")
    by_day = {r.day: r.values for r in daily}

    def series(window):
        a, _ = window
        return [{"d": (a + timedelta(days=i)).isoformat(),
                 "v": (by_day.get(a + timedelta(days=i)) or {}).get("sessions", 0)} for i in range(days)]

    def total(window, m):
        a, b = window
        return sum((v.get(m, 0) or 0) for d, v in by_day.items() if a <= d <= b)

    events = _rows(db, snap, "event_day")
    ev_cur, ev_prev = _sum_by(events, cur, "eventCount", key=True), _sum_by(events, prev, "eventCount", key=True)
    channels = _rows(db, snap, "channel_day")
    ch_cur, ch_prev = _sum_by(channels, cur, "sessions", key=True), _sum_by(channels, prev, "sessions", key=True)

    tiles = []
    for label, cur_v, prev_v, note in (
        ("Sessions", total(cur, "sessions"), total(prev, "sessions"), "Visits to www.cyberascent.com"),
        ("Users", total(cur, "totalUsers"), total(prev, "totalUsers"), "Sum of daily users"),
        ("Enquiry forms opened", ev_cur.get("form_start", 0), ev_prev.get("form_start", 0), "form_start events"),
        ("Enquiries submitted", ev_cur.get("form_submit", 0), ev_prev.get("form_submit", 0), "form_submit events"),
    ):
        tiles.append({"label": label, "value": cur_v, "prev": prev_v, "delta": _delta(cur_v, prev_v),
                      "note": note})

    sessions = total(cur, "sessions")
    submits = ev_cur.get("form_submit", 0)
    funnel = [
        {"stage": "Sessions", "value": sessions},
        {"stage": "Form opened", "value": ev_cur.get("form_start", 0)},
        {"stage": "Form submitted", "value": submits},
    ]
    for i in range(1, len(funnel)):
        a, b = funnel[i - 1]["value"], funnel[i]["value"]
        funnel[i]["rate"] = (b / a) if a >= MIN_RECORDS else None

    channel_list = sorted(({"name": k, "value": v, "prev": ch_prev.get(k, 0), "delta": _delta(v, ch_prev.get(k))}
                           for k, v in ch_cur.items()), key=lambda x: -x["value"])
    pages = sorted(({"path": r.key, "sessions": r.values.get("sessions", 0), "users": r.values.get("totalUsers", 0)}
                    for r in _rows(db, snap, "page")), key=lambda x: -x["sessions"])[:10]

    first_data = min((d for d, v in by_day.items() if v.get("sessions")), default=None)
    partial = first_data is not None and prev[0] < first_data
    return {
        "state": "live", "captured_at": snap.captured_at.isoformat(), "end": end.isoformat(),
        "window": [cur[0].isoformat(), cur[1].isoformat()], "prev_window": [prev[0].isoformat(), prev[1].isoformat()],
        "first_data": first_data.isoformat() if first_data else None, "prev_partial": partial,
        "tiles": tiles, "series": _pair(series(cur), series(prev), days),
        "channels": channel_list, "funnel": funnel, "pages": pages,
        "conversion": (submits / sessions) if sessions >= MIN_RECORDS else None,
    }


def tracking_gap(db: Session) -> dict:
    snap = latest(db, "ga4")
    if snap is None:
        return {"state": "empty"}
    s = snap.summary
    return {"state": "live", "events": s.get("tracking_gap", []), "key_events": s.get("key_events"),
            "other_events": s.get("other_events", []), "plan": TRACKING_PLAN,
            "captured_at": snap.captured_at.isoformat()}


def search_overview(db: Session, days: int) -> dict:
    snap = latest(db, "gsc")
    if snap is None:
        return {"state": "empty"}
    end = snap.period_end
    cur, prev = _windows(end, days)
    daily = {r.day: r.values for r in _rows(db, snap, "day")}

    def series(window, metric):
        a, _ = window
        return [{"d": (a + timedelta(days=i)).isoformat(),
                 "v": (daily.get(a + timedelta(days=i)) or {}).get(metric, 0)} for i in range(days)]

    def total(window, m):
        a, b = window
        return sum(v.get(m, 0) for d, v in daily.items() if a <= d <= b)

    def avg_pos(window):
        a, b = window
        imp = sum(v["impressions"] for d, v in daily.items() if a <= d <= b)
        return (sum(v["position"] * v["impressions"] for d, v in daily.items() if a <= d <= b) / imp) if imp else None

    tiles = []
    for label, c, p in (("Clicks from Google", total(cur, "clicks"), total(prev, "clicks")),
                        ("Impressions", total(cur, "impressions"), total(prev, "impressions"))):
        tiles.append({"label": label, "value": c, "prev": p, "delta": _delta(c, p)})
    ci, pi = total(cur, "impressions"), total(prev, "impressions")
    ctr_c = total(cur, "clicks") / ci if ci else None
    ctr_p = total(prev, "clicks") / pi if pi else None
    tiles.append({"label": "Click-through rate", "value": ctr_c, "prev": ctr_p, "format": "pct",
                  "delta": _delta(ctr_c, ctr_p) if ctr_c is not None else None})
    pc, pp = avg_pos(cur), avg_pos(prev)
    tiles.append({"label": "Average position", "value": pc, "prev": pp, "format": "pos",
                  "delta": _delta(pc, pp) if pc else None, "lower_is_better": True})

    def ranked(grain):
        rows = _rows(db, snap, grain)
        prev_map = {r.key: r.values for r in rows if r.values.get("period") == "previous"}
        out = [{"key": r.key, **r.values, "prev_position": (prev_map.get(r.key) or {}).get("position"),
                "prev_clicks": (prev_map.get(r.key) or {}).get("clicks")}
               for r in rows if r.values.get("period") == "current"]
        return sorted(out, key=lambda x: (-x["clicks"], -x["impressions"]))[:25]

    buckets = {"1–3": 0, "4–10": 0, "11–20": 0, "21+": 0}
    for q in (r for r in _rows(db, snap, "query") if r.values.get("period") == "current"):
        p = q.values["position"]
        key = "1–3" if p <= 3 else "4–10" if p <= 10 else "11–20" if p <= 20 else "21+"
        buckets[key] += 1
    return {"state": "live", "site": snap.summary.get("site"), "captured_at": snap.captured_at.isoformat(),
            "window": [cur[0].isoformat(), cur[1].isoformat()], "tiles": tiles,
            "clicks": _pair(series(cur, "clicks"), series(prev, "clicks"), days),
            "impressions": _pair(series(cur, "impressions"), series(prev, "impressions"), days),
            "queries": ranked("query"), "pages": ranked("page"),
            "positions": [{"name": k, "value": v} for k, v in buckets.items()],
            "query_window_note": "Queries and pages compare the last 90 days with the 90 days before"}
