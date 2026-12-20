"""Portal pages for Wave 3: the growth agent (recommendations, tickets, safety), site health, and the reporting views
of LLD supplement §6 (Search & AI visibility, Course demand, Lead & conversion funnel, Content performance, Webinar &
follow-up; the Executive summary is /overview). Same shell, sign-in, roles, CSRF and approvals as the rest."""
import json
from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from sqlalchemy import func, select

from app import audit
from app.config import get_settings, secure_cookies
from app.jobs import queue
from app.models import (
    AuditLog,
    ContentItem,
    GeoQuestion,
    Job,
    MetricRow,
    SeoChange,
    SeoCrawl,
    SeoFinding,
    SeoRecommendation,
)
from app.security import utcnow
from app.web.auth import Ctx, check_csrf, require
from app.web.main import _back, _json_default, render

router = APIRouter()

KIND_LABELS = {"metadata": "Title & description", "redirect": "Redirect dead URL", "consolidate": "Merge duplicate URLs", "technical": "Technical fix",
               "content_gap": "New article", "internal_link": "Internal links", "hub": "Hub page",
               "aeo": "Answer-first block", "conversion": "Conversion", "authority": "Authority"}
BUCKET_LABELS = {"critical": "Critical fixes", "quick_win": "Quick wins", "growth": "Growth",
                 "authority": "Authority building", "long_term": "Long-term", "experimental": "Experimental",
                 "low_value": "Low value / not now"}
STATE_LABELS = {"released": "With the developer", "applied": "Applied, not yet verified", "verified": "Applied and verified",
                "not_applied": "Not applied yet", "conflict": "Conflict: nothing overwritten", "failed": "Failed",
                "rolled_back": "Rolled back"}
STATE_TONE = {"verified": "ok", "applied": "ok", "conflict": "bad", "failed": "bad", "rolled_back": "warn"}


def ticket_stage(item, changes: dict, job) -> tuple[str, str]:
    """One plain status per ticket: never "applied" unless the website change happened and was verified."""
    if item.status == "pending":
        return "Waiting for approval", ""
    if item.status == "rejected":
        return "Rejected", "warn"
    if changes.get("conflict"):
        return "Conflict: the page changed, nothing overwritten", "bad"
    if changes.get("failed") or (changes.get("rolled_back") and not changes.get("verified")):
        return "Failed check, rolled back automatically" if changes.get("rolled_back") else "Failed", "bad"
    if item.status == "approved":
        if job is not None and job.status in ("queued", "running"):
            return ("Approved, scheduled" if job.run_after and job.run_after > utcnow() else "Approved, applying"), ""
        return "Approved", ""
    if changes.get("verified") and changes.get("released"):
        return "Applied and verified; part with the developer", "ok"
    if changes.get("verified"):
        return "Applied and verified", "ok"
    if changes.get("released"):
        return "With the developer", ""
    return item.status.capitalize(), ""


def _jsonable(v):
    return json.loads(json.dumps(v, default=_json_default))


def _seo_items(ctx: Ctx, limit: int = 40) -> list[ContentItem]:
    return ctx.db.scalars(select(ContentItem).where(ContentItem.module == "seo")
                          .order_by(ContentItem.updated_at.desc()).limit(limit)).all()


# --- Growth agent -----------------------------------------------------------------------------------------

