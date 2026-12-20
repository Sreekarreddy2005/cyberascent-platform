"""IndexNow for changed URLs (Bing, Yandex, Naver, Seznam, Yep; Google does not use IndexNow and is not sent
anything: Search Console sitemaps and URL Inspection cover Google). Submission never guarantees indexing.

A URL is queued only after a change was applied AND verified (SEO execution) or an article was published and
verified. Same URL + same change (fingerprint) is queued once. `process()` sends the queue in one batch per run,
within a daily limit, retrying 429/5xx with backoff (3 attempts).

Real submission needs all of: CA_INDEXNOW_ENABLED=true, CA_ENV=production, CA_INDEXNOW_KEY, and the key file live at
https://www.cyberascent.com/<key>.txt (a website change, so it waits for the client's approval and the deploy).
Otherwise every queued URL is recorded as `simulated` with the reason, and nothing is sent.
"""
import json
import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import audit, net
from app.config import get_settings
from app.models import IndexNowSubmission
from app.security import utcnow
from app.seo.crawl import site_root

ENDPOINT_HOST = "api.indexnow.org"
HOST = "www.cyberascent.com"
MAX_ATTEMPTS = 3


class NotEnabled(Exception):
    pass


def status(fetcher=None) -> dict:
    key = get_settings().indexnow_key
    if not key:
        return {"enabled": False, "why": "No IndexNow key configured (CA_INDEXNOW_KEY)."}
    if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        return {"enabled": False, "why": "The IndexNow key has an invalid format."}
    url = f"{site_root()}/{key}.txt"
    try:
        got = (fetcher or (lambda u: net.fetch(u, allow={HOST}, accept=("text/",))))(url)
        ok = got.status == 200 and got.text().strip() == key
    except net.FetchError as e:
        return {"enabled": False, "why": f"Key file not reachable: {str(e)[:120]}"}
    return {"enabled": ok, "why": None if ok else f"Key file {url} is missing or does not match."}


def mode(fetcher=None) -> tuple[bool, str]:
    """(send for real?, why not). Cheap checks first: no network call unless everything else is in place."""
    s = get_settings()
    if not s.indexnow_enabled:
        return False, "IndexNow is off (CA_INDEXNOW_ENABLED=false); recorded as simulated."
    if s.env != "production":
        return False, f"Not production (CA_ENV={s.env}); recorded as simulated."
    st = status(fetcher)
    return (True, "") if st["enabled"] else (False, f"{st['why']} Recorded as simulated.")


def enqueue(db: Session, url: str, fingerprint: str, reason: str, source_id: int | None = None) -> bool:
    """Queue one verified URL. False when the same URL and change were queued before (never sent twice)."""
    if not url.startswith(f"https://{HOST}/"):
        return False
    new_id = db.execute(insert(IndexNowSubmission).values(
        url=url, fingerprint=fingerprint[:64], reason=reason[:64], source_id=source_id, status="queued",
        next_try_at=utcnow()).on_conflict_do_nothing(constraint="uq_indexnow_url_fingerprint")
        .returning(IndexNowSubmission.id)).scalar()
    return new_id is not None


def process(db: Session, *, fetcher=None, poster=None) -> dict:
    """Send (or simulate) due submissions. Safe to run any time; one POST per run."""
    s = get_settings()
    now = utcnow()
    due = db.scalars(select(IndexNowSubmission).where(IndexNowSubmission.status == "queued",
                                                      IndexNowSubmission.next_try_at <= now)
                     .order_by(IndexNowSubmission.id).limit(1000)).all()
    if not due:
        return {"due": 0}
    real, why = mode(fetcher)
    if not real:
        for d in due:
            d.status, d.simulated, d.note, d.sent_at = "simulated", True, why, now
        audit.record(db, "seo.indexnow_simulated", actor="agent:seo", detail={"urls": len(due), "why": why})
        return {"due": len(due), "simulated": len(due), "why": why}
    day = now - timedelta(days=1)
    sent_today = db.scalar(select(func.count()).select_from(IndexNowSubmission).where(
        IndexNowSubmission.status == "sent", IndexNowSubmission.sent_at >= day)) or 0
    room = max(0, s.indexnow_daily_limit - sent_today)
    batch, later = due[:room], due[room:]
    for d in later:
        d.next_try_at = now + timedelta(hours=6)
    if not batch:
        return {"due": len(due), "deferred": len(later), "why": "daily limit"}
    code = _post([d.url for d in batch], poster)
    for d in batch:
        d.attempts += 1
        d.response_code = code
        if code in (200, 202):
            d.status, d.sent_at, d.note = "sent", now, None
        elif code in (429, 500, 502, 503, 0) and d.attempts < MAX_ATTEMPTS:
            d.next_try_at, d.note = now + timedelta(hours=2 ** d.attempts), f"retry after HTTP {code}"
        else:
            d.status, d.note = "failed", f"HTTP {code}"
    audit.record(db, "seo.indexnow_sent", actor="agent:seo", detail={"urls": len(batch), "status": code})
    return {"due": len(due), "sent": len(batch) if code in (200, 202) else 0, "status": code, "deferred": len(later)}


def _post(urls: list[str], poster=None) -> int:
    key = get_settings().indexnow_key
    body = json.dumps({"host": HOST, "key": key, "keyLocation": f"https://{HOST}/{key}.txt", "urlList": urls})
    if poster is not None:
        return poster(body)
    import httpx
    try:
        r = httpx.post(f"https://{ENDPOINT_HOST}/indexnow", content=body,
                       headers={"Content-Type": "application/json; charset=utf-8"}, timeout=20)
    except httpx.HTTPError:
        return 0
    return r.status_code


def ping(urls: list[str], *, fetcher=None, poster=None) -> dict:
    """Direct submission (kept for the CLI); the queue above is the normal path."""
    real, why = mode(fetcher)
    if not real:
        raise NotEnabled(why)
    urls = [u for u in dict.fromkeys(urls) if u.startswith(f"https://{HOST}/")][:10000]
    if not urls:
        return {"sent": 0}
    return {"sent": len(urls), "status": _post(urls, poster)}
