"""Job handlers. Each runs inside the transaction that marks the job done, so result and state commit together.
A handler must be idempotent: running it twice for the same job has the effect of running it once.

A STAGED handler commits at its own stage boundaries instead (it works for minutes, mostly waiting on a model).
Its last stage stays open, and the worker marks the job done in that same transaction."""
from collections.abc import Callable
from datetime import date, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import approvals, audit, compliance
from app.config import get_settings
from app.jobs.queue import Deferred, PermanentError, RetryableError
from app.models import Alert, ContentItem, ContentVersion, Job, Topic
from app.security import utcnow

HANDLERS: dict[str, Callable[[Session, Job], dict]] = {}
STAGED: set[str] = set()  # kinds whose handler commits between stages (see the module docstring)

# Channel → publisher. Filled in by later waves (blog: Wave 2, social: Wave 4).
CONNECTORS: dict[str, Callable[[Session, ContentItem], dict]] = {}


def handler(kind: str, *, staged: bool = False):
    def wrap(fn):
        HANDLERS[kind] = fn
        if staged:
            STAGED.add(kind)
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
    # The rules can change between approval and the scheduled time (a course put on hold, a new banned
    # claim). Re-check the exact approved text against today's knowledge base; never publish on a failure.
    version = db.get(ContentVersion, p["version_id"])
    failed = [c for c in compliance.run_checks(db, version.title, version.body, version.meta) if not c["ok"]]
    if failed:
        audit.record(db, "publish.refused_failed_recheck", actor="system:worker", entity_type="content",
                     entity_id=item.id, detail={"job": job.id, "failed": failed})
        db.execute(insert(Alert).values(
            kind="publish_blocked", dedupe_key=f"publish_recheck:{item.id}:{version.id}",
            message=f"“{version.title[:80]}” was not published: it no longer passes "
                    f"{', '.join(c['rule'] for c in failed)}. Edit it and approve again.")
            .on_conflict_do_nothing(index_elements=["dedupe_key"]))
        return {"outcome": "refused", "why": "fails today's compliance checks", "failed": failed}
    stale = freshness_problems(version.meta or {})
    if stale:  # time-sensitive facts: the sources the article relies on must still be there on publishing day
        audit.record(db, "publish.refused_stale_sources", actor="system:worker", entity_type="content",
                     entity_id=item.id, detail={"job": job.id, "problems": stale})
        db.execute(insert(Alert).values(
            kind="publish_blocked", dedupe_key=f"publish_fresh:{item.id}:{version.id}",
            message=f"“{version.title[:80]}” was not published: a time-sensitive source changed "
                    f"({'; '.join(stale)[:200]}). Check it, edit or regenerate, and approve again.")
            .on_conflict_do_nothing(index_elements=["dedupe_key"]))
        return {"outcome": "refused", "why": "time-sensitive source no longer available", "problems": stale}
    connector = CONNECTORS.get(item.channel)
    if connector is None:
        return {"outcome": "held", "why": f"no publisher for channel '{item.channel}' yet"}
    # Exactly at the approved time: never early; late only within the grace window, else hold for a new slot.
    if item.scheduled_for is not None:
        now = utcnow()
        if now < item.scheduled_for - timedelta(seconds=30):
            raise Deferred("Not yet: waiting for the approved publish time", item.scheduled_for)
        timely = (version.meta or {}).get("timing") == "timely"
        s = get_settings()
        grace = timedelta(hours=s.timely_grace_hours if timely else s.evergreen_grace_hours)
        if now > item.scheduled_for + grace:
            item.status = "pending"  # the approval covered a time that has passed: a person picks a new slot
            audit.record(db, "publish.missed_window", actor="system:worker", entity_type="content",
                         entity_id=item.id, detail={"job": job.id, "scheduled_for": item.scheduled_for.isoformat()})
            db.execute(insert(Alert).values(
                kind="publish_blocked", dedupe_key=f"publish_missed:{item.id}:{version.id}",
                message=f"“{version.title[:80]}” missed its publish window ({item.scheduled_for:%Y-%m-%d %H:%M} "
                        f"UTC). It is back in Approvals: pick a new slot and approve again.")
                .on_conflict_do_nothing(index_elements=["dedupe_key"]))
            return {"outcome": "held", "why": "missed the publish window"}
    result = connector(db, item)
    if result.get("applied") is False:  # e.g. an SEO conflict or a failed check that was rolled back
        audit.record(db, "publish.not_applied", actor="system:worker", entity_type="content", entity_id=item.id,
                     detail={"job": job.id, "outcome": result.get("outcome"), "why": result.get("why")})
        return result  # the item stays approved: nothing on the website is "published" by this job
    item.status = "published"
    audit.record(db, "content.published", actor="system:worker", entity_type="content", entity_id=item.id,
                 detail={"job": job.id, **result})
    return {"outcome": "published", **result}