@router.get("/growth", response_class=HTMLResponse)
def growth(request: Request, bucket: str = "", kind: str = "", family: str = "",
           ctx: Ctx = Depends(require("seo.view"))):
    from app.seo import families, opportunities, tickets
    bucket = bucket if bucket in BUCKET_LABELS else ""
    kind = kind if kind in KIND_LABELS else ""
    family = family if family in families.BY_ID else ""
    recs = opportunities.ranked(ctx.db, kind=kind or None, bucket_=bucket or None, family=family or None)
    all_open = opportunities.ranked(ctx.db)
    by_bucket = defaultdict(int)
    for r in all_open:
        by_bucket[r.bucket] += 1
    items = _seo_items(ctx)
    changes = defaultdict(lambda: defaultdict(int))
    for ch in ctx.db.scalars(select(SeoChange).where(SeoChange.item_id.in_([i.id for i in items] or [0]))):
        changes[ch.item_id][ch.state] += 1
    pub_jobs = {}
    for j in ctx.db.scalars(select(Job).where(Job.kind == "content.publish").order_by(Job.id)):
        if j.payload.get("item_id") in {i.id for i in items}:
            pub_jobs[j.payload["item_id"]] = j
    stages = {i.id: ticket_stage(i, changes[i.id], pub_jobs.get(i.id)) for i in items}
    from app.models import IndexNowSubmission, SeoReport
    submissions = ctx.db.scalars(select(IndexNowSubmission).order_by(IndexNowSubmission.id.desc()).limit(15)).all()
    measured = ctx.db.scalars(select(SeoChange).where(SeoChange.outcome.is_not(None))
                              .order_by(SeoChange.verified_at.desc()).limit(10)).all()
    bing_rep = ctx.db.scalar(select(SeoReport).where(SeoReport.kind == "bing_site").order_by(SeoReport.id.desc())
                             .limit(1))
    last_crawl = ctx.db.scalar(select(SeoCrawl).order_by(SeoCrawl.id.desc()).limit(1))
    last_job = ctx.db.scalar(select(Job).where(Job.kind.in_(("seo.weekly", "seo.audit")))
                             .order_by(Job.id.desc()).limit(1))
    findings = dict(ctx.db.execute(select(SeoFinding.severity, func.count()).where(
        SeoFinding.status.in_(("open", "ticketed"))).group_by(SeoFinding.severity)).all())
    return render(ctx, request, "growth.html", "growth", recs=recs, backlog=opportunities.backlog_30_days(ctx.db),
                  by_bucket=by_bucket, bucket=bucket, kind=kind, family=family, families=families.FAMILIES,
                  items=items, changes=changes, frozen=tickets.frozen(ctx.db), last_crawl=last_crawl,
                  last_job=last_job, findings=findings, KIND_LABELS=KIND_LABELS, BUCKET_LABELS=BUCKET_LABELS,
                  config=get_settings(), stages=stages, submissions=submissions, measured=measured, STATE_LABELS=STATE_LABELS,
                  bing=bing_rep.data if bing_rep else None, bing_at=bing_rep.created_at if bing_rep else None,
                  decided=ctx.db.scalar(select(func.count(SeoRecommendation.id)).where(
                      SeoRecommendation.status != "proposed")) or 0)


@router.get("/growth/rec/{rec_id}", response_class=HTMLResponse)
def growth_rec(rec_id: int, request: Request, ctx: Ctx = Depends(require("seo.view"))):
    from app.seo import families
    rec = ctx.db.get(SeoRecommendation, rec_id)
    if rec is None:
        return _back(request, "/growth", "Recommendation not found", "error")
    item = ctx.db.get(ContentItem, rec.item_id) if rec.item_id else None
    return render(ctx, request, "growth_rec.html", "growth", rec=rec, item=item, KIND_LABELS=KIND_LABELS,
                  BUCKET_LABELS=BUCKET_LABELS, family=families.BY_ID.get(rec.family or ""))


@router.post("/growth/rec/{rec_id}/ticket")
async def growth_ticket(rec_id: int, request: Request, ctx: Ctx = Depends(require("seo.manage"))):
    from app.seo import tickets
    form = await request.form()
    check_csrf(ctx, str(form.get("csrf", "")))
    rec = ctx.db.get(SeoRecommendation, rec_id)
    if rec is None:
        return _back(request, "/growth", "Recommendation not found", "error")
    edits = {}
    for k, v in form.items():
        if k.startswith("after_") and k[6:].isdigit():
            edits[int(k[6:])] = str(v)
    try:
        with ctx.db.begin_nested():
            item = tickets.create_ticket(ctx.db, rec, ctx.user, edits)
    except tickets.TicketError as e:
        return _back(request, f"/growth/rec/{rec_id}", str(e), "error")
    v = item.current_version
    msg = "Ticket ready for approval." if v.checks_passed else "Ticket saved, but a check fails: edit it first."
    resp = RedirectResponse(f"/growth/ticket/{item.id}", status_code=303)
    resp.set_cookie("ca_flash", json.dumps({"m": msg, "k": "ok" if v.checks_passed else "error"}), max_age=30,
                    httponly=True, samesite="lax", secure=secure_cookies())
    return resp


