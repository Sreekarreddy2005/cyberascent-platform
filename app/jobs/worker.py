"""Background worker: `python -m app.jobs.worker` (the `worker` service in compose.yml)."""
import logging
import signal
import time

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.jobs import queue
from app.jobs.handlers import HANDLERS, STAGED
from app.models import Job
from app.redact import redact

log = logging.getLogger("worker")
_stop = False


def run_one(worker: str = queue.WORKER_ID) -> bool:
    """Claim and run one job. Returns False when nothing was due."""
    db = SessionLocal()
    try:
        with db.begin():  # 1. claim: short transaction, takes the lease
            job = queue.claim(db, worker)
            if job is None:
                return False
            job_id, kind = job.id, job.kind
        try:
            if kind in STAGED:
                if not _run_staged(db, job_id, kind, worker):
                    return True
            else:
                with db.begin():  # 2. run: result and state commit together
                    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                    if not _owned(job, worker):
                        return True  # lease lost to the reaper; another worker owns it now
                    fn = HANDLERS.get(kind)
                    if fn is None:
                        raise queue.PermanentError(f"no handler for job kind '{kind}'")
                    queue.complete(db, job, fn(db, job))
            log.info("job %s %s done", job_id, kind)
        except Exception as e:  # 3. failure: separate transaction records it
            log.warning("job %s %s failed: %s", job_id, kind, redact(e))
            db.rollback()  # a staged handler may have left its last stage open
            with db.begin():
                job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                if job.status == "running":
                    queue.fail(db, job, e)
        return True
    finally:
        db.close()


def _owned(job: Job | None, worker: str) -> bool:
    return job is not None and job.status == "running" and job.lease_owner == worker


def _run_staged(db, job_id: int, kind: str, worker: str) -> bool:
    """A long job that commits between its stages (handlers.STAGED). The job row is not locked while it runs;
    the lease is checked at the start and again, under lock, in the final transaction that completes the job, so
    work done after a lost lease rolls back. Returns False when the lease was lost."""
    with db.begin():
        job = db.get(Job, job_id)
        if not _owned(job, worker):
            return False
    result = HANDLERS[kind](db, job)
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update().execution_options(populate_existing=True))
    if not _owned(job, worker):
        db.rollback()
        return False
    queue.complete(db, job, result)
    db.commit()
    return True


def reap_once() -> int:
    db = SessionLocal()
    try:
        with db.begin():
            return queue.reap(db)
    finally:
        db.close()


def plan_tick() -> None:
    """Growth agent (when CA_SEO_AUTORUN is on): the weekly SEO run and a daily check of released tickets.
    Weekly editorial rhythm (only when CA_BLOG_AUTOPLAN is on): a light trend check (Tue), the review of
    published posts with lessons and revisions (Wed, learning.py), then next week's plan (Thu), which uses the
    lessons accepted by then. Business keys make this idempotent; a missed time runs as soon as the worker is up."""
    from datetime import datetime, timedelta
    from datetime import time as dtime

    from app.blog import plan, schedule
    from app.security import utcnow
    s = get_settings()
    if not s.blog_autoplan and not s.seo_autorun:
        return
    today = utcnow().astimezone(schedule.tz()).date()
    monday = plan.week_start(today)

    def at(spec: str):
        day, hm = spec.split()
        h, m = hm.split(":")
        return datetime.combine(monday + timedelta(days=schedule.DAYS[day]), dtime(int(h), int(m)), schedule.tz())
    nxt = monday + timedelta(days=7)
    db = SessionLocal()
    try:
        if s.seo_autorun:  # growth agent: weekly run (Mon early, US Eastern) and a daily live check of tickets
            with db.begin():
                queue.enqueue_once(db, "seo.weekly", f"seo_weekly:{monday:%G-W%V}", {}, max_attempts=2,
                                   run_after=at(s.seo_weekly_day))
                queue.enqueue_once(db, "seo.verify", f"seo_verify:{today.isoformat()}", {}, max_attempts=2,
                                   run_after=datetime.combine(today, dtime(6, 0), schedule.tz()))
                # daily: IndexNow queue (simulated until enabled), before/after measurement of verified changes
                queue.enqueue_once(db, "seo.indexnow", f"seo_indexnow:{today.isoformat()}", {}, max_attempts=3,
                                   run_after=datetime.combine(today, dtime(6, 30), schedule.tz()))
                queue.enqueue_once(db, "seo.measure", f"seo_measure:{today.isoformat()}", {}, max_attempts=2,
                                   run_after=datetime.combine(today, dtime(7, 0), schedule.tz()))
                # weekly, after the crawl: Bing site data, PageSpeed (cached), discoverability assessment
                queue.enqueue_once(db, "seo.site_intel", f"seo_site_intel:{monday:%G-W%V}", {}, max_attempts=2,
                                   run_after=at(s.seo_site_intel_day))
        if not s.blog_autoplan:
            return
        with db.begin():
            queue.enqueue_once(db, "blog.weekly_plan", f"weekly_plan:{nxt:%G-W%V}", {"week": nxt.isoformat()},
                               max_attempts=2, run_after=at(s.blog_plan_day))
            queue.enqueue_once(db, "blog.trend_check", f"trend_check:{monday:%G-W%V}", {}, max_attempts=2,
                               run_after=at(s.blog_trend_check_day))
            queue.enqueue_once(db, "blog.weekly_review", f"weekly_review:{monday:%G-W%V}", {}, max_attempts=2,
                               run_after=at(s.blog_review_day))
    finally:
        db.close()


def ops_tick() -> None:
    from app import ops
    db = SessionLocal()
    try:
        with db.begin():
            r = ops.check(db)
        if r["raised"]:
            log.warning("ops check raised: %s", ", ".join(r["raised"]))
    finally:
        db.close()


def _heartbeat() -> None:
    try:
        from pathlib import Path
        Path(get_settings().worker_heartbeat_file).touch()
    except OSError:
        pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # httpx logs every request URL at INFO; some APIs (Bing Webmaster) take the key in the query string.
    for noisy in ("httpx", "httpcore", "googleapiclient.discovery"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    from app.redact import install_log_redaction
    install_log_redaction()  # every log line is redacted before it is written

    def stop(*_):
        global _stop
        _stop = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    poll = get_settings().worker_poll_seconds
    log.info("worker %s started; handlers: %s", queue.WORKER_ID, ", ".join(sorted(HANDLERS)))
    last_reap = last_plan = last_beat = 0.0
    while not _stop:
        if time.monotonic() - last_beat > 15:
            _heartbeat()
            last_beat = time.monotonic()
        if time.monotonic() - last_reap > 30:
            if n := reap_once():
                log.warning("requeued %s job(s) with expired leases", n)
            last_reap = time.monotonic()
        if time.monotonic() - last_plan > 600:
            try:
                plan_tick()
            except Exception:
                log.exception("planning tick failed")
            try:  # one failing check never stops the worker or the other checks' next run
                ops_tick()
            except Exception:
                log.exception("ops check failed")
            last_plan = time.monotonic()
        try:
            if not run_one():
                time.sleep(poll)
        except Exception:
            log.exception("worker loop error")
            time.sleep(poll)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
