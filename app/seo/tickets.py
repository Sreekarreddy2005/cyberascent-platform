"""SEO tickets (HLD SEO-10, plan Wave 3 "change application engine"): a recommendation's exact change goes through
the existing approval workflow and, once approved, is applied automatically where the website supports it.

Lifecycle, reusing the approvals module and the publish job:
  recommendation → ticket (ContentItem module=seo, kind=seo_ticket, channel=seo; immutable versions, compliance;
  each change carries the site's current value and how it will be applied: `exec` or `manual`)
  → marketing owner approves the exact version (optionally for a scheduled time) → content.publish
  → CONNECTORS["seo"] = execute.run(): supported changes through the website's signed SEO API (compare-and-swap,
    verified on the rendered page, rolled back automatically on failure); the rest released to the developer
  → seo.verify reads the live page for released changes (and for automatic ones once they run on the live site)
  → rollback = a reverse ticket, approved the same way and applied the same way.

Deviation from HLD 7.5 ("nothing is applied to the website automatically"), decided 21 Dec 2026: routine field
changes are applied by the agent after approval; manual application is kept for unsupported or high-risk changes.
Production execution stays off until the client's written approval (CA_ALLOW_LIVE_SEO_EXECUTION).

Safety controls: change freeze switch, daily ticket limit, blast radius (URLs per ticket), allowed fields only (here
and on the website), and a "before" check so a page someone else changed is never overwritten.
"""
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from html import unescape
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import approvals, audit, net
from app.config import get_settings
from app.jobs.queue import Deferred, PermanentError
from app.models import (
    Alert,
    ContentItem,
    ContentVersion,
    PlatformSetting,
    SeoChange,
    SeoFinding,
    SeoRecommendation,
)
from app.security import utcnow
from app.seo import crawl
from app.seo.opportunities import ALLOWED_FIELDS

FREEZE_KEY = "seo_freeze"
TEXT_FIELDS = {"title": 70, "meta_description": 170, "h1": 120}  # editable in the portal, with length caps
VERIFIABLE = {"title", "meta_description", "canonical", "h1", "robots_meta", "redirect_301",
              "jsonld_course_description", "faq_block", "internal_link", "hub_page", "task"}
FIELD_LABEL = {"title": "Title", "meta_description": "Meta description", "canonical": "Canonical", "h1": "H1",
               "robots_meta": "Robots meta", "redirect_301": "301 redirect to",
               "jsonld_course_description": "Course JSON-LD description", "faq_block": "Question block",
               "internal_link": "Add link", "hub_page": "New hub page", "sitemap": "Sitemap", "task": "Task"}


class TicketError(Exception):
    pass


# --- live page reading (replaceable in tests) -------------------------------------------------------------

def fetch_live(url: str) -> net.Fetched:
    return crawl.default_fetcher(url)


def read_live(url: str, fetcher: Callable[[str], net.Fetched] | None = None) -> dict:
    got = (fetcher or fetch_live)(url)
    out = {"status": got.status, "location": got.location}
    if got.status == 200 and got.body:
        p = crawl.parse(got.text(), url)
        course = next((e for e in p["jsonld"] if "Course" in (e.get("types") or [])), {})
        out.update(title=p["title"], meta_description=p["meta_description"], canonical=p["canonical"],
                   h1=(p["h1"] or [None])[0], robots_meta=p["robots_meta"], links=p["links"],
                   headings=p["fingerprint"].get("headings", []),
                   jsonld_course_description=course.get("description"))
    return out