@router.post("/growth/rec/{rec_id}/dismiss")
def growth_dismiss(rec_id: int, request: Request, reason: str = Form(""), csrf: str = Form(""),
                   ctx: Ctx = Depends(require("seo.manage"))):
    from app.seo import opportunities
    check_csrf(ctx, csrf)
    rec = ctx.db.get(SeoRecommendation, rec_id)
    if rec is None or rec.status != "proposed":
        return _back(request, "/growth", "Only an open recommendation can be dismissed", "error")
    if not reason.strip():
        return _back(request, f"/growth/rec/{rec_id}", "Say why (it is kept for the next review)", "error")
    opportunities.dismiss(ctx.db, rec, ctx.user, reason.strip())
    return RedirectResponse("/growth", status_code=303)


@router.post("/growth/rec/{rec_id}/topic")
def growth_topic(rec_id: int, request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("seo.manage"))):
    from app.seo import opportunities
    check_csrf(ctx, csrf)
    rec = ctx.db.get(SeoRecommendation, rec_id)
    if rec is None:
        return _back(request, "/growth", "Recommendation not found", "error")
    try:
        with ctx.db.begin_nested():
            opportunities.send_to_topics(ctx.db, rec, ctx.user)
    except ValueError as e:
        return _back(request, f"/growth/rec/{rec_id}", str(e), "error")
    return _back(request, "/topics", "Sent to Gate 1 topics for the blog agent.")


@router.get("/growth/ticket/{item_id}", response_class=HTMLResponse)
def growth_ticket_page(item_id: int, request: Request, ctx: Ctx = Depends(require("seo.view"))):
    from app.approvals import REJECT_REASONS
    from app.seo import tickets
    item = ctx.db.get(ContentItem, item_id)
    if item is None or item.module != "seo":
        return _back(request, "/growth", "Ticket not found", "error")
    data = tickets.export(ctx.db, item)
    history = ctx.db.execute(select(AuditLog.at, AuditLog.actor_label, AuditLog.action, AuditLog.detail)
                             .where(AuditLog.entity_type == "content", AuditLog.entity_id == str(item.id))
                             .order_by(AuditLog.at.desc()).limit(12)).all()
    rec = ctx.db.scalar(select(SeoRecommendation).where(SeoRecommendation.item_id == item.id))
    rollback = ctx.db.scalar(select(ContentItem).where(ContentItem.external_ref == f"seo:rollback:{item.id}"))
    counts: dict = defaultdict(int)
    for c in data["changes"]:
        if c.get("state"):
            counts[c["state"]] += 1
    job = None
    for j in ctx.db.scalars(select(Job).where(Job.kind == "content.publish").order_by(Job.id.desc())):
        if j.payload.get("item_id") == item.id:
            job = j
            break
    from app.blog import schedule
    from app.connectors.website import is_live_target
    return render(ctx, request, "growth_ticket.html", "growth", item=item, v=item.current_version, data=data,
                  history=history, rec=rec, rollback=rollback, reasons=REJECT_REASONS, labels=tickets.FIELD_LABEL,
                  STATE_LABELS=STATE_LABELS, STATE_TONE=STATE_TONE, editable=tickets.TEXT_FIELDS,
                  stage=ticket_stage(item, counts, job), job=job,
                  when_et=item.scheduled_for.astimezone(schedule.tz()) if item.scheduled_for else None,
                  target="the live website" if is_live_target() else "the local test bench",
                  auto=sum(1 for c in data["changes"] if c.get("exec")))