def freshness_problems(meta: dict) -> list[str]:
    """Light publish-day freshness check, time-sensitive blog packages only: every cited source page must still
    answer (a removed release note or advisory means the article may be out of date). Evergreen packages skip it;
    course availability is re-checked for every package by the compliance re-check above."""
    if meta.get("type") != "blog_package" or meta.get("timing") != "timely":
        return []
    from urllib.parse import urlsplit

    from app import net
    out = []
    for src in meta.get("sources", []):
        url = src.get("url", "")
        if src.get("kind") == "official_statistic" or not url.startswith("https://"):
            continue
        try:
            r = net.fetch(url, allow={urlsplit(url).hostname or ""}, max_bytes=200_000)
            if r.status >= 400:
                out.append(f"{url[:80]} answered {r.status}")
        except net.FetchError as e:
            if any(code in str(e) for code in ("404", "410")):
                out.append(f"{url[:80]} is gone")
            # other network trouble is not evidence of staleness; publishing goes ahead
    return out


@handler("system.echo")
def echo(db: Session, job: Job) -> dict:
    """Health check for the worker; also used by tests."""
    if job.payload.get("fail") == "permanent":
        raise PermanentError("asked to fail")
    if job.payload.get("fail") == "retry":
        raise RuntimeError("temporary failure")
    return {"echo": job.payload.get("message", "ok")}


def _blog_connector(db: Session, item: ContentItem) -> dict:
    from app.connectors import website
    try:
        if item.kind == "blog_revision":  # an approved revision updates the live post in place
            from app.blog import learning
            result = website.revise(db, item)
            learning.apply_revision(db, item, result)
        else:
            result = website.publish(db, item)
        if result.get("verified") and result.get("url"):  # IndexNow: simulated unless enabled for production
            from app.seo import indexnow
            indexnow.enqueue(db, result["url"], result.get("content_sha256") or str(item.current_version_id),
                             "blog_revision" if item.kind == "blog_revision" else "blog_publish", item.id)
        return result
    except website.PublishError as e:
        raise RetryableError(str(e)) from e
    except website.PublishRefused as e:
        raise PermanentError(str(e)) from e


CONNECTORS["blog"] = _blog_connector


