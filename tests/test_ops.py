"""Unattended running: worker-stall detection, dead-job and disk alerts (deduplicated), stale weekly data, job
housekeeping, the portal banner, and recovery of a job whose worker died mid-run."""
from collections import namedtuple
from datetime import timedelta

from sqlalchemy import select

from app import ops
from app.db import session_scope
from app.jobs import queue
from app.jobs.worker import reap_once, run_one
from app.models import Alert, Job
from app.security import utcnow
from tests.test_web import signed_in


def _job(db, kind="test.noop", status="queued", **kw):
    j = Job(kind=kind, business_key=f"{kind}:{utcnow().timestamp()}:{kw.get('attempts', 0)}:{status}",
            payload={}, status=status, **kw)
    db.add(j)
    db.flush()
    return j


def test_overdue_jobs_mean_the_worker_is_stalled_and_raise_one_alert(db):
    assert ops.worker_health(db)["state"] == "idle"
    _job(db, run_after=utcnow() - timedelta(minutes=45))
    w = ops.worker_health(db)
    assert w["state"] == "stalled" and w["oldest_due_minutes"] >= 44
    r1, r2 = ops.check(db, disk_paths=[]), ops.check(db, disk_paths=[])
    assert r1["raised"] == ["worker"] and r2["raised"] == []  # deduplicated per day
    assert db.scalar(select(Alert).where(Alert.kind == "ops_worker")) is not None


def test_dead_jobs_disk_and_stale_data_raise_alerts(db, monkeypatch):
    _job(db, status="dead", attempts=3, finished_at=utcnow(), errors=[{"message": "HTTP 503 from Bing"}])
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(ops.shutil, "disk_usage", lambda p: Usage(100 * 2**30, 90 * 2**30, 10 * 2**30))
    monkeypatch.setattr(ops.get_settings(), "seo_autorun", True)
    _job(db, kind="seo.weekly", status="succeeded", created_at=utcnow() - timedelta(days=20),
         finished_at=utcnow() - timedelta(days=20))
    r = ops.check(db, disk_paths=["/"])
    assert any(x.startswith("job ") for x in r["raised"]) and "disk /" in r["raised"] and "stale seo.weekly" in r["raised"]
    msg = db.scalar(select(Alert.message).where(Alert.kind == "job_dead"))
    assert "HTTP 503 from Bing" in msg and "replay" in msg


def test_old_succeeded_jobs_are_pruned_failed_ones_kept(db):
    old = utcnow() - timedelta(days=120)
    a = _job(db, status="succeeded", finished_at=old)
    b = _job(db, status="dead", finished_at=old, attempts=5)
    c = _job(db, status="succeeded", finished_at=utcnow())
    ids = (a.id, b.id, c.id)
    assert ops.check(db, disk_paths=[])["pruned_jobs"] == 1
    db.expire_all()
    assert [db.get(Job, i) is not None for i in ids] == [False, True, True]


def test_portal_shows_a_stalled_worker():
    c, _ = signed_in("marketing_owner")
    with session_scope() as db:
        _job(db, run_after=utcnow() - timedelta(minutes=30))
    assert "minutes behind" in c.get("/overview").text


def test_a_job_whose_worker_died_is_requeued_and_finished_by_another_worker(db):
    """Worker restart: the lease expires, the reaper requeues, the next worker completes it (once)."""
    with session_scope() as s:
        queue.enqueue(s, "seo.indexnow", "ops-test-crash", {}, max_attempts=3)
    with session_scope() as s:
        j = queue.claim(s, "dead-worker")
        assert j is not None
        j.lease_expires_at = utcnow() - timedelta(seconds=1)  # the worker was killed mid-run
    assert reap_once() == 1
    assert run_one("new-worker")
    with session_scope() as s:
        j = s.scalar(select(Job).where(Job.business_key == "ops-test-crash"))
        assert j.status == "succeeded" and j.attempts == 2