@router.post("/growth/ticket/{item_id}/schedule")
def growth_ticket_schedule(item_id: int, request: Request, date_et: str = Form(""), time_et: str = Form(""),
                           csrf: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    """Pick when an approved ticket is applied (US Eastern). Set before approving: the approval covers the time."""
    from datetime import datetime

    from app import approvals
    from app.blog import schedule
    check_csrf(ctx, csrf)
    try:
        when = datetime.fromisoformat(f"{date_et}T{time_et}").replace(tzinfo=schedule.tz())
    except ValueError:
        return _back(request, f"/growth/ticket/{item_id}", "Enter a valid date and time", "error")
    if when <= utcnow():
        return _back(request, f"/growth/ticket/{item_id}", "Pick a time in the future", "error")
    try:
        with ctx.db.begin_nested():
            approvals.reschedule(ctx.db, item_id, when, ctx.user, ctx.ip)
    except approvals.ApprovalError as e:
        return _back(request, f"/growth/ticket/{item_id}", str(e), "error")
    return _back(request, f"/growth/ticket/{item_id}", f"It will be applied at {schedule.fmt_et_pt(when)} once approved.")


@router.get("/growth/ticket/{item_id}/export.json")
def growth_export_json(item_id: int, ctx: Ctx = Depends(require("seo.view"))):
    from app.seo import tickets
    item = ctx.db.get(ContentItem, item_id)
    if item is None or item.module != "seo":
        return JSONResponse({"error": "not found"}, status_code=404)
    return JSONResponse(_jsonable(tickets.export(ctx.db, item)),
                        headers={"Content-Disposition": f'attachment; filename="seo-ticket-{item_id}.json"'})


@router.get("/growth/ticket/{item_id}/export.md", response_class=PlainTextResponse)
def growth_export_md(item_id: int, ctx: Ctx = Depends(require("seo.view"))):
    from app.seo import tickets
    item = ctx.db.get(ContentItem, item_id)
    if item is None or item.module != "seo":
        return PlainTextResponse("not found", status_code=404)
    return PlainTextResponse(tickets.export_markdown(tickets.export(ctx.db, item)),
                             headers={"Content-Disposition": f'attachment; filename="seo-ticket-{item_id}.md"'})


@router.post("/growth/ticket/{item_id}/edit")
async def growth_ticket_edit(item_id: int, request: Request, ctx: Ctx = Depends(require("content.edit"))):
    """Edit the new text of a ticket: a new version, back to pending (approval binds to the exact version)."""
    from app.seo import tickets
    form = await request.form()
    check_csrf(ctx, str(form.get("csrf", "")))
    rec = ctx.db.scalar(select(SeoRecommendation).where(SeoRecommendation.item_id == item_id))
    if rec is None:
        return _back(request, "/growth", "This ticket has no editable recommendation", "error")
    edits = {int(k[6:]): str(v) for k, v in form.items() if k.startswith("after_") and k[6:].isdigit()}
    try:
        with ctx.db.begin_nested():
            tickets.create_ticket(ctx.db, rec, ctx.user, edits)
    except tickets.TicketError as e:
        return _back(request, f"/growth/ticket/{item_id}", str(e), "error")
    return _back(request, f"/growth/ticket/{item_id}", "Saved as a new version; it needs approval again.")


@router.post("/growth/ticket/{item_id}/rollback")
def growth_rollback(item_id: int, request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("seo.manage"))):
    from app.seo import tickets
    check_csrf(ctx, csrf)
    item = ctx.db.get(ContentItem, item_id)
    if item is None:
        return _back(request, "/growth", "Ticket not found", "error")
    try:
        with ctx.db.begin_nested():
            new = tickets.create_rollback(ctx.db, item, ctx.user)
    except tickets.TicketError as e:
        return _back(request, f"/growth/ticket/{item_id}", str(e), "error")
    return RedirectResponse(f"/growth/ticket/{new.id}", status_code=303)


RUNS = {"weekly": ("seo.weekly", "The full weekly run is queued: search data, crawl, audit, recommendations."),
        "audit": ("seo.audit", "Audit queued: the crawl reads the live site slowly (about 2 s per page)."),
        "verify": ("seo.verify", "Live check queued for released tickets."),
        "collect": ("seo.collect", "Search Console and GA4 pull queued."),
        "opportunities": ("seo.opportunities", "Recommendations are being rebuilt."),
        "site_intel": ("seo.site_intel", "Bing, PageSpeed and the indexing check are queued (a few minutes).")}