def live_state(change: dict, live: dict) -> tuple[str, str | None]:
    """(state, live value) for one change: applied | not_applied | conflict."""
    field, before, after = change["field"], change.get("before"), change["after"]
    if field == "redirect_301":
        value = f"{live['status']} {live.get('location') or ''}".strip()
        if live["status"] in (301, 308) and (live.get("location") or "").rstrip("/") == after.rstrip("/"):
            return "applied", value
        return ("not_applied" if str(live["status"]) == str(before or 200) else "conflict"), value
    if field == "hub_page":
        return ("applied" if live["status"] == 200 else "not_applied"), str(live["status"])
    if live["status"] != 200:
        return "conflict", f"HTTP {live['status']}"
    if field == "faq_block":
        first_q = re.search(r"<h3>(.*?)</h3>", after)
        q = unescape(first_q.group(1)) if first_q else ""
        return ("applied" if q and q in live.get("headings", []) else "not_applied"), None
    if field == "internal_link":
        target = after.split(" | ", 1)[0].rstrip("/")
        present = any(x.rstrip("/") == target for x in live.get("links", []))
        return ("applied" if present else "not_applied"), None
    value = live.get(field)
    norm = (lambda s: " ".join((s or "").split()))
    if norm(value) == norm(after):
        return "applied", value
    if norm(value) == norm(before):
        return "not_applied", value
    return "conflict", value


# --- tickets ----------------------------------------------------------------------------------------------

def _body(rec: SeoRecommendation, changes: list[dict]) -> str:
    """What the approver reads (and what compliance checks): the new text only. The live "before" values are kept
    in the version's meta, because they are someone else's words and may contain claims we would never write."""
    lines = [f"**What changes:** {rec.action}", "", f"**Why:** {rec.issue}", ""]
    by_url: dict[str, list[dict]] = {}
    for c in changes:
        by_url.setdefault(c.get("url") or "(site-wide)", []).append(c)
    for url, cs in by_url.items():
        lines.append(f"### {urlsplit(url).path or url if url.startswith('http') else url}")
        for c in cs:
            after = c["after"]
            if c["field"] in ("faq_block", "hub_page"):
                after = re.sub(r"<[^>]+>", " ", after)
                after = " ".join(unescape(after).split())
            elif c["field"] == "redirect_301":
                after = urlsplit(after).path or after
            elif c["field"] == "internal_link":
                target, _, anchor = after.partition(" | ")
                after = f"“{anchor}” → {urlsplit(target).path}"
            how = " — *applied automatically*" if c.get("exec") else " — *by the developer*"
            lines.append(f"- {FIELD_LABEL.get(c['field'], c['field'])}: {after}{how}")
        lines.append("")
    auto = sum(1 for c in changes if c.get("exec"))
    if auto:
        lines.append(f"**How it is applied:** {auto} change(s) automatically after approval, only if the page still "
                     "shows the value it had when this ticket was made; checked on the page and undone automatically "
                     f"if the check fails. {len(changes) - auto} by the developer.")
        lines.append("")
    lines += [f"**How we measure it:** {rec.measurement}", f"**Rollback:** {rec.rollback}",
              f"**Effort / risk:** {rec.effort} / {rec.risk}"]
    if rec.dependencies:
        lines.append(f"**Depends on:** {rec.dependencies}")
    return "\n".join(lines)


def _validate(changes: list[dict]) -> None:
    s = get_settings()
    if not changes:
        raise TicketError("This recommendation has no change to approve")
    urls = {c.get("url") for c in changes if c.get("url")}
    if len(urls) > s.seo_max_urls_per_ticket:
        raise TicketError(f"A ticket may touch at most {s.seo_max_urls_per_ticket} URLs (this one: {len(urls)})")
    for c in changes:
        if c["field"] not in ALLOWED_FIELDS:
            raise TicketError(f"Field {c['field']} may not be changed by a ticket")
        if c.get("url") and urlsplit(c["url"]).hostname != urlsplit(crawl.site_root()).hostname:
            raise TicketError("A ticket may only change pages on www.cyberascent.com")
        cap = TEXT_FIELDS.get(c["field"])
        after = c.get("after") or ""
        if cap and not (1 <= len(after) <= cap):
            raise TicketError(f"{FIELD_LABEL[c['field']]} must be 1–{cap} characters (it is {len(after)})")
        if cap and re.search(r"[<>]", after):
            raise TicketError(f"{FIELD_LABEL[c['field']]} may not contain HTML")