@handler("blog.generate", staged=True)
def blog_generate(db: Session, job: Job) -> dict:
    """Topic approved at Gate 1 → package at Gate 2 (or a failed topic with its report and an alert).

    Staged, so that no database transaction or row lock is held while a model works (9 Dec report §8):
    1. claim the topic: lock it, check it, mark it "drafting", commit. Portal actions refuse a drafting topic;
    2. draft: the pipeline commits before every model call (only the evidence page cache is written meanwhile);
    3. submit: everything after the last model call (the package, the topic's new status, the audit row) stays
       open, and the worker completes the job in the same transaction, so a lost lease rolls it all back.
    On an error the topic goes back to "approved" (waiting for its draft), as it did when one transaction
    rolled back; a crash leaves it "drafting", which the requeued job accepts."""
    from app import gateway
    from app.blog import pipeline
    from app.gateway.jobs import model_failure
    topic = db.get(Topic, job.payload["topic_id"], with_for_update=True)
    if topic is None or topic.status not in ("approved", "drafting"):
        return {"outcome": "skipped", "why": f"topic is {topic.status if topic else 'gone'}"}
    regen = bool(job.payload.get("regenerate"))
    if topic.item_id and not regen:
        topic.status = "drafted"  # never leave a topic waiting for a draft that will not come
        return {"outcome": "already_drafted", "item_id": topic.item_id}
    if regen and topic.item_id:
        current = db.get(ContentItem, topic.item_id)
        if current is None or current.status not in ("pending", "rejected", "withdrawn"):
            topic.status = "drafted"
            return {"outcome": "skipped", "why": f"package is {current.status if current else 'gone'}"}
    topic.status = "drafting"
    topic_id = topic.id
    db.commit()  # stage 1 done: the portal now sees "drafting", and nothing stays locked while the model works
    try:
        item = pipeline.generate(db, topic, fresh=regen, before_call=db.commit)
    except pipeline.GenerationFailed as e:
        db.refresh(topic, with_for_update=True)
        pipeline.fail_topic(db, topic, str(e), e.report)
        return {"outcome": "failed", "why": str(e)}
    except Exception as e:
        db.rollback()
        back = db.get(Topic, topic_id, with_for_update=True)
        if back is not None and back.status == "drafting":
            back.status = "approved"
        db.commit()
        if isinstance(e, (gateway.SpendCapReached, gateway.ModelError)):
            raise model_failure(e) from e
        raise
    finally:
        gateway.release_models()  # the job is over: give the memory back (one model resident only while working)
    db.refresh(topic, with_for_update=True)  # item before topic: the order the portal locks them in
    if topic.status != "drafting":  # another run of this topic (a requeued lease) finished first
        why = f"topic became {topic.status} while drafting"
        db.rollback()
        return {"outcome": "skipped", "why": why}
    topic.status, topic.item_id = "drafted", item.id
    audit.record(db, "blog.package_submitted", actor="agent:blog", entity_type="content", entity_id=item.id,
                 detail={"topic": topic.id})
    return {"outcome": "submitted", "item_id": item.id}


@handler("blog.revise", staged=True)
def blog_revise(db: Session, job: Job) -> dict:
    """A proposed revision of a live post (learning loop). Staged like blog.generate: nothing is locked while the
    model works; the revision item and the job completion commit together. The live post is untouched until the
    revision passes Gate 2."""
    from app import gateway
    from app.blog import learning, pipeline, revise
    from app.gateway.jobs import model_failure
    item_id = job.payload["item_id"]
    item = db.get(ContentItem, item_id)
    if item is None or item.status != "published" or item.kind != "blog_post":
        return {"outcome": "skipped", "why": "post is not published"}
    if any(r.status in ("pending", "approved") for r in learning.revisions_of(db, item_id)):
        return {"outcome": "skipped", "why": "a revision is already waiting"}
    db.commit()
    try:
        rev = revise.create(db, item, job.payload["cause"], job.payload.get("queries") or [], before_call=db.commit)
    except (revise.RevisionFailed, pipeline.GenerationFailed) as e:
        db.rollback()
        db.execute(insert(Alert).values(
            kind="blog_revision_failed", dedupe_key=f"blog_revision_failed:{item_id}:{job.id}",
            message=f"The agent could not draft a revision of post #{item_id} ({job.payload['cause']}): "
                    f"{str(e)[:200]}. The live post is unchanged.")
            .on_conflict_do_nothing(index_elements=["dedupe_key"]))
        audit.record(db, "blog.revision_failed", actor="agent:blog", entity_type="content", entity_id=item_id,
                     detail={"cause": job.payload["cause"], "why": str(e)[:300],
                             "report": getattr(e, "report", {})})
        return {"outcome": "failed", "why": str(e)}
    except Exception as e:
        db.rollback()
        if isinstance(e, (gateway.SpendCapReached, gateway.ModelError)):
            raise model_failure(e) from e
        raise
    finally:
        gateway.release_models()
    db.refresh(item, with_for_update=True)
    if item.status != "published":  # unpublished while the revision was drafted
        db.rollback()
        return {"outcome": "skipped", "why": "post was unpublished meanwhile"}
    audit.record(db, "blog.revision_submitted", actor="agent:blog", entity_type="content", entity_id=rev.id,
                 detail={"revision_of": item_id, "cause": job.payload["cause"]})
    return {"outcome": "submitted", "item_id": rev.id, "revision_of": item_id}