@router.post("/growth/run/{what}")
def growth_run(what: str, request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("seo.manage"))):
    check_csrf(ctx, csrf)
    if what not in RUNS:
        return _back(request, "/growth", "Unknown run", "error")
    kind, msg = RUNS[what]
    now = utcnow()
    _job, created = queue.enqueue_once(ctx.db, kind, f"{kind}:manual:{now:%Y%m%d%H}{now.minute // 15}", {},
                                       max_attempts=1)
    if not created:
        return _back(request, "/growth", "Already queued or run in the last few minutes.", "error")
    audit.record(ctx.db, "seo.run_requested", user=ctx.user, detail={"kind": kind}, ip=ctx.ip)
    return _back(request, "/growth", msg)


@router.post("/growth/freeze")
def growth_freeze(request: Request, on: str = Form(""), reason: str = Form(""), csrf: str = Form(""),
                  ctx: Ctx = Depends(require("seo.manage"))):
    from app.seo import tickets
    check_csrf(ctx, csrf)
    tickets.set_freeze(ctx.db, on == "1", ctx.user, reason)
    return _back(request, "/growth", "Change freeze is ON: approved tickets wait." if on == "1"
                 else "Change freeze lifted.")


# --- Site health ------------------------------------------------------------------------------------------

@router.get("/health", response_class=HTMLResponse)
def health(request: Request, severity: str = "", status: str = "open", check: str = "",
           ctx: Ctx = Depends(require("seo.view"))):
    from app.seo.audit import CHECKS, SEVERITY_ORDER
    status = status if status in ("open", "ticketed", "resolved", "ignored", "all") else "open"
    q = select(SeoFinding)
    if status == "open":
        q = q.where(SeoFinding.status.in_(("open", "ticketed")))
    elif status != "all":
        q = q.where(SeoFinding.status == status)
    rows = ctx.db.scalars(q).all()
    counts = defaultdict(int)
    for f in rows:
        counts[f.severity] += 1
    if severity in SEVERITY_ORDER:
        rows = [f for f in rows if f.severity == severity]
    if check in CHECKS:
        rows = [f for f in rows if f.check == check]
    rows = sorted(rows, key=lambda f: (SEVERITY_ORDER[f.severity], f.check, f.url or ""))
    crawl = ctx.db.scalar(select(SeoCrawl).order_by(SeoCrawl.id.desc()).limit(1))
    by_check = defaultdict(int)
    for f in rows:
        by_check[f.check] += 1
    drift = ctx.db.scalars(select(SeoFinding).where(SeoFinding.check == "template_change")
                           .order_by(SeoFinding.last_seen.desc()).limit(5)).all()
    from app.models import SeoReport
    from app.seo import pagespeed
    psi = defaultdict(dict)
    for (url, strategy), r in pagespeed.latest(ctx.db).items():
        psi[url][strategy] = r
    disc = ctx.db.scalar(select(SeoReport).where(SeoReport.kind == "discovery").order_by(SeoReport.id.desc()).limit(1))
    bing_rep = ctx.db.scalar(select(SeoReport).where(SeoReport.kind == "bing_site").order_by(SeoReport.id.desc())
                             .limit(1))
    return render(ctx, request, "health.html", "health", rows=rows[:300], total=len(rows), counts=counts,
                  severity=severity, status=status, check=check, crawl=crawl, by_check=by_check, CHECKS=CHECKS,
                  drift=drift, psi=dict(psi), disc=disc.data if disc else None,
                  disc_at=disc.created_at if disc else None, bing=bing_rep.data if bing_rep else None)


@router.post("/health/finding/{fid}/{action}")
def health_finding(fid: int, action: str, request: Request, csrf: str = Form(""),
                   ctx: Ctx = Depends(require("seo.manage"))):
    check_csrf(ctx, csrf)
    f = ctx.db.get(SeoFinding, fid)
    if f is None or action not in ("ignore", "reopen"):
        return _back(request, "/health", "Not found", "error")
    f.status = "ignored" if action == "ignore" else "open"
    audit.record(ctx.db, f"seo.finding_{action}", user=ctx.user, entity_type="seo_finding", entity_id=f.id,
                 detail={"check": f.check, "url": f.url}, ip=ctx.ip)
    return _back(request, "/health", "Finding ignored (kept out of recommendations)." if action == "ignore"
                 else "Finding reopened.")