def _guard_guarantee(changes: list[dict]) -> None:
    from app.seo.opportunities import replaces_guarantee
    hit = [c for c in changes if replaces_guarantee(c)]
    if hit:
        raise TicketError("This change would replace text containing the course-page guarantee wording, which the "
                          "client decided stays (8 Dec). It needs the client's explicit decision first.")


def create_ticket(db: Session, rec: SeoRecommendation, user, edits: dict[int, str] | None = None) -> ContentItem:
    """Turn a recommendation into a ticket, or add a new version to its ticket (edited text → back to pending)."""
    if rec.status not in ("proposed", "ticketed"):
        raise TicketError(f"Recommendation is {rec.status}")
    changes = [dict(c) for c in (rec.proposal or {}).get("changes", [])]
    if rec.item_id:
        item = db.get(ContentItem, rec.item_id)
        if item and item.current_version:
            if item.status == "published":
                raise TicketError("This ticket was released; create a rollback or a new ticket instead")
            changes = [dict(c) for c in item.current_version.meta.get("changes", changes)]
    for i, text in (edits or {}).items():
        if not 0 <= i < len(changes) or changes[i]["field"] not in TEXT_FIELDS:
            raise TicketError("Only titles, descriptions and H1s can be edited here")
        changes[i]["after"] = " ".join(text.split())
    _validate(changes)
    _guard_guarantee(changes)
    from app.seo import execute
    changes = execute.plan(changes)
    _guard_guarantee(changes)  # `before` is now what the site shows
    meta = {"type": "seo_ticket", "rec_id": rec.id, "kind": rec.kind, "changes": changes,
            "targets": sorted({t for t in (rec.proposal or {}).get("targets", []) if isinstance(t, str)}),
            "findings": (rec.proposal or {}).get("findings", []), "risk": rec.risk, "effort": rec.effort,
            "family": rec.family, "course_ids": []}
    item = approvals.submit(db, external_ref=f"seo:rec:{rec.id}", module="seo", kind="seo_ticket", channel="seo",
                            title=f"SEO: {rec.title}"[:300], body=_body(rec, changes), meta=meta,
                            rationale=rec.issue[:2000], author="agent:seo", user=user)
    rec.status, rec.item_id, rec.decided_by, rec.updated_at = "ticketed", item.id, user.id, utcnow()
    for fid in meta["findings"]:
        f = db.get(SeoFinding, fid)
        if f is not None and f.status == "open":
            f.status, f.item_id = "ticketed", item.id
    audit.record(db, "seo.ticket_created", user=user, entity_type="content", entity_id=item.id,
                 detail={"rec": rec.id, "changes": len(changes), "version": item.current_version.version_no})
    return item


def frozen(db: Session) -> bool:
    row = db.get(PlatformSetting, FREEZE_KEY)
    return bool(row and (row.value or {}).get("on"))


def set_freeze(db: Session, on: bool, user, reason: str = "") -> None:
    row = db.get(PlatformSetting, FREEZE_KEY) or PlatformSetting(key=FREEZE_KEY)
    row.value, row.updated_by, row.updated_at = {"on": on, "reason": reason[:300]}, user.email, utcnow()
    db.merge(row)
    audit.record(db, "seo.freeze_on" if on else "seo.freeze_off", user=user, detail={"reason": reason[:300]})


def guard_release(db: Session, item: ContentItem) -> None:
    """Freeze, daily limit, allow-list and blast radius: checked before anything is applied or released."""
    now = utcnow()
    if frozen(db):
        raise Deferred("SEO changes are frozen (Growth agent → Safety). Applied when the freeze is lifted.",
                       now + timedelta(hours=1))
    s = get_settings()
    today = datetime(now.year, now.month, now.day, tzinfo=now.tzinfo)
    released_today = db.scalar(select(func.count(func.distinct(SeoChange.item_id)))
                               .where(SeoChange.released_at >= today, SeoChange.item_id != item.id)) or 0
    # An approved rollback is a recovery action: the daily volume limit never delays it (the freeze above and the
    # compare-and-swap still apply).
    is_rollback = ((item.current_version.meta or {}).get("kind") == "rollback")
    if released_today >= s.seo_release_daily_limit and not is_rollback:
        raise Deferred(f"Daily limit of {s.seo_release_daily_limit} SEO tickets reached; applied tomorrow.",
                       today + timedelta(days=1, minutes=5))
    try:
        _validate((item.current_version.meta or {}).get("changes") or [])
    except TicketError as e:
        raise PermanentError(f"Ticket refused at release: {e}") from e


