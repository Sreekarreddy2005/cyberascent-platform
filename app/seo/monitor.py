"""Performance monitoring of verified SEO changes: the URL's US Search Console numbers when the change was applied
(baseline) against the latest numbers once `seo_measure_days` have passed (outcome).

Before/after windows, not a controlled experiment: rankings move for many reasons. The dashboard shows both
windows and says so.
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.models import SeoChange
from app.security import utcnow
from app.seo import execute


def measure(db: Session) -> dict:
    due = utcnow() - timedelta(days=get_settings().seo_measure_days)
    rows = db.scalars(select(SeoChange).where(SeoChange.state == "verified", SeoChange.outcome.is_(None),
                                              SeoChange.verified_at <= due, SeoChange.baseline.is_not(None))).all()
    done = 0
    for ch in rows:
        now = execute.baseline_for(db, ch.target_url)
        if not now or now.get("snapshot") == (ch.baseline or {}).get("snapshot"):
            continue  # no newer search data yet
        b = ch.baseline or {}
        ch.outcome = {**now, "measured_at": utcnow().isoformat(),
                      "delta_clicks": (now.get("clicks") or 0) - (b.get("clicks") or 0),
                      "delta_impressions": (now.get("impressions") or 0) - (b.get("impressions") or 0)}
        done += 1
    if done:
        audit.record(db, "seo.measured", actor="agent:seo", detail={"changes": done})
    return {"measured": done, "waiting": len(rows) - done}
