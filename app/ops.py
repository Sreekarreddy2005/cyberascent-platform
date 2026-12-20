"""Operational checks for unattended running (Wave 3 release hardening). No extra monitoring service: problems
become rows in the existing alert list (deduplicated), shown in the portal's alert badge, on Jobs and on Usage.

`check()` runs in the worker every 10 minutes (with the planning tick). `worker_health()` is computed on page view,
because a stopped worker cannot report that it stopped.

What is checked:
- the background worker: overdue queued jobs mean it is not running (or is stuck)
- dead-letter jobs (a job that failed all its attempts): one alert per job
- disk space where the platform writes (media, database volume when visible) and the database size
- weekly data that stopped arriving (Search Console/GA4 baseline, the SEO crawl, Bing/PageSpeed/indexing)
Housekeeping: succeeded jobs older than 90 days are deleted (failed jobs, the audit log and approvals are kept).
"""
import shutil
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Alert, Job
from app.security import utcnow

STALL_MINUTES = 20          # a job due this long ago and still queued: the worker is not taking work
DISK_ALERT_PCT = 85
KEEP_SUCCEEDED_DAYS = 90
# kind -> days without a success before it is reported (weekly jobs get a week plus margin)
FRESHNESS = {"seo.weekly": 9, "seo.site_intel": 9, "blog.weekly_review": 9}


def _alert(db: Session, kind: str, key: str, message: str) -> bool:
    return db.execute(insert(Alert).values(kind=kind[:32], dedupe_key=key[:160], message=message)
                      .on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(Alert.id)).scalar() is not None


def worker_health(db: Session) -> dict:
    """{"state": "ok" | "stalled" | "idle", "oldest_due_minutes", "last_finished"}."""
    oldest = db.scalar(select(func.min(Job.run_after)).where(Job.status == "queued", Job.run_after <= func.now()))
    last = db.scalar(select(func.max(Job.finished_at)))
    now = utcnow()
    late = (now - oldest).total_seconds() / 60 if oldest else 0
    state = "stalled" if late >= STALL_MINUTES else ("ok" if last or oldest else "idle")
    return {"state": state, "oldest_due_minutes": round(late), "last_finished": last}


def disk(paths: list[str] | None = None) -> list[dict]:
    out = []
    for p in paths or [get_settings().media_dir, "/var/lib/postgresql/data", "/"]:
        if not Path(p).exists():
            continue
        u = shutil.disk_usage(p)
        out.append({"path": p, "used_pct": round(100 * u.used / u.total, 1), "free_gb": round(u.free / 2**30, 1)})
    return out


def check(db: Session, *, disk_paths: list[str] | None = None) -> dict:
    s = get_settings()
    now = utcnow()
    today = now.date().isoformat()
    raised = []

    w = worker_health(db)
    # reported by whichever process notices first (the portal shows it live too)
    if w["state"] == "stalled" and _alert(
            db, "ops_worker", f"ops_worker:{today}",
            f"Background jobs are {w['oldest_due_minutes']} minutes overdue: the worker may be stopped. "
            "Check `docker compose ps` and the worker log."):
        raised.append("worker")

    for j in db.scalars(select(Job).where(Job.status == "dead", Job.finished_at >= now - timedelta(days=2))):
        last = (j.errors[-1].get("message") if j.errors else "")[:200]
        if _alert(db, "job_dead", f"job_dead:{j.id}",
                  f"Job #{j.id} ({j.kind}) failed after {j.attempts} attempt(s): {last} — replay it from Jobs "
                  "once the cause is fixed."):
            raised.append(f"job {j.id}")

    for d in disk(disk_paths):
        if d["used_pct"] >= DISK_ALERT_PCT and _alert(
                db, "ops_disk", f"ops_disk:{d['path']}:{today}",
                f"Disk {d['path']} is {d['used_pct']}% full ({d['free_gb']} GB free)."):
            raised.append(f"disk {d['path']}")
    db_mb = round((db.scalar(text("SELECT pg_database_size(current_database())")) or 0) / 2**20)
    if db_mb >= s.ops_db_alert_mb and _alert(db, "ops_db", f"ops_db:{today}",
                                             f"The platform database is {db_mb} MB (alert at {s.ops_db_alert_mb} MB)."):
        raised.append("db size")

    weekly = {"seo.weekly": s.seo_autorun, "seo.site_intel": s.seo_autorun, "blog.weekly_review": s.blog_autoplan}
    for kind, days in FRESHNESS.items():
        if not weekly.get(kind):
            continue
        last_ok = db.scalar(select(func.max(Job.finished_at)).where(Job.kind == kind, Job.status == "succeeded"))
        first = db.scalar(select(func.min(Job.created_at)).where(Job.kind == kind))
        stale = first and first < now - timedelta(days=days) and (last_ok is None or
                                                                  last_ok < now - timedelta(days=days))
        if stale and _alert(db, "ops_stale", f"ops_stale:{kind}:{today}",
                            f"No successful {kind} run for {days}+ days: the data behind the dashboard is getting old."):
            raised.append(f"stale {kind}")

    pruned = db.execute(delete(Job).where(Job.status == "succeeded",
                                          Job.finished_at < now - timedelta(days=KEEP_SUCCEEDED_DAYS))).rowcount
    return {"worker": w["state"], "db_mb": db_mb, "disk": disk(disk_paths), "raised": raised, "pruned_jobs": pruned}