def release(db: Session, item: ContentItem, *, fetcher=None) -> dict:
    """Release an approved ticket's changes to the site developer (manual path; nothing is written here)."""
    guard_release(db, item)
    v: ContentVersion = item.current_version
    meta = v.meta or {}
    changes = meta.get("changes") or []
    now = utcnow()
    # Live "before" check: if the page now shows something else, someone changed it after the ticket was made.
    conflicts, live_check, states = [], "ok", []
    cache: dict[str, dict] = {}
    for c in changes:
        url = c.get("url")
        if not url or c["field"] in ("task", "hub_page", "sitemap"):
            states.append(("released", None))
            continue
        try:
            live = cache.get(url) or cache.setdefault(url, read_live(url, fetcher))
        except net.FetchError as e:
            live_check = f"unavailable ({str(e)[:120]})"
            states.append(("released", None))
            continue
        state, value = live_state(c, live)
        if state == "conflict":
            conflicts.append({"url": url, "field": c["field"], "expected": c.get("before"), "live": value})
        states.append(("applied" if state == "applied" else "released", value))
    if conflicts:
        # The job's transaction rolls back with the error, so the alert and audit row commit on their own.
        from app.db import SessionLocal
        with SessionLocal() as side, side.begin():
            side.execute(insert(Alert).values(
                kind="seo_conflict", dedupe_key=f"seo_conflict:{item.id}:{v.id}",
                message=f"SEO ticket #{item.id} was not released: the live page changed since the ticket was made "
                        f"({conflicts[0]['url']} {conflicts[0]['field']}). Re-run the audit and review the ticket.")
                .on_conflict_do_nothing(index_elements=["dedupe_key"]))
            audit.record(side, "seo.release_conflict", actor="agent:seo", entity_type="content", entity_id=item.id,
                         detail={"conflicts": conflicts[:5]})
        raise PermanentError(f"Live page changed since the ticket was made: {conflicts[:3]}")
    for c, (state, value) in zip(changes, states, strict=True):
        db.execute(insert(SeoChange).values(
            item_id=item.id, version_id=v.id, target_url=c.get("url") or "(site-wide)", field=c["field"],
            before=c.get("before"), after=c["after"], state=state, live_value=value,
            checked_at=now if value is not None else None, released_at=now)
            .on_conflict_do_nothing(index_elements=["version_id", "target_url", "field"]))
    db.execute(insert(Alert).values(
        kind="seo_release", dedupe_key=f"seo_release:{item.id}:{v.id}",
        message=f"SEO ticket #{item.id} “{v.title[5:85]}” approved and released to the site developer "
                f"({len(changes)} change(s)). Export: /seo/tickets/{item.id}/export.md")
        .on_conflict_do_nothing(index_elements=["dedupe_key"]))
    rec = db.get(SeoRecommendation, meta.get("rec_id")) if meta.get("rec_id") else None
    if rec is not None and rec.status == "ticketed":
        rec.updated_at = now
    return {"released": len(changes), "already_live": sum(1 for s_, _ in states if s_ == "applied"),
            "live_check": live_check}


