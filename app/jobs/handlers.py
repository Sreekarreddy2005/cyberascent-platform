"""Job handlers. Each runs inside the transaction that marks the job done, so result and state commit together.
A handler must be idempotent: running it twice for the same job has the effect of running it once."""
from typing import Callable

from sqlalchemy.orm import Session

from app import approvals, audit
from app.jobs.queue import PermanentError
from app.models import ContentItem, Job

HANDLERS: dict[str, Callable[[Session, Job], dict]] = {}

# Channel → publisher. Filled in by later waves (blog: Wave 2, social: Wave 4).
CONNECTORS: dict[str, Callable[[Session, ContentItem], dict]] = {}


def handler(kind: str):
    def wrap(fn):
        HANDLERS[kind] = fn
        return fn
    return wrap


@handler("content.publish")
def publish(db: Session, job: Job) -> dict:
    p = job.payload
    item = db.get(ContentItem, p["item_id"], with_for_update=True)
    if item is None:
        raise PermanentError("Content item no longer exists")
    if item.status == "published" and item.current_version_id == p["version_id"]:
        return {"outcome": "already_published"}
    # Re-check inside this transaction: the content must still be exactly what was approved.
    if not approvals.valid_approval(db, p["item_id"], p["version_id"], p["content_hash"], p["approval_id"]):
        audit.record(db, "publish.refused_stale_approval", actor="system:worker", entity_type="content",
                     entity_id=item.id, detail={"job": job.id})
        return {"outcome": "refused", "why": "approval no longer matches the current content"}
    if item.is_sample:
        return {"outcome": "held", "why": "sample item: never published"}
    connector = CONNECTORS.get(item.channel)
    if connector is None:
        return {"outcome": "held", "why": f"no publisher for channel '{item.channel}' yet"}
    result = connector(db, item)
    item.status = "published"
    audit.record(db, "content.published", actor="system:worker", entity_type="content", entity_id=item.id,
                 detail={"job": job.id, **result})
    return {"outcome": "published", **result}


@handler("system.echo")
def echo(db: Session, job: Job) -> dict:
    """Health check for the worker; also used by tests."""
    if job.payload.get("fail") == "permanent":
        raise PermanentError("asked to fail")
    if job.payload.get("fail") == "retry":
        raise RuntimeError("temporary failure")
    return {"echo": job.payload.get("message", "ok")}


def _register_optional():
    # Imported here to keep optional integrations out of the import path of tests that don't need them.
    from app.baseline import capture  # noqa: F401
    from app.gateway import jobs as gateway_jobs  # noqa: F401


_register_optional()
