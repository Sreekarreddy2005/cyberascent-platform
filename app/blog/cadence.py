"""Publishing cadence: 1 post a week by default (approved 8 Dec 2026). The agent recommends a change from
measured results; it never changes the cadence itself (the marketing owner does, on the Topics page).

Rules (deliberately simple and explainable; revisited at the monthly calibration):
* not enough history (< 6 published posts or < 8 weeks since the first) → keep, and say what is missing
* quality or review strain (≥ 30% of packages rejected or failed in 8 weeks) → reduce or keep at 1
* budget strain (≥ 80% of the blog ceiling used this month) → keep
* posts gaining (median 28-day US impressions of recent posts above the earlier ones, ≥ 10 approvals,
  rejection < 15%) → suggest one more post a week, up to 3
"""
from datetime import timedelta
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import gateway
from app.blog import schedule
from app.models import Approval, ContentItem, MetricRow, Topic
from app.security import utcnow


def recommend(db: Session) -> dict:
    now = utcnow()
    current = schedule.posts_per_week(db)
    since = now - timedelta(weeks=8)
    published = db.scalars(select(ContentItem).where(ContentItem.channel == "blog",
                                                     ContentItem.status == "published",
                                                     ContentItem.is_sample.is_(False))).all()
    decisions = dict(db.execute(select(Approval.decision, func.count()).join(
        ContentItem, ContentItem.id == Approval.item_id).where(
        ContentItem.channel == "blog", Approval.decided_at > since).group_by(Approval.decision)).all())
    failed = db.scalar(select(func.count(Topic.id)).where(Topic.status == "failed", Topic.created_at > since)) or 0
    approved, rejected = decisions.get("approved", 0), decisions.get("rejected", 0)
    total = approved + rejected + failed
    cap = gateway.cap_for(db, "blog")
    used = float(gateway.month_spend(db, "blog") / cap[0]) if cap and cap[0] else 0.0
    out = {"current": current, "suggested": current, "evidence": {
        "published": len(published), "approved_8w": approved, "rejected_8w": rejected, "failed_8w": failed,
        "budget_used": round(used, 3)}}
    first = min((p.scheduled_for or p.created_at for p in published), default=None)
    if len(published) < 6 or first is None or now - first < timedelta(weeks=8):
        out["text"] = (f"Keep {current} a week. Not enough history yet: {len(published)} published post(s); a "
                       f"recommendation needs at least 6 posts and 8 weeks of results.")
        return out
    if total and (rejected + failed) / total >= 0.3:
        out["suggested"] = max(1, current - 1)
        out["text"] = (f"Reduce to {out['suggested']} a week: {rejected + failed} of {total} recent packages were "
                       f"rejected or failed checks. Quality first.")
        return out
    if used >= 0.8:
        out["text"] = f"Keep {current} a week: {used:.0%} of this month's blog ceiling is used."
        return out
    impressions = []
    for p in sorted(published, key=lambda p: p.scheduled_for or p.created_at):
        url = (p.current_version.meta or {}).get("canonical_url")
        rows = db.scalars(select(MetricRow).where(MetricRow.grain == "page_us", MetricRow.key == url)).all()
        if rows:
            impressions.append(sum(float(r.values.get("impressions", 0)) for r in rows))
    if len(impressions) >= 6:
        half = len(impressions) // 2
        early, late = median(impressions[:half]), median(impressions[half:])
        out["evidence"].update(median_early=early, median_recent=late)
        if late > early and approved >= 10 and (not total or rejected / total < 0.15) and current < 3:
            out["suggested"] = current + 1
            out["text"] = (f"Consider {current + 1} a week: recent posts reach more US searchers (median "
                           f"{late:.0f} vs {early:.0f} impressions) and approvals are steady.")
            return out
    out["text"] = f"Keep {current} a week: results are steady; no signal yet that more posts would help."
    return out