@handler("blog.weekly_review")
def blog_weekly_review(db: Session, job: Job) -> dict:
    """Wednesday: how published posts did, why, the lessons proposed, and up to two revisions (learning.py)."""
    from app.blog import learning
    return learning.weekly(db)


@handler("research.weekly")
def research_weekly(db: Session, job: Job) -> dict:
    """Run every research collector, then propose the week's topics for Gate 1."""
    from app import gateway
    from app.research.collectors import run_collectors
    from app.research.topics import propose_batch
    runs = run_collectors(db)
    try:
        topics = propose_batch(db, limit=int(job.payload.get("propose", 6)))
    finally:
        gateway.release_models()
    return {"collectors": {r.source: r.status for r in runs}, "topics": [t.id for t in topics]}


@handler("blog.weekly_plan")
def blog_weekly_plan(db: Session, job: Job) -> dict:
    """Weekly: research collectors, then next week's topics for its free slots (one Gate 1 batch)."""
    from app import gateway
    from app.blog import plan
    from app.research.collectors import run_collectors
    runs = run_collectors(db)
    try:
        start = date.fromisoformat(job.payload["week"]) if job.payload.get("week") else None
        out = plan.plan_week(db, start=start)
    finally:
        gateway.release_models()
    return {"collectors": {r.source: r.status for r in runs}, **out}


@handler("blog.trend_check")
def blog_trend_check(db: Session, job: Job) -> dict:
    """Mid-week: release notes and advisories only; at most one extra time-sensitive topic for Gate 1."""
    from app import gateway
    from app.blog import plan
    from app.research.collectors import run_collectors
    runs = run_collectors(db, ["rss"])
    try:
        out = plan.trend_check(db)
    finally:
        gateway.release_models()
    return {"collectors": {r.source: r.status for r in runs}, **out}


@handler("blog.performance")
def blog_performance(db: Session, job: Job) -> dict:
    """Weekly: per-URL US search and engagement data for published posts, index checks, refresh tickets."""
    from app.blog import performance
    out = performance.collect(db)
    out["refresh_tickets"] = performance.decay(db)
    return out


@handler("content.unpublish")
def unpublish(db: Session, job: Job) -> dict:
    from app.connectors import website
    item = db.get(ContentItem, job.payload["item_id"], with_for_update=True)
    if item is None or item.status != "published":
        return {"outcome": "skipped", "why": "not published"}
    try:
        result = website.unpublish(db, item)
    except website.PublishError as e:
        raise RetryableError(str(e)) from e
    except website.PublishRefused as e:
        raise PermanentError(str(e)) from e
    item.status = "withdrawn"
    audit.record(db, "content.unpublished", actor="system:worker", entity_type="content", entity_id=item.id,
                 detail={"job": job.id, **result, "by": job.payload.get("by")})
    return {"outcome": "unpublished", **result}


def _register_optional():
    # Imported here to keep optional integrations out of the import path of tests that don't need them.
    from app.baseline import capture  # noqa: F401
    from app.gateway import jobs as gateway_jobs  # noqa: F401
    from app.seo import jobs as seo_jobs  # noqa: F401


_register_optional()