# --- Search & AI visibility -------------------------------------------------------------------------------

def _pairs(daily: list[dict], metric: str, days: int = 90) -> dict:
    pts = [{"d": d["d"], "v": d[metric]} for d in daily]
    return {"current": pts[-days:], "previous": pts[-2 * days:-days] if len(pts) > days else [], "grain": "day"}


@router.get("/visibility", response_class=HTMLResponse)
def visibility(request: Request, ctx: Ctx = Depends(require("search.view"))):
    from app.seo import geo, indexnow, intel
    us = intel.us_summary(ctx.db)
    data = {}
    if us.get("state") == "live":
        cur, prev = us["current"], us["previous"]

        def t(label, c, p, note=None, fmt=None):
            return {"label": label, "value": c, "prev": p, "delta": ((c - p) / p) if p else None, "note": note,
                    "format": fmt}
        data["tiles"] = [t("US clicks", cur["clicks"], prev["clicks"], "Google, last 90 days"),
                         t("US impressions", cur["impressions"], prev["impressions"]),
                         t("Non-branded US clicks", cur["nb_clicks"], prev["nb_clicks"],
                           "Searches without our name"),
                         t("Pages seen, never clicked", cur["pages_no_clicks"], prev["pages_no_clicks"],
                           f"of {cur['pages_with_impressions']} pages with US impressions")]
        data["tiles"][3]["lower_is_better"] = True
        data["impressions"] = _pairs(us["daily"], "impressions")
        data["positions"] = us["positions"]
        data["countries"] = [{"name": c["name"], "value": c["clicks"]} for c in us["countries"]]
    ai = intel.ai_referrals(ctx.db)
    if ai.get("state") == "live":
        data["ai_sources"] = [{"name": s["source"], "value": s["sessions"]} for s in ai["sources"][:8]]
    panel = geo.summary(ctx.db)
    s = get_settings()
    return render(ctx, request, "visibility.html", "visibility", us=us, data=data, ai=ai,
                  striking=intel.striking_distance(ctx.db)[:25], panel=panel, indexnow=indexnow.status()
                  if s.indexnow_key else {"enabled": False, "why": "Not configured (needs a key file on the site)."},
                  bing=bool(s.bing_webmaster_api_key), key_events=intel.key_events(ctx.db))


@router.get("/visibility/panel", response_class=HTMLResponse)
def panel_page(request: Request, panel: str = "", ctx: Ctx = Depends(require("seo.view"))):
    from app.seo import geo
    if not ctx.db.scalar(select(func.count(GeoQuestion.id))):
        geo.load_questions(ctx.db)
    data = geo.summary(ctx.db, panel or None)
    return render(ctx, request, "panel.html", "visibility", p=data)


@router.post("/visibility/panel")
def panel_record(request: Request, question_id: int = Form(...), provider: str = Form(""), answer: str = Form(""),
                 model: str = Form(""), csrf: str = Form(""), ctx: Ctx = Depends(require("seo.manage"))):
    from app.seo import geo
    check_csrf(ctx, csrf)
    try:
        with ctx.db.begin_nested():
            run = geo.record(ctx.db, question_id=question_id, provider=provider, answer=answer, user=ctx.user,
                             model=model.strip()[:80] or None)
    except ValueError as e:
        return _back(request, "/visibility/panel", str(e), "error")
    found = "mentioned" if run.mentioned else "not mentioned"
    return _back(request, "/visibility/panel", f"Answer recorded: CyberAscent {found}"
                 + (f"; competitors: {', '.join(run.competitors[:4])}" if run.competitors else "") + ".")


# --- Course demand ----------------------------------------------------------------------------------------

@router.get("/demand", response_class=HTMLResponse)
def demand(request: Request, ctx: Ctx = Depends(require("search.view"))):
    from app.seo import intel
    fams = intel.family_demand(ctx.db)
    pages = [p for p in intel.page_table(ctx.db) if p["path"].startswith("/course/")]
    chart = [{"name": f["label"], "value": f["impressions"]} for f in fams if f["tier"] == 1]
    return render(ctx, request, "demand.html", "demand", fams=fams, pages=pages[:60],
                  chart=chart, snap=intel.latest(ctx.db))