def verify(db: Session, *, fetcher=None, sleep: Callable[[float], None] | None = None, max_urls: int = 60) -> dict:
    """Read the live page for every released change and record what it shows. Safe to run any time."""
    import time
    sleep = sleep or time.sleep
    from app.connectors.website import is_live_target
    q = (select(SeoChange).where(SeoChange.state.in_(("released", "not_applied", "applied", "verified")))
         .where(SeoChange.released_at > utcnow() - timedelta(days=60)))
    if not is_live_target():  # automatic changes ran on the test bench: the live site will not show them
        q = q.where(SeoChange.method == "manual")
    rows = db.scalars(q).all()
    cache: dict[str, dict | None] = {}
    counts = {"applied": 0, "not_applied": 0, "conflict": 0, "unchecked": 0}
    now = utcnow()
    for ch in rows:
        if ch.field == "task":
            item = db.get(ContentItem, ch.item_id)
            fids = (item.current_version.meta or {}).get("findings", []) if item and item.current_version else []
            open_ = db.scalar(select(func.count()).select_from(SeoFinding).where(
                SeoFinding.id.in_(fids or [0]), SeoFinding.status.in_(("open", "ticketed")))) or 0
            ch.state = "applied" if fids and not open_ else "released"
            ch.checked_at = now
            counts["applied" if ch.state == "applied" else "unchecked"] += 1
            continue
        if ch.target_url not in cache:
            if len(cache) >= max_urls:
                counts["unchecked"] += 1
                continue
            if cache:
                sleep(get_settings().seo_crawl_delay)
            try:
                cache[ch.target_url] = read_live(ch.target_url, fetcher)
            except net.FetchError:
                cache[ch.target_url] = None
        live = cache[ch.target_url]
        if live is None:
            counts["unchecked"] += 1
            continue
        state, value = live_state({"field": ch.field, "before": ch.before, "after": ch.after}, live)
        if ch.method == "api" and state == "applied":
            state = "verified"  # still showing what we applied
        if state != ch.state:
            audit.record(db, "seo.change_" + state, actor="agent:seo", entity_type="content", entity_id=ch.item_id,
                         detail={"url": ch.target_url, "field": ch.field, "from": ch.state})
        if state == "conflict":
            db.execute(insert(Alert).values(
                kind="seo_conflict", dedupe_key=f"seo_verify_conflict:{ch.id}",
                message=f"{ch.target_url}: the live {FIELD_LABEL.get(ch.field, ch.field).lower()} is neither the "
                        "approved text nor the old one. Someone else changed it; review the ticket.")
                .on_conflict_do_nothing(index_elements=["dedupe_key"]))
        ch.state, ch.live_value, ch.checked_at = state, (value or "")[:2000] or None, now
        counts[state] += 1
    _mark_rollbacks(db)
    db.flush()
    return counts


def _mark_rollbacks(db: Session) -> None:
    for ch in db.scalars(select(SeoChange).where(SeoChange.state == "applied")):
        item = db.get(ContentItem, ch.item_id)
        orig = (item.current_version.meta or {}).get("rollback_of") if item and item.current_version else None
        if orig:
            for o in db.scalars(select(SeoChange).where(SeoChange.item_id == orig, SeoChange.field == ch.field,
                                                        SeoChange.target_url == ch.target_url)):
                o.state = "rolled_back"


def create_rollback(db: Session, item: ContentItem, user) -> ContentItem:
    """A reverse ticket for a released one: the previous values become the new ones. Approved like any ticket."""
    if item.module != "seo" or item.status != "published":
        raise TicketError("Only a released SEO ticket can be rolled back")
    from app.seo import execute
    meta = item.current_version.meta or {}
    rev = execute.reverse_changes(db, item)
    reversed_auto = {(c.get("url"), c["field"]) for c in rev}
    for c in meta.get("changes", []):
        if c.get("exec") or (c.get("url"), c["field"]) in reversed_auto:
            continue
        if c["field"] in ("task",):
            rev.append({**c, "after": f"Revert: {c['after']}"[:2000], "before": None})
        elif c["field"] in TEXT_FIELDS or c["field"] in ("canonical", "robots_meta", "jsonld_course_description"):
            if c.get("before"):
                rev.append({"url": c["url"], "field": c["field"], "before": c["after"], "after": c["before"]})
        else:
            rev.append({"url": c.get("url"), "field": "task", "before": None,
                        "after": f"Remove: {FIELD_LABEL.get(c['field'], c['field'])} on {c.get('url')}"})
    if not rev:
        raise TicketError("Nothing to roll back")
    for c in rev:
        if c["field"] in TEXT_FIELDS and len(c["after"]) > TEXT_FIELDS[c["field"]]:
            c["after"] = c["after"][:TEXT_FIELDS[c["field"]]]  # the old value was over the cap; restore its start
    body = "\n".join([f"**Rollback of ticket #{item.id}** “{item.current_version.title[5:]}”.", ""] +
                     [f"- {urlsplit(c['url']).path if c.get('url') else ''} "
                      f"{FIELD_LABEL.get(c['field'], c['field'])}: restore the previous value"
                      + (" — *applied automatically, only if the page still shows our change*" if c.get("exec")
                         else " — *by the developer*") for c in rev])
    new = approvals.submit(db, external_ref=f"seo:rollback:{item.id}", module="seo", kind="seo_ticket",
                           channel="seo", title=f"SEO: Roll back ticket #{item.id}", body=body,
                           meta={"type": "seo_ticket", "kind": "rollback", "rollback_of": item.id, "changes": rev,
                                 "targets": meta.get("targets", []), "course_ids": [], "risk": "low",
                                 "effort": "S"},
                           rationale=f"Restores the values from before ticket #{item.id}.", author="agent:seo",
                           user=user)
    audit.record(db, "seo.rollback_created", user=user, entity_type="content", entity_id=new.id,
                 detail={"rollback_of": item.id})
    return new


