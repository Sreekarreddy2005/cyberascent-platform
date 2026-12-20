"""PostgreSQL job queue with the semantics in HLD §9.4.

* enqueue is idempotent on a unique business key
* claim uses SELECT … FOR UPDATE SKIP LOCKED: no job is ever claimed by two workers
* each claim takes a lease; `reap()` requeues jobs whose worker died
* a handler's result and the job's state change commit in the same transaction
* bounded retries with exponential backoff and jitter; non-retryable errors go straight to dead letter
* dead jobs keep their error history, raise an alert, and can be replayed
"""
import os
import random
import socket
from datetime import timedelta

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.models import Alert, Job, User
from app.redact import redact, redact_obj
from app.security import utcnow

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
# Jobs that legitimately run for minutes (a local model drafting an article) get a longer lease.
LONG_LEASES = {"blog.generate": 3600, "research.weekly": 3600, "blog.performance": 1800, "blog.weekly_plan": 3600,
               "blog.trend_check": 1800, "blog.revise": 3600, "blog.weekly_review": 1800}


class RetryableError(Exception):
    """Temporary failure (network, rate limit). The job is retried with backoff."""


class PermanentError(Exception):
    """Will never succeed as is (bad input, refused by policy). Goes straight to dead letter."""


class Deferred(Exception):
    """Not a failure: the job must wait (e.g. the monthly budget is used up). It is requeued for `run_after`
    without using up an attempt, and an alert says why."""

    def __init__(self, message: str, run_after):
        super().__init__(message)
        self.run_after = run_after


def enqueue(db: Session, kind: str, business_key: str, payload: dict, *, max_attempts: int = 5,
            run_after=None) -> Job:
    return enqueue_once(db, kind, business_key, payload, max_attempts=max_attempts, run_after=run_after)[0]


def enqueue_once(db: Session, kind: str, business_key: str, payload: dict, *, max_attempts: int = 5,
                 run_after=None) -> tuple[Job, bool]:
    """(job, created): created is False when a job with this business key already existed."""
    stmt = insert(Job).values(kind=kind, business_key=business_key, payload=payload, max_attempts=max_attempts,
                              **({"run_after": run_after} if run_after else {}))
    stmt = stmt.on_conflict_do_nothing(index_elements=["business_key"]).returning(Job.id)
    created = db.execute(stmt).scalar() is not None
    return db.scalar(select(Job).where(Job.business_key == business_key)), created


def claim(db: Session, worker: str = WORKER_ID, kinds: list[str] | None = None) -> Job | None:
    """Claim one due job. Call inside a transaction; the row stays locked until it commits."""
    lease = timedelta(seconds=get_settings().job_lease_seconds)
    q = (select(Job).where(Job.status == "queued", Job.run_after <= text("now()"))
         .order_by(Job.run_after, Job.id).limit(1).with_for_update(skip_locked=True))
    if kinds:
        q = q.where(Job.kind.in_(kinds))
    job = db.scalar(q)
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.lease_owner = worker
    job.lease_expires_at = utcnow() + max(lease, timedelta(seconds=LONG_LEASES.get(job.kind, 0)))
    return job


def complete(db: Session, job: Job, result: dict | None) -> None:
    job.status = "succeeded"
    job.result = redact_obj(result or {})
    job.finished_at = utcnow()
    job.lease_owner = None
    job.lease_expires_at = None


def _backoff_seconds(attempt: int) -> float:
    base = min(30 * (2 ** (attempt - 1)), 3600)
    return base * random.uniform(0.8, 1.2)


def fail(db: Session, job: Job, error: Exception) -> None:
    if isinstance(error, Deferred):
        job.status, job.attempts = "queued", max(0, job.attempts - 1)
        job.run_after, job.lease_owner, job.lease_expires_at = error.run_after, None, None
        db.execute(insert(Alert).values(kind="job_paused", dedupe_key=f"job_paused:{job.id}:{error.run_after:%Y%m}",
                                        message=f"Job {job.kind} #{job.id} paused until "
                                                f"{error.run_after:%-d %b %Y}: {redact(error)[:300]}")
                   .on_conflict_do_nothing(index_elements=["dedupe_key"]))
        return
    retryable = not isinstance(error, PermanentError)
    job.errors = [*job.errors, {"at": utcnow().isoformat(), "attempt": job.attempts,
                                "type": type(error).__name__, "message": redact(error)[:2000],
                                "retryable": retryable}]
    job.lease_owner = None
    job.lease_expires_at = None
    if retryable and job.attempts < job.max_attempts:
        job.status = "queued"
        job.run_after = utcnow() + timedelta(seconds=_backoff_seconds(job.attempts))
        return
    job.status = "dead"
    job.finished_at = utcnow()
    db.execute(insert(Alert).values(kind="job_dead", dedupe_key=f"job_dead:{job.id}:{job.attempts}",
                                    message=f"Job {job.kind} #{job.id} failed for good: {str(error)[:300]}")
               .on_conflict_do_nothing(index_elements=["dedupe_key"]))
    audit.record(db, "job.dead", actor="system:worker", entity_type="job", entity_id=job.id,
                 detail={"kind": job.kind, "error": str(error)[:500]})


def reap(db: Session) -> int:
    """Requeue running jobs whose lease expired (worker crashed or was killed)."""
    res = db.execute(update(Job).where(Job.status == "running", Job.lease_expires_at < text("now()"))
                     .values(status="queued", lease_owner=None, lease_expires_at=None, run_after=text("now()")))
    return res.rowcount or 0


def replay(db: Session, job_id: int, user: User) -> Job:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None or job.status != "dead":
        raise ValueError("Only dead jobs can be replayed")
    job.status = "queued"
    job.attempts = 0
    job.run_after = utcnow()
    job.finished_at = None
    audit.record(db, "job.replayed", user=user, entity_type="job", entity_id=job.id, detail={"kind": job.kind})
    return job


def stats(db: Session) -> dict:
    rows = db.execute(text("""
        SELECT status, count(*) AS n,
               min(run_after) FILTER (WHERE status = 'queued' AND run_after <= now()) AS oldest_due
        FROM jobs GROUP BY status""")).all()
    out = {"queued": 0, "running": 0, "succeeded": 0, "dead": 0, "oldest_due": None}
    for status, n, oldest in rows:
        out[status] = n
        if oldest:
            out["oldest_due"] = oldest
    day = db.execute(text("""
        SELECT count(*) FILTER (WHERE status = 'succeeded'), count(*) FILTER (WHERE status = 'dead')
        FROM jobs WHERE finished_at > now() - interval '24 hours'""")).one()
    out["done_24h"], out["dead_24h"] = day
    return out
