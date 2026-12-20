"""Growth agent jobs. The weekly run (HLD 7.5): pull Search Console and GA4, crawl the live site read-only, audit,
rebuild the ranked recommendations, and check released tickets on the live site. Each stage commits on its own so
a firewall block or an API error in one stage leaves the others' results in place."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.jobs.handlers import CONNECTORS, handler
from app.models import Job, MetricRow

# app.seo.intel is imported inside the functions: this module is loaded while app.baseline.capture (which intel
# reads) is still initialising its handler registration.


def extra_seeds(db: Session) -> list[str]:
    """Pages people actually reach (Search Console pages, GA4 landing paths), so old course URLs and variants that
    no longer appear in links or the sitemap are still checked."""
    from app.seo import intel
    snap = intel.latest(db)
    if snap is None:
        return []
    root = get_settings().seo_site_url.rstrip("/")
    urls = {r.key for r in db.scalars(select(MetricRow).where(MetricRow.snapshot_id == snap.id,
                                                              MetricRow.grain.in_(("page_all", "page_us"))))}
    for r in db.scalars(select(MetricRow).where(MetricRow.snapshot_id == snap.id, MetricRow.grain == "ga_landing")):
        path = r.key.split("\t", 1)[0].split("?", 1)[0]
        if path.startswith("/") and r.values.get("sessions", 0) >= 2:
            urls.add(root + path)
    return sorted(u for u in urls if u.startswith(root + "/"))[:300]


def weekly(db: Session, *, collect_kwargs: dict | None = None, crawl_kwargs: dict | None = None,
           commit=None) -> dict:
    from app.seo import audit as seo_audit
    from app.seo import crawl, geo, intel, opportunities, tickets
    commit = commit or db.commit
    s = get_settings()
    out: dict = {}
    try:
        out["collect"] = intel.collect(db, **(collect_kwargs or {}))
    except Exception as e:  # noqa: BLE001 — search data is one input; the crawl and audit still run
        db.rollback()
        out["collect"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        audit.record(db, "seo.collect_failed", actor="agent:seo", detail=out["collect"])
    commit()
    kw = {"max_pages": s.seo_max_pages, "delay": s.seo_crawl_delay, "extra_urls": extra_seeds(db), "commit": commit,
          **(crawl_kwargs or {})}
    run = crawl.crawl(db, **kw)
    out["crawl"] = {"id": run.id, "pages": run.pages, "status": run.status, "note": run.note}
    commit()
    out["audit"] = seo_audit.run(db, run.id)
    commit()
    geo.load_questions(db)
    out["opportunities"] = opportunities.generate(db)
    commit()
    out["verify"] = tickets.verify(db, fetcher=(crawl_kwargs or {}).get("fetcher"),
                                   sleep=(crawl_kwargs or {}).get("sleep"))
    audit.record(db, "seo.weekly", actor="agent:seo", detail={k: v for k, v in out.items() if k != "verify"})
    return out


@handler("seo.weekly", staged=True)
def seo_weekly(db: Session, job: Job) -> dict:
    return weekly(db)


@handler("seo.collect")
def seo_collect(db: Session, job: Job) -> dict:
    from app.seo import intel
    return intel.collect(db)


@handler("seo.audit", staged=True)
def seo_audit_job(db: Session, job: Job) -> dict:
    """Crawl + audit + recommendations, without the Google pulls (the 'Run audit now' button)."""
    from app.seo import audit as seo_audit
    from app.seo import crawl, opportunities
    s = get_settings()
    run = crawl.crawl(db, max_pages=s.seo_max_pages, delay=s.seo_crawl_delay, extra_urls=extra_seeds(db),
                      commit=db.commit)
    db.commit()
    result = seo_audit.run(db, run.id)
    db.commit()
    return {"crawl": run.id, "pages": run.pages, "note": run.note, "audit": result,
            "opportunities": opportunities.generate(db)}


@handler("seo.opportunities")
def seo_opportunities(db: Session, job: Job) -> dict:
    from app.seo import opportunities
    return opportunities.generate(db)


@handler("seo.verify", staged=True)
def seo_verify(db: Session, job: Job) -> dict:
    from app.seo import tickets
    return tickets.verify(db)


def _seo_connector(db: Session, item) -> dict:
    from app.connectors.website import PublishError, PublishRefused
    from app.jobs.queue import PermanentError, RetryableError
    from app.seo import execute
    try:
        return execute.run(db, item)
    except PublishError as e:  # website unreachable or busy: retried; change references make retries safe
        raise RetryableError(str(e)) from e
    except PublishRefused as e:
        raise PermanentError(str(e)) from e


@handler("seo.site_intel", staged=True)
def seo_site_intel(db: Session, job: Job) -> dict:
    """Weekly, after the crawl: Bing site data, PageSpeed (cached, incremental), discoverability. Each stage commits
    on its own, so one source failing leaves the others' results."""
    from app.seo import bing, discovery, pagespeed
    out: dict = {}
    for name, fn in (("bing", lambda: bing.collect(db, urls=pagespeed.priority_urls(db, limit=30))),
                     ("pagespeed", lambda: pagespeed.collect(db)), ("discovery", lambda: discovery.assess(db))):
        try:
            out[name] = fn()
            db.commit()
        except Exception as e:  # noqa: BLE001 — one source failing must not stop the others
            db.rollback()
            out[name] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    audit.record(db, "seo.site_intel", actor="agent:seo", detail=out)
    return out


@handler("seo.indexnow")
def seo_indexnow(db: Session, job: Job) -> dict:
    from app.seo import indexnow
    return indexnow.process(db)


@handler("seo.measure")
def seo_measure(db: Session, job: Job) -> dict:
    from app.seo import monitor
    return monitor.measure(db)


CONNECTORS["seo"] = _seo_connector