# --- developer export -------------------------------------------------------------------------------------

def export(db: Session, item: ContentItem) -> dict:
    v = item.current_version
    meta = v.meta or {}
    rows = {(c.target_url, c.field): c for c in db.scalars(select(SeoChange).where(SeoChange.item_id == item.id))}

    def record(c):
        r = rows.get((c.get("url") or "(site-wide)", c["field"]))
        if r is None:
            return {"state": None}
        return {"state": r.state, "method": r.method, "error": r.error, "live_value": r.live_value,
                "applied_at": r.applied_at.isoformat() if r.applied_at else None,
                "verified_at": r.verified_at.isoformat() if r.verified_at else None,
                "baseline": r.baseline, "outcome": r.outcome, "site_ref": r.site_ref, "change_id": r.id}
    return {"ticket": item.id, "version": v.version_no, "content_hash": v.content_hash, "status": item.status,
            "title": v.title, "kind": meta.get("kind"), "risk": meta.get("risk"),
            "changes": [{**c, **record(c)} for c in meta.get("changes", [])],
            "how_to_apply": HOW_TO_APPLY, "rollback_of": meta.get("rollback_of")}


HOW_TO_APPLY = {
    "title": "Where the live site sets the page <title> (course pages: the course's SEO title in the admin, or the "
             "controller that renders it). Re-take the live file before editing: the live site has changed since "
             "our 2 Dec snapshot.",
    "meta_description": "Same place as the title: <meta name=\"description\">.",
    "redirect_301": "A RewriteRule in .htaccess (R=301,L) or a CodeIgniter route that redirects.",
    "faq_block": "Append the HTML block to the course page body, after the existing content. Remove nothing.",
    "internal_link": "Add a sentence with the link on the source page, in a relevant paragraph.",
    "hub_page": "New route and view; link it from the member course pages and the sitemap.",
    "task": "Follow the task text; the next weekly crawl verifies it.",
}


def export_markdown(data: dict) -> str:
    out = [f"# SEO ticket #{data['ticket']} (version {data['version']})", "", data["title"], "",
           f"Approved content hash: `{data['content_hash']}`", ""]
    for c in data["changes"]:
        out.append(f"## {c.get('url') or 'Site-wide'} — {FIELD_LABEL.get(c['field'], c['field'])}")
        if c.get("before") is not None:
            out += ["Before:", "```", str(c["before"]), "```"]
        how = ("Applied automatically by the platform (signed SEO API); nothing to do." if c.get("exec") else
               HOW_TO_APPLY.get(c["field"], HOW_TO_APPLY["task"]) + (f" (Why manual: {c['manual']})" if c.get("manual")
                                                                     else ""))
        out += ["After:", "```", str(c["after"]), "```", f"State: {c.get('state') or 'not released'}",
                f"How: {how}", ""]
    return "\n".join(out)
