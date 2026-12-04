import threading
from datetime import timedelta

from sqlalchemy import select, update

from app.db import SessionLocal, session_scope
from app.jobs import queue
from app.jobs.worker import run_one
from app.models import Alert, Job
from app.security import utcnow
from tests.conftest import make_user


def test_enqueue_is_idempotent_on_business_key():
    with session_scope() as db:
        a = queue.enqueue(db, "system.echo", "k1", {"message": "one"})
        b = queue.enqueue(db, "system.echo", "k1", {"message": "two"})
        assert a.id == b.id and db.scalar(select(Job).where(Job.id == a.id)).payload["message"] == "one"


def test_two_workers_never_claim_the_same_job():
    with session_scope() as db:
        for i in range(20):
            queue.enqueue(db, "system.echo", f"k{i}", {})
    claimed, lock = [], threading.Lock()

    def worker(name):
        while True:
            s = SessionLocal()
            with s.begin():
                j = queue.claim(s, name)
                if j is None:
                    s.close()
                    return
                with lock:
                    claimed.append(j.id)
            s.close()

    ts = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(claimed) == 20 and len(set(claimed)) == 20


def test_success_records_result():
    with session_scope() as db:
        j = queue.enqueue(db, "system.echo", "ok", {"message": "hi"})
    assert run_one("t")
    with session_scope() as db:
        j = db.get(Job, j.id)
        assert j.status == "succeeded" and j.result == {"echo": "hi"}


def test_retryable_failure_backs_off_then_dead_letters_with_alert():
    with session_scope() as db:
        j = queue.enqueue(db, "system.echo", "retry", {"fail": "retry"}, max_attempts=2)
    run_one("t")
    with session_scope() as db:
        job = db.get(Job, j.id)
        assert job.status == "queued" and job.attempts == 1 and job.run_after > utcnow()
        job.run_after = utcnow() - timedelta(seconds=1)
    run_one("t")
    with session_scope() as db:
        job = db.get(Job, j.id)
        assert job.status == "dead" and len(job.errors) == 2
        assert db.scalar(select(Alert).where(Alert.kind == "job_dead"))


def test_permanent_failure_goes_straight_to_dead_and_replay_requeues():
    with session_scope() as db:
        j = queue.enqueue(db, "system.echo", "perm", {"fail": "permanent"}, max_attempts=5)
    run_one("t")
    with session_scope() as db:
        assert db.get(Job, j.id).status == "dead"
        queue.replay(db, j.id, make_user(db, "admin"))
        job = db.get(Job, j.id)
        assert job.status == "queued" and job.attempts == 0


def test_reaper_requeues_expired_lease():
    with session_scope() as db:
        j = queue.enqueue(db, "system.echo", "lease", {})
        queue.claim(db, "dead-worker")
    with session_scope() as db:
        db.execute(update(Job).where(Job.id == j.id).values(lease_expires_at=utcnow() - timedelta(seconds=5)))
    with session_scope() as db:
        assert queue.reap(db) == 1
        assert db.get(Job, j.id).status == "queued"


def test_unknown_kind_is_dead_lettered():
    with session_scope() as db:
        j = queue.enqueue(db, "no.such.kind", "x", {})
    run_one("t")
    with session_scope() as db:
        assert db.get(Job, j.id).status == "dead"