# --- Lead and conversion funnel ---------------------------------------------------------------------------

@router.get("/funnel", response_class=HTMLResponse)
def funnel(request: Request, ctx: Ctx = Depends(require("dashboard.view"))):
    from app import analytics
    from app.seo import families, intel
    snap = intel.latest(ctx.db)
    ga = intel.ga_by_path(ctx.db, snap) if snap else {}
    fam = defaultdict(lambda: {"sessions": 0.0, "organic": 0.0, "form_start": 0.0, "form_submit": 0.0, "pages": 0})
    for path, g in ga.items():
        f = families.family_of(path)
        key = f.label if f else ("Home and other pages" if not path.startswith("/course/") else "Other courses")
        a = fam[key]
        for k in ("sessions", "organic", "form_start", "form_submit"):
            a[k] += g.get(k, 0)
        a["pages"] += 1
    rows = sorted(({"name": k, **v} for k, v in fam.items()), key=lambda r: -r["form_start"])
    totals = {k: sum(r[k] for r in rows) for k in ("sessions", "organic", "form_start", "form_submit")}
    steps = [{"stage": "Sessions (landing)", "value": totals["sessions"]},
             {"stage": "Form opened", "value": totals["form_start"]},
             {"stage": "Form submitted", "value": totals["form_submit"]}]
    for i in range(1, len(steps)):
        a, b = steps[i - 1]["value"], steps[i]["value"]
        steps[i]["rate"] = (b / a) if a >= analytics.MIN_RECORDS else None
    # ANA-08: the platform's own total next to the source total, with the variance.
    ga4 = analytics.latest(ctx.db, "ga4")
    source_total = None
    win = (snap.summary.get("ga4_window") or []) if snap else []
    if ga4 is not None and len(win) == 2:
        a, b = date.fromisoformat(win[0]), date.fromisoformat(win[1])
        days = ctx.db.scalars(select(MetricRow).where(MetricRow.snapshot_id == ga4.id,
                                                      MetricRow.grain == "event_day", MetricRow.key == "form_submit",
                                                      MetricRow.day >= a, MetricRow.day <= b)).all()
        covered = ga4.period_end >= b
        source_total = sum(r.values.get("eventCount", 0) for r in days) if days and covered else None
    recon = {"platform": totals["form_submit"], "source": source_total,
             "variance": ((totals["form_submit"] - source_total) / source_total) if source_total else None,
             "window": snap.summary.get("ga4_window") if snap else None}
    return render(ctx, request, "funnel.html", "funnel", rows=rows, totals=totals,
                  data={"steps": steps}, recon=recon, gap=analytics.tracking_gap(ctx.db),
                  key_events=intel.key_events(ctx.db), snap=snap)


# --- Content performance ----------------------------------------------------------------------------------

@router.get("/content", response_class=HTMLResponse)
def content(request: Request, ctx: Ctx = Depends(require("search.view"))):
    from app.blog import learning
    from app.seo import intel
    snap, cards = learning.latest_review(ctx.db)
    pages = intel.page_table(ctx.db)
    blog_pages = [p for p in pages if p["path"].startswith(("/blog-details/", "/blog.html"))]
    course_pages = [p for p in pages if p["path"].startswith("/course/")][:15]
    published = ctx.db.scalar(select(func.count(ContentItem.id)).where(
        ContentItem.channel == "blog", ContentItem.status == "published", ContentItem.kind == "blog_post",
        ContentItem.is_sample.is_(False))) or 0
    return render(ctx, request, "content.html", "content", cards=cards, review=snap, blog_pages=blog_pages,
                  course_pages=course_pages, published=published)


# --- Webinar and follow-up --------------------------------------------------------------------------------

@router.get("/nurture", response_class=HTMLResponse)
def nurture(request: Request, ctx: Ctx = Depends(require("dashboard.view"))):
    return render(ctx, request, "nurture.html", "nurture")

