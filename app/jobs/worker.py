"""Background worker: `python -m app.jobs.worker` (the `worker` service in compose.yml)."""
import logging
import signal
import time

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.jobs import queue
from app.jobs.handlers import HANDLERS
from app.models import Job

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
            with db.begin():  # 2. run: result and state commit together
                job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                if job.status != "running" or job.lease_owner != worker:
                    return True  # lease lost to the reaper; another worker owns it now
                fn = HANDLERS.get(kind)
                if fn is None:
                    raise queue.PermanentError(f"no handler for job kind '{kind}'")
                queue.complete(db, job, fn(db, job))
            log.info("job %s %s done", job_id, kind)
        except Exception as e:  # 3. failure: separate transaction records it
            log.warning("job %s %s failed: %s", job_id, kind, e)
            with db.begin():
                job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
                if job.status == "running":
                    queue.fail(db, job, e)
        return True
    finally:
        db.close()


def reap_once() -> int:
    db = SessionLocal()
    try:
        with db.begin():
            return queue.reap(db)
    finally:
        db.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    def stop(*_):
        global _stop
        _stop = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    poll = get_settings().worker_poll_seconds
    log.info("worker %s started; handlers: %s", queue.WORKER_ID, ", ".join(sorted(HANDLERS)))
    last_reap = 0.0
    while not _stop:
        if time.monotonic() - last_reap > 30:
            if n := reap_once():
                log.warning("requeued %s job(s) with expired leases", n)
            last_reap = time.monotonic()
        try:
            if not run_one():
                time.sleep(poll)
        except Exception:
            log.exception("worker loop error")
            time.sleep(poll)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
