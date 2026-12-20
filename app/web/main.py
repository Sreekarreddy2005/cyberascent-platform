"""CyberAscent portal (FastAPI + Jinja). Run: uvicorn app.web.main:app"""
import json
import logging
import secrets
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import segno
from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app import analytics, approvals, audit, gateway
from app.config import get_settings, secure_cookies
from app.jobs import queue
from app.knowledge.loader import BRAND_COLUMNS, CLAIM_COLUMNS, COURSE_COLUMNS, LOADERS, LoadError
from app.models import (
    ROLES,
    Alert,
    AuditLog,
    BrandSetting,
    Claim,
    ContentItem,
    ContentVersion,
    Course,
    Job,
    Lesson,
    ModelUsage,
    SpendCap,
    User,
)
from app.permissions import can
from app.redact import install_log_redaction, redact
from app.security import (
    authenticate,
    create_session,
    end_all_sessions,
    end_session,
    get_totp_secret,
    hash_password,
    ip_throttled,
    new_totp_secret,
    record_ip_failure,
    set_totp_secret,
    totp_uri,
    utcnow,
    verify_totp,
)
from app.web.auth import (
    COOKIE,
    PRE_CSRF,
    Ctx,
    Forbidden,
    Redirect,
    check_csrf,
    client_ip,
    current_session,
    get_db,
    require,
)

HERE = Path(__file__).parent
app = FastAPI(title="CyberAscent Portal", docs_url=None, redoc_url=None, openapi_url=None)
# Uvicorn configures its loggers before importing the app, so their handlers exist here.
for _name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
    install_log_redaction(logging.getLogger(_name))
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

ROLE_LABELS = {"admin": "Admin", "marketing_owner": "Marketing owner", "sales": "Sales",
               "executive": "Executive", "delivery_support": "Delivery support"}
CHANNEL_LABELS = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook", "reddit": "Reddit",
                  "blog": "Company blog", "whatsapp": "WhatsApp", "email": "Email", "seo": "SEO ticket"}
NAV = [
    ("overview", "Executive summary", "dashboard.view"),
    ("growth", "Growth agent", "seo.view"),
    ("health", "Site health", "seo.view"),
    ("visibility", "Search & AI visibility", "search.view"),
    ("demand", "Course demand", "search.view"),
    ("funnel", "Leads & funnel", "dashboard.view"),
    ("content", "Content performance", "search.view"),
    ("nurture", "Webinar & follow-up", "dashboard.view"),
    ("calendar", "Editorial calendar", "approvals.view"),
    ("learning", "Weekly review", "approvals.view"),
    ("topics", "Topics (Gate 1)", "approvals.view"),
    ("approvals", "Approvals", "approvals.view"),
    ("knowledge", "Knowledge base", "knowledge.view"),
    ("usage", "AI usage & spend", "usage.view"),
    ("jobs", "Jobs", "jobs.view"),
    ("audit", "Audit log", "audit.view"),
    ("users", "Users", "users.manage"),
]


def _json_default(o):
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, datetime):
        return o.isoformat()
    raise TypeError(type(o))


def _tojson(v):
    # Safe inside <script type="application/json">: escape the characters that could end the element.
    from markupsafe import Markup
    raw = json.dumps(v, default=_json_default)
    return Markup(raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


templates.env.filters["tojson_safe"] = _tojson
templates.env.globals.update(ROLE_LABELS=ROLE_LABELS, CHANNEL_LABELS=CHANNEL_LABELS)


def ist(dt):
    if dt is None:
        return "—"
    from zoneinfo import ZoneInfo
    return dt.astimezone(ZoneInfo(get_settings().timezone)).strftime("%-d %b %Y, %H:%M")


templates.env.filters["ist"] = ist


def metric(v, fmt=None):
    if v is None:
        return "—"
    if fmt == "pct":
        return f"{v * 100:.1f}%"
    if fmt == "pos":
        return f"{v:.1f}"
    v = float(v)
    if abs(v) >= 100000:
        return f"{v / 100000:.1f} lakh"
    return f"{v:,.0f}"


def dmy(s):
    from datetime import date
    if not s:
        return "—"
    d = date.fromisoformat(s[:10]) if isinstance(s, str) else s
    return d.strftime("%-d %b %Y")


def isodt(s):
    return ist(datetime.fromisoformat(s)) if s else "—"


templates.env.filters.update(metric=metric, dmy=dmy, isodt=isodt)


def render(ctx: Ctx | None, request: Request, name: str, active: str = "", http_status: int = 200, **kw):
    nav = []
    alerts = 0
    if ctx:
        nav = [(key, label) for key, label, perm in NAV if ctx.can(perm)]
        if ctx.can("usage.view") or ctx.can("jobs.view"):
            alerts = ctx.db.scalar(select(func.count(Alert.id)).where(Alert.acknowledged_at.is_(None))) or 0
        pending = ctx.db.scalar(select(func.count(ContentItem.id)).where(ContentItem.status == "pending")) \
            if ctx.can("approvals.view") else 0
        lessons = ctx.db.scalar(select(func.count(Lesson.id)).where(Lesson.status == "proposed")) \
            if ctx.can("approvals.view") else 0
        urgent = 0
        if ctx.can("seo.view"):
            from app.models import SeoFinding
            urgent = ctx.db.scalar(select(func.count(SeoFinding.id)).where(
                SeoFinding.status == "open", SeoFinding.severity.in_(("critical", "high")))) or 0
        kw.setdefault("badges", {"approvals": pending, "usage": alerts, "learning": lessons, "health": urgent})
        if ctx.can("jobs.view") or ctx.can("approvals.view"):
            from app import ops
            kw.setdefault("worker_state", ops.worker_health(ctx.db))
    return templates.TemplateResponse(request, name, {
        "user": ctx.user if ctx else None, "csrf": ctx.sess.csrf_token if ctx else None, "nav": nav,
        "active": active, "can": (lambda p: ctx.can(p)) if ctx else (lambda p: False), "env": get_settings().env,
        **kw}, status_code=http_status)


@app.middleware("http")
async def db_session(request: Request, call_next):
    try:
        resp = await call_next(request)
    except Exception:
        db = getattr(request.state, "db", None)
        if db is not None:
            db.rollback()
            db.close()
        raise
    db = getattr(request.state, "db", None)
    if db is not None:
        try:
            if resp.status_code < 500:
                db.commit()
            else:
                db.rollback()
        finally:
            db.close()
    return resp


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                               "script-src 'self'; frame-ancestors 'none'; form-action 'self'; "
                                               "base-uri 'none'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    if get_settings().env == "production":
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if not request.url.path.startswith("/static"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(Redirect)
async def _redirect(request: Request, exc: Redirect):
    return RedirectResponse(exc.to, status_code=303)


@app.exception_handler(Forbidden)
async def _forbidden(request: Request, exc: Forbidden):
    return templates.TemplateResponse(request, "message.html", {
        "title": "Not available for your role", "user": None, "nav": [],
        "message": "Your role does not include this page or action. Ask an admin if you need it."},
        status_code=403)


def _set_cookie(resp, token):
    s = get_settings()
    resp.set_cookie(COOKIE, token, httponly=True, secure=secure_cookies(), samesite="lax",
                    max_age=s.session_hours * 3600)


def _back(request: Request, fallback: str, msg: str | None = None, kind: str = "ok"):
    url = request.headers.get("referer") or fallback
    if not url.startswith(str(request.base_url)):
        url = fallback
    resp = RedirectResponse(url, status_code=303)
    if msg:  # error text can come from an exception: never show a credential on the dashboard
        resp.set_cookie("ca_flash", json.dumps({"m": redact(msg), "k": kind}), max_age=30, httponly=True, samesite="lax",
                        secure=secure_cookies())
    return resp


def flash(request: Request):
    raw = request.cookies.get("ca_flash")
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


templates.env.globals["get_flash"] = flash


@app.middleware("http")
async def clear_flash(request: Request, call_next):
    resp = await call_next(request)
    if request.method == "GET" and "ca_flash" in request.cookies and resp.status_code == 200 \
            and "text/html" in resp.headers.get("content-type", ""):
        resp.delete_cookie("ca_flash")
    return resp


# --- Sign-in --------------------------------------------------------------------------------------------

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, error: str | None = None):
    token = secrets.token_urlsafe(24)
    resp = templates.TemplateResponse(request, "login.html", {"pre_csrf": token, "error": error, "user": None,
                                                              "nav": []})
    resp.set_cookie(PRE_CSRF, token, httponly=True, samesite="strict", max_age=900,
                    secure=secure_cookies())
    return resp


ERRORS = {"invalid": "Email or password is not right.",
          "locked": "Too many attempts. This account is locked for 15 minutes.",
          "expired": "This account's access period has ended. Ask an admin.",
          "csrf": "The sign-in form expired. Please try again.",
          "throttled": "Too many failed sign-ins from this network. Wait 15 minutes and try again."}


@app.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), pre_csrf: str = Form(""),
          db: Session = Depends(get_db)):
    cookie = request.cookies.get(PRE_CSRF, "")
    if not cookie or not secrets.compare_digest(cookie, pre_csrf):
        return RedirectResponse("/login?error=csrf", status_code=303)
    if ip_throttled(db, client_ip(request)):
        audit.record(db, "auth.throttled", actor="anonymous", detail={"email": email[:254]}, ip=client_ip(request))
        return RedirectResponse("/login?error=throttled", status_code=303)
    user, reason = authenticate(db, email, password)
    if user is None:
        record_ip_failure(db, client_ip(request))
        audit.record(db, "auth.login_failed", actor="anonymous", detail={"email": email[:254], "reason": reason},
                     ip=client_ip(request))
        return RedirectResponse(f"/login?error={reason}", status_code=303)
    token = create_session(db, user, client_ip(request))
    audit.record(db, "auth.password_ok", user=user, ip=client_ip(request))
    resp = RedirectResponse("/login/2fa" if user.totp_enabled else "/setup-2fa", status_code=303)
    _set_cookie(resp, token)
    resp.delete_cookie(PRE_CSRF)
    return resp


@app.get("/setup-2fa", response_class=HTMLResponse)
def setup_2fa_page(request: Request, error: str | None = None, sess=Depends(current_session),
                   db: Session = Depends(get_db)):
    if sess is None:
        return RedirectResponse("/login", status_code=303)
    user = sess.user
    if user.totp_enabled:
        return RedirectResponse("/login/2fa", status_code=303)
    if not user.totp_secret:
        set_totp_secret(user, new_totp_secret())
    qr = segno.make(totp_uri(user), error="m").svg_data_uri(scale=5, border=2)
    return templates.TemplateResponse(request, "setup_2fa.html", {
        "qr": qr, "secret": get_totp_secret(user), "csrf": sess.csrf_token, "error": error, "user": None, "nav": []})


@app.post("/setup-2fa")
def setup_2fa(request: Request, code: str = Form(...), csrf: str = Form(""), sess=Depends(current_session),
              db: Session = Depends(get_db)):
    if sess is None:
        return RedirectResponse("/login", status_code=303)
    if not secrets.compare_digest(csrf, sess.csrf_token):
        raise Forbidden()
    if ip_throttled(db, client_ip(request)):
        return RedirectResponse("/login?error=throttled", status_code=303)
    if not verify_totp(sess.user, code):
        record_ip_failure(db, client_ip(request))
        return RedirectResponse("/setup-2fa?error=1", status_code=303)
    sess.user.totp_enabled = True
    sess.mfa_passed = True
    audit.record(db, "auth.2fa_enrolled", user=sess.user, ip=client_ip(request))
    return RedirectResponse("/", status_code=303)


@app.get("/login/2fa", response_class=HTMLResponse)
def twofa_page(request: Request, error: str | None = None, sess=Depends(current_session)):
    if sess is None:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "twofa.html", {"csrf": sess.csrf_token, "error": error,
                                                              "user": None, "nav": []})


@app.post("/login/2fa")
def twofa(request: Request, code: str = Form(...), csrf: str = Form(""), sess=Depends(current_session),
          db: Session = Depends(get_db)):
    if sess is None:
        return RedirectResponse("/login", status_code=303)
    if not secrets.compare_digest(csrf, sess.csrf_token):
        raise Forbidden()
    if ip_throttled(db, client_ip(request)):
        end_session(db, request.cookies.get(COOKIE))
        return RedirectResponse("/login?error=throttled", status_code=303)
    if not verify_totp(sess.user, code):
        record_ip_failure(db, client_ip(request))
        sess.user.failed_logins += 1
        audit.record(db, "auth.2fa_failed", user=sess.user, ip=client_ip(request))
        if sess.user.failed_logins >= get_settings().login_max_failures:
            end_all_sessions(db, sess.user.id)
            sess.user.failed_logins = 0
            return RedirectResponse("/login?error=locked", status_code=303)
        return RedirectResponse("/login/2fa?error=1", status_code=303)
    sess.user.failed_logins = 0
    sess.mfa_passed = True
    audit.record(db, "auth.signed_in", user=sess.user, ip=client_ip(request))
    return RedirectResponse("/", status_code=303)


@app.post("/logout")
def logout(request: Request, csrf: str = Form(""), sess=Depends(current_session), db: Session = Depends(get_db)):
    if sess and secrets.compare_digest(csrf, sess.csrf_token):
        audit.record(db, "auth.signed_out", user=sess.user, ip=client_ip(request))
        end_session(db, request.cookies.get(COOKIE))
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@app.get("/")
def home(ctx: Ctx = Depends(require("dashboard.view"))):
    return RedirectResponse("/overview", status_code=303)


@app.get("/healthz", response_class=PlainTextResponse)
def healthz(db: Session = Depends(get_db)):
    db.execute(select(1))
    return "ok"


# --- Overview & search ----------------------------------------------------------------------------------

def _range(r: str | None) -> str:
    return r if r in analytics.RANGES else "90"


@app.get("/overview", response_class=HTMLResponse)
def overview(request: Request, range: str = "90", ctx: Ctx = Depends(require("dashboard.view"))):
    r = _range(range)
    return render(ctx, request, "overview.html", "overview", ranges=analytics.RANGES, range=r,
                  data=analytics.site_overview(ctx.db, int(r)), gap=analytics.tracking_gap(ctx.db))


@app.get("/data/overview")
def overview_data(range: str = "90", ctx: Ctx = Depends(require("dashboard.view"))):
    return JSONResponse(json.loads(json.dumps(analytics.site_overview(ctx.db, int(_range(range))),
                                              default=_json_default)))


@app.get("/search", response_class=HTMLResponse)
def search(request: Request, range: str = "90", ctx: Ctx = Depends(require("search.view"))):
    r = _range(range)
    return render(ctx, request, "search.html", "visibility", ranges=analytics.RANGES, range=r,
                  data=analytics.search_overview(ctx.db, int(r)))


@app.get("/data/search")
def search_data(range: str = "90", ctx: Ctx = Depends(require("search.view"))):
    return JSONResponse(json.loads(json.dumps(analytics.search_overview(ctx.db, int(_range(range))),
                                              default=_json_default)))


# --- Approvals ------------------------------------------------------------------------------------------

@app.get("/approvals", response_class=HTMLResponse)
def approvals_page(request: Request, status: str = "pending", channel: str = "",
                   ctx: Ctx = Depends(require("approvals.view"))):
    status = status if status in ("pending", "approved", "rejected", "published", "all") else "pending"
    q = select(ContentItem).order_by(ContentItem.scheduled_for.asc().nulls_last(), ContentItem.id)
    if status != "all":
        q = q.where(ContentItem.status == status)
    items_all = ctx.db.scalars(q).all()
    counts: dict[str, int] = {}
    for it in items_all:
        counts[it.channel] = counts.get(it.channel, 0) + 1
    items = [it for it in items_all if not channel or it.channel == channel]
    status_counts = dict(ctx.db.execute(select(ContentItem.status, func.count()).group_by(ContentItem.status)).all())
    history = {}
    for it in items:
        history[it.id] = ctx.db.execute(
            select(AuditLog.at, AuditLog.actor_label, AuditLog.action, AuditLog.detail)
            .where(AuditLog.entity_type == "content", AuditLog.entity_id == str(it.id))
            .order_by(AuditLog.at.desc()).limit(6)).all()
    passing = [it for it in items if it.status == "pending" and it.current_version and it.current_version.checks_passed]
    return render(ctx, request, "approvals.html", "approvals", items=items, counts=counts, status=status,
                  channel=channel, status_counts=status_counts, reasons=approvals.REJECT_REASONS,
                  history=history, passing=passing)


def _decide(fn, ctx: Ctx, request: Request, msg: str):
    try:
        with ctx.db.begin_nested():
            fn()
        return _back(request, "/approvals", msg)
    except approvals.ApprovalError as e:
        return _back(request, "/approvals", str(e), "error")


@app.post("/approvals/{item_id}/approve")
def approve(item_id: int, request: Request, version_id: int = Form(...), csrf: str = Form(""),
            ctx: Ctx = Depends(require("approvals.decide"))):
    check_csrf(ctx, csrf)

    def do():
        item = approvals.approve(ctx.db, item_id, version_id, ctx.user, ctx.ip)
        opened = ctx.db.scalar(select(AuditLog.at).where(AuditLog.action == "package.opened",
                                                         AuditLog.entity_id == str(item_id),
                                                         AuditLog.actor_id == ctx.user.id)
                               .order_by(AuditLog.id.desc()).limit(1))
        if opened:  # review time per package (acceptance criterion)
            audit.record(ctx.db, "approval.review_time", user=ctx.user, entity_type="content", entity_id=item.id,
                         detail={"seconds": int((utcnow() - opened).total_seconds())}, ip=ctx.ip)
    return _decide(do, ctx, request, "Approved. It will publish at its scheduled time.")


@app.post("/approvals/{item_id}/reject")
def reject(item_id: int, request: Request, version_id: int = Form(...), reason: str = Form(""),
           note: str = Form(""), csrf: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    check_csrf(ctx, csrf)
    return _decide(lambda: approvals.reject(ctx.db, item_id, version_id, ctx.user, reason, note, ctx.ip), ctx,
                   request, "Rejected. The reason is recorded for the agent.")


@app.post("/approvals/{item_id}/reopen")
def reopen(item_id: int, request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    check_csrf(ctx, csrf)
    return _decide(lambda: approvals.reopen(ctx.db, item_id, ctx.user, ctx.ip), ctx, request, "Reopened.")


@app.post("/approvals/{item_id}/edit")
def edit(item_id: int, request: Request, title: str = Form(...), body: str = Form(...), csrf: str = Form(""),
         ctx: Ctx = Depends(require("content.edit"))):
    check_csrf(ctx, csrf)
    item = ctx.db.get(ContentItem, item_id)
    if item is None:
        return _back(request, "/approvals", "Item not found", "error")
    if item.module == "seo":  # the exact change lives in the ticket's fields; edit it on the ticket page
        return _back(request, f"/growth/ticket/{item_id}", "Edit SEO tickets on the ticket page.", "error")
    v = item.current_version
    meta = dict(v.meta) if v else {}
    if meta.get("type") == "blog_package":  # the published HTML always comes from the approved text
        from app.blog import render as blog_render
        from app.blog import validators as blog_validators
        from app.blog.pipeline import site_urls
        allowed = {src["url"] for src in meta.get("sources", [])} | site_urls(ctx.db)
        links = blog_validators.link_checks(body, allowed_urls=allowed, course_urls=set(
            ctx.db.scalars(select(Course.page_url).where(Course.review_status == "REVIEW"))),
            media_prefix="/uploaded/blogs/ca-media-")
        if not links[0]["ok"]:
            return _back(request, "/approvals", "Not saved: " + links[0]["note"], "error")
        chars = blog_validators.storable_check(title=title, body=body)
        if not chars["ok"]:
            return _back(request, "/approvals", "Not saved: the website cannot store these characters yet: "
                         + chars["note"], "error")
        meta["html"] = blog_render.to_html(body.strip())
        meta["edited_by"] = ctx.user.email
    try:
        with ctx.db.begin_nested():
            approvals.submit(ctx.db, external_ref=item.external_ref, module=item.module, kind=item.kind,
                             channel=item.channel, title=title.strip(), body=body.strip(), meta=meta,
                             author=ctx.user.email, user=ctx.user)
    except approvals.ApprovalError as e:
        return _back(request, "/approvals", str(e), "error")
    nv = ctx.db.get(ContentItem, item_id).current_version
    if nv.checks_passed:
        return _back(request, "/approvals", "Saved as a new version. All checks pass.")
    return _back(request, "/approvals", "Saved as a new version. A check still fails.", "error")


@app.post("/approvals/batch")
def batch(request: Request, pairs: list[str] = Form([]), csrf: str = Form(""),
          ctx: Ctx = Depends(require("approvals.decide"))):
    check_csrf(ctx, csrf)
    parsed = []
    for p in pairs:
        a, _, b = p.partition(":")
        if a.isdigit() and b.isdigit():
            parsed.append((int(a), int(b)))
    res = approvals.batch_approve(ctx.db, parsed, ctx.user, ctx.ip)
    msg = f"Approved {len(res['approved'])}."
    if res["skipped"]:
        msg += f" Skipped {len(res['skipped'])} that changed or failed a check."
    return _back(request, "/approvals", msg)


# --- Blog agent: Gate 1 (topics), Gate 2 (package), media, schedule, unpublish, cadence ------------------

def _topics_back(request: Request, msg: str, kind: str = "ok"):
    return _back(request, "/topics", msg, kind)


@app.get("/topics", response_class=HTMLResponse)
def topics_page(request: Request, status: str = "proposed", ctx: Ctx = Depends(require("approvals.view"))):
    from app.blog import cadence, schedule
    from app.models import CollectorRun, Topic
    status = status if status in ("proposed", "approved", "drafted", "failed", "rejected", "all") else "proposed"
    q = select(Topic).order_by(Topic.created_at.desc(), Topic.score.desc()).limit(60)
    if status == "drafted":
        q = q.where(Topic.status.in_(("drafting", "drafted")))
    elif status != "all":
        q = q.where(Topic.status == status)
    topics = ctx.db.scalars(q).all()
    counts = dict(ctx.db.execute(select(Topic.status, func.count()).group_by(Topic.status)).all())
    latest = {}
    for r in ctx.db.scalars(select(CollectorRun).where(CollectorRun.source != "evidence")
                            .order_by(CollectorRun.id.desc()).limit(80)):
        latest.setdefault(r.source, r)
    return render(ctx, request, "topics.html", "topics", topics=topics, status=status, counts=counts,
                  runs=sorted(latest.values(), key=lambda r: r.source), fmt_slot=schedule.fmt_et_pt,
                  parse_dt=datetime.fromisoformat, rec=cadence.recommend(ctx.db),
                  per_week=schedule.posts_per_week(ctx.db))


@app.post("/topics/{topic_id}/{decision}")
def topic_decide(topic_id: int, decision: str, request: Request, csrf: str = Form(""), reason: str = Form(""),
                 title: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    from app.research import topics as T
    check_csrf(ctx, csrf)
    if decision not in ("approve", "reject", "retry"):
        return _topics_back(request, "Unknown action", "error")
    try:
        with ctx.db.begin_nested():
            if decision == "retry":
                T.retry(ctx.db, topic_id, ctx.user, ip=ctx.ip)
            else:
                T.decide(ctx.db, topic_id, ctx.user, decision, reason=reason or None, title=title or None,
                         ip=ctx.ip)
    except T.TopicError as e:
        return _topics_back(request, str(e), "error")
    if decision == "retry":
        return _topics_back(request, "Drafting again. The package appears in Approvals when it passes every check.")
    return _topics_back(request, "Approved: the agent will research and draft it, then it appears in Approvals."
                        if decision == "approve" else "Rejected. The reason is recorded.")


@app.post("/topics-batch/approve")
def topics_batch(request: Request, ids: list[int] = Form([]), csrf: str = Form(""),
                 ctx: Ctx = Depends(require("approvals.decide"))):
    from app.research import topics as T
    check_csrf(ctx, csrf)
    done, skipped = 0, 0
    for i in ids:
        try:
            with ctx.db.begin_nested():
                T.decide(ctx.db, i, ctx.user, "approve", ip=ctx.ip)
            done += 1
        except T.TopicError:
            skipped += 1
    return _topics_back(request, f"Approved {done} topic(s)." + (f" Skipped {skipped}." if skipped else ""))


@app.post("/topics-propose")
def topics_propose(request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    check_csrf(ctx, csrf)
    now = utcnow()
    key = f"research:{now:%Y%m%d%H}:{now.minute // 15}"  # guards double clicks, not real re-runs
    job, created = queue.enqueue_once(ctx.db, "research.weekly", key, {"propose": 6}, max_attempts=2)
    if not created and job.status in ("succeeded", "dead"):
        return _topics_back(request, "Research already ran in the last few minutes; its topics are below. "
                                     "You can run it again in a quarter of an hour.", "error")
    if not created:
        return _topics_back(request, "Research is already queued or running. New topic cards appear here when "
                                     "it finishes.")
    audit.record(ctx.db, "topics.requested", user=ctx.user, ip=ctx.ip)
    return _topics_back(request, "Research queued. New topic cards appear here when it finishes.")


@app.post("/settings/cadence")
def set_cadence(request: Request, per_week: int = Form(...), csrf: str = Form(""),
                ctx: Ctx = Depends(require("approvals.decide"))):
    from app.blog import schedule
    from app.models import PlatformSetting
    check_csrf(ctx, csrf)
    if not 1 <= per_week <= 3:
        return _topics_back(request, "Choose between 1 and 3 posts a week", "error")
    row = ctx.db.get(PlatformSetting, schedule.CADENCE_KEY) or PlatformSetting(key=schedule.CADENCE_KEY)
    before = (row.value or {}).get("posts_per_week") if row.value else None
    row.value, row.updated_by, row.updated_at = {"posts_per_week": per_week}, ctx.user.email, utcnow()
    ctx.db.merge(row)
    audit.record(ctx.db, "settings.cadence", user=ctx.user, detail={"from": before, "to": per_week}, ip=ctx.ip)
    return _topics_back(request, f"Cadence set to {per_week} post(s) a week.")


@app.get("/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, week: str = "", view: str = "week",
                  ctx: Ctx = Depends(require("approvals.view"))):
    """The weekly editorial calendar: a view over topics (planned slot) and content items (scheduled time)."""
    from datetime import date as _date
    from datetime import timedelta

    from app.blog import plan, schedule
    from app.blog import templates as tpls
    today = utcnow().astimezone(schedule.tz()).date()
    try:
        start = plan.week_start(_date.fromisoformat(week)) if week else plan.week_start(today)
    except ValueError:
        start = plan.week_start(today)
    rows = plan.entries(ctx.db, start)
    days = [start + timedelta(days=i) for i in range(7)]
    by_day = {d: [e for e in rows if e["when"].astimezone(schedule.tz()).date() == d] for d in days}
    counts = {k: sum(1 for e in rows if e["status"] == k) for k in plan.STATUS_ORDER}
    planned = [e["topic"] for e in rows if e["status"] == "Planned" and e["topic"] is not None]
    ready = [e for e in rows if e["status"] == "Ready for review"]
    plan_job = ctx.db.scalar(select(Job).where(Job.kind == "blog.weekly_plan").order_by(Job.id.desc()).limit(1))
    return render(ctx, request, "calendar.html", "calendar", rows=rows, days=days, by_day=by_day, start=start,
                  prev=start - timedelta(days=7), nxt=start + timedelta(days=7), today=today, counts=counts,
                  planned=planned, ready=ready, per_week=schedule.posts_per_week(ctx.db), view=view,
                  tz=schedule.tz(), statuses=plan.STATUS_ORDER, plan_job=plan_job, templates=tpls.library(),
                  is_next=start == plan.next_week_start())


@app.post("/calendar/plan")
def calendar_plan(request: Request, week: str = Form(...), csrf: str = Form(""),
                  ctx: Ctx = Depends(require("approvals.decide"))):
    """Queue the weekly plan for the week shown (research + topics for its free slots). Double clicks are
    absorbed by the business key; a finished plan can be topped up a quarter of an hour later."""
    from datetime import date as _date

    from app.blog import plan
    check_csrf(ctx, csrf)
    try:
        start = plan.week_start(_date.fromisoformat(week))
    except ValueError:
        return _back(request, "/calendar", "Unknown week", "error")
    now = utcnow()
    _job, created = queue.enqueue_once(ctx.db, "blog.weekly_plan",
                                       f"weekly_plan:{start:%G-W%V}:{now:%Y%m%d%H}{now.minute // 15}",
                                       {"week": start.isoformat()}, max_attempts=2)
    back = f"/calendar?week={start.isoformat()}"
    if not created:
        return _back(request, back, "The plan for this week is already queued or ran a few minutes ago.", "error")
    audit.record(ctx.db, "calendar.plan_requested", user=ctx.user, detail={"week": f"{start:%G-W%V}"}, ip=ctx.ip)
    return _back(request, back, "Planning queued: the agent researches US demand and proposes this week's topics "
                                "for its free slots. They appear here as Planned in a few minutes.")


def tpls_library():
    from app.blog import templates as tpls
    return tpls.library()


@app.get("/learning", response_class=HTMLResponse)
def learning_page(request: Request, ctx: Ctx = Depends(require("approvals.view"))):
    """Weekly review: how published posts did and why, the lessons waiting for a decision, revisions, and how
    the lessons shape next week's plan."""
    from app.blog import learning, plan
    from app.models import Topic
    snap, cards = learning.latest_review(ctx.db)
    order = {"proposed": 0, "accepted": 1, "dismissed": 2, "retired": 3}
    lessons = sorted(ctx.db.scalars(select(Lesson)), key=lambda x: (order[x.status], -x.id))
    revisions = ctx.db.scalars(select(ContentItem).where(ContentItem.kind == "blog_revision")
                               .order_by(ContentItem.id.desc()).limit(20)).all()
    nxt = plan.next_week_start()
    upcoming = plan.entries(ctx.db, nxt)
    from app.blog import schedule
    shaped = [t for t in ctx.db.scalars(select(Topic).where(Topic.status.in_(("proposed", "approved", "drafting",
                                                                               "drafted")))
                                        .order_by(Topic.id.desc()).limit(40))
              if (t.evidence or {}).get("lessons")]
    job = ctx.db.scalar(select(Job).where(Job.kind == "blog.weekly_review").order_by(Job.id.desc()).limit(1))
    by_id = {x.id: x for x in lessons}
    return render(ctx, request, "learning.html", "learning", snap=snap, cards=cards, lessons=lessons,
                  revisions=revisions, upcoming=upcoming, next_week=nxt, shaped=shaped, job=job, by_id=by_id,
                  causes=learning.CAUSES, calib=learning.calibration(cards), checkpoints=learning.CHECKPOINTS,
                  waiting=sum(1 for x in lessons if x.status == "proposed"),
                  in_use=sum(1 for x in lessons if x.status == "accepted"),
                  tpl_names={t["id"]: t["name"] for t in tpls_library()}, tz=schedule.tz())


@app.post("/learning/lessons/{lesson_id}/{decision}")
def lesson_decide(lesson_id: int, decision: str, request: Request, note: str = Form(""), csrf: str = Form(""),
                  ctx: Ctx = Depends(require("approvals.decide"))):
    from app.blog import learning
    check_csrf(ctx, csrf)
    try:
        with ctx.db.begin_nested():
            x = learning.decide(ctx.db, lesson_id, ctx.user, decision, note, ctx.ip)
    except ValueError as e:
        return _back(request, "/learning", str(e), "error")
    msg = {"accepted": "Lesson accepted. It applies from the next plan and the next draft.",
           "dismissed": "Lesson dismissed. It is not proposed again for 90 days.",
           "retired": "Lesson retired. It no longer changes plans or drafts."}[x.status]
    return _back(request, "/learning", msg)


@app.post("/learning/run")
def learning_run(request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    """Run the weekly review now (results, lessons, revisions). Double clicks are absorbed by the business key."""
    check_csrf(ctx, csrf)
    now = utcnow()
    _job, created = queue.enqueue_once(ctx.db, "blog.weekly_review",
                                       f"weekly_review:manual:{now:%Y%m%d%H}{now.minute // 15}", {}, max_attempts=1)
    if not created:
        return _back(request, "/learning", "A review is already queued or ran a few minutes ago.", "error")
    audit.record(ctx.db, "learning.review_requested", user=ctx.user, ip=ctx.ip)
    return _back(request, "/learning", "Review queued. Results and lessons appear here in a minute or two.")


@app.post("/settings/templates")
def set_templates(request: Request, enabled: list[str] = Form([]), csrf: str = Form(""),
                  ctx: Ctx = Depends(require("approvals.decide"))):
    from app.blog import templates as tpls
    from app.models import PlatformSetting
    check_csrf(ctx, csrf)
    ids = [t["id"] for t in tpls.library()]
    on = [i for i in enabled if i in ids]
    if not on:
        return _back(request, "/knowledge#templates", "Keep at least one template switched on", "error")
    off = [i for i in ids if i not in on]
    row = ctx.db.get(PlatformSetting, tpls.SETTING_KEY) or PlatformSetting(key=tpls.SETTING_KEY)
    before = (row.value or {}).get("disabled") if row.value else []
    row.value, row.updated_by, row.updated_at = {"disabled": off}, ctx.user.email, utcnow()
    ctx.db.merge(row)
    audit.record(ctx.db, "settings.templates", user=ctx.user, detail={"from": before, "disabled": off}, ip=ctx.ip)
    return _back(request, "/knowledge#templates", f"Saved: {len(on)} template(s) on.")


def _preview_html(item: ContentItem) -> str:
    """The approved HTML with website media paths pointed at the portal's authenticated media route."""
    v = item.current_version
    html = v.meta.get("html", "")
    ref = v.meta.get("media_ref") or item.external_ref  # a headline-only revision shows the post's own images
    for img in v.meta.get("images", []):
        html = html.replace(img["path"], f"/media/{ref}/{img['name']}.png")
    return html


@app.get("/approvals/{item_id}/package", response_class=HTMLResponse)
def package_page(item_id: int, request: Request, ctx: Ctx = Depends(require("approvals.view"))):
    from markupsafe import Markup

    from app.blog import schedule
    item = ctx.db.get(ContentItem, item_id)
    if item is None or item.current_version is None or item.current_version.meta.get("type") != "blog_package":
        return _back(request, "/approvals", "Not a blog package", "error")
    v = item.current_version
    seen = ctx.db.scalar(select(AuditLog.id).where(AuditLog.action == "package.opened",
                                                   AuditLog.entity_id == str(item.id), AuditLog.actor_id == ctx.user.id,
                                                   AuditLog.detail["version"].astext == str(v.version_no)))
    if not seen:  # first open of this version by this person: starts the review-time clock
        audit.record(ctx.db, "package.opened", user=ctx.user, entity_type="content", entity_id=item.id,
                     detail={"version": v.version_no}, ip=ctx.ip)
    published = ctx.db.scalar(select(AuditLog.detail).where(AuditLog.entity_id == str(item.id),
                                                            AuditLog.action == "content.published")
                              .order_by(AuditLog.id.desc()).limit(1))
    s = get_settings()
    ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": v.title,
          "description": v.meta.get("meta_description"), "mainEntityOfPage": v.meta.get("canonical_url"),
          "author": {"@type": "Organization", "name": "CyberAscent"},
          "publisher": {"@type": "Organization", "name": "CyberAscent"},
          "image": s.live_host.rstrip("/") + next((i["path"] for i in v.meta.get("images", [])
                                                   if i["name"] == "featured"), "")}
    nxt = schedule.next_slot(ctx.db, exclude_item_id=item.id)
    et = item.scheduled_for.astimezone(schedule.tz()) if item.scheduled_for else nxt.astimezone(schedule.tz())
    live = live_v = None  # a revision: the live post and the text it replaces, for the before/after view
    if item.kind == "blog_revision":
        live = ctx.db.get(ContentItem, v.meta.get("revision_of"))
        live_v = live.current_version if live is not None else None
        if live is not None and item.status == "published":  # applied: compare with the text it replaced
            applied = ctx.db.scalar(select(ContentVersion).where(
                ContentVersion.item_id == live.id, ContentVersion.meta["revised_by_item"].as_integer() == item.id))
            if applied is not None:
                live_v = ctx.db.scalar(select(ContentVersion).where(
                    ContentVersion.item_id == live.id, ContentVersion.version_no == applied.version_no - 1)) or live_v
    slot = "as soon as approved (updates the live post in place)" if live is not None \
        else schedule.fmt_et_pt(item.scheduled_for)
    return render(ctx, request, "package.html", "approvals", item=item, v=v, html=Markup(_preview_html(item)),
                  ld=json.dumps(ld, indent=2), slot=slot, live=live, live_v=live_v,
                  next_slot=schedule.fmt_et_pt(nxt), et_date=et.strftime("%Y-%m-%d"), et_time=et.strftime("%H:%M"),
                  published=published, reasons=approvals.REJECT_REASONS)


@app.get("/media/{ref}/{name}.png")
def media(ref: str, name: str, ctx: Ctx = Depends(require("approvals.view"))):
    import re as _re

    from fastapi.responses import FileResponse, Response
    if not _re.fullmatch(r"[a-z0-9-]{3,64}", ref) or name not in ("featured", "diagram"):
        return Response(status_code=404)
    path = Path(get_settings().media_dir) / ref / f"{name}.png"
    if not path.is_file():
        return Response(status_code=404)
    return FileResponse(path, media_type="image/png")


@app.post("/approvals/{item_id}/schedule")
def reschedule(item_id: int, request: Request, date_et: str = Form(...), time_et: str = Form(...),
               csrf: str = Form(""), ctx: Ctx = Depends(require("approvals.decide"))):
    from app.blog import schedule
    check_csrf(ctx, csrf)
    try:
        when = datetime.fromisoformat(f"{date_et}T{time_et}").replace(tzinfo=schedule.tz())
    except ValueError:
        return _back(request, f"/approvals/{item_id}/package", "Enter a valid date and time", "error")
    try:
        with ctx.db.begin_nested():
            approvals.reschedule(ctx.db, item_id, when, ctx.user, ctx.ip)
    except approvals.ApprovalError as e:
        return _back(request, f"/approvals/{item_id}/package", str(e), "error")
    return _back(request, f"/approvals/{item_id}/package", f"Rescheduled to {schedule.fmt_et_pt(when)}.")


@app.post("/approvals/{item_id}/preview")
def preview_item(item_id: int, request: Request, csrf: str = Form(""),
                 ctx: Ctx = Depends(require("approvals.decide"))):  # it writes a (private) draft to the website
    """Render the package on the website as a draft and open the signed preview link (test bench locally)."""
    from fastapi.responses import RedirectResponse

    from app.connectors import website
    check_csrf(ctx, csrf)
    item = ctx.db.get(ContentItem, item_id)
    if item is None or item.channel != "blog":
        return _back(request, "/approvals", "Not a blog package", "error")
    try:
        url = website.preview(ctx.db, item)
    except (website.PublishRefused, website.PublishError) as e:
        return _back(request, f"/approvals/{item_id}/package", f"Preview failed: {e}", "error")
    return RedirectResponse(url, status_code=303)


@app.post("/approvals/{item_id}/regenerate")
def regenerate_item(item_id: int, request: Request, csrf: str = Form(""),
                    ctx: Ctx = Depends(require("approvals.decide"))):
    from app.research import topics as T
    check_csrf(ctx, csrf)
    try:
        with ctx.db.begin_nested():
            T.regenerate(ctx.db, item_id, ctx.user, ctx.ip)
    except T.TopicError as e:
        return _back(request, f"/approvals/{item_id}/package", str(e), "error")
    return _back(request, f"/approvals/{item_id}/package", "Regenerating. The agent drafts the article again from the "
                                                           "same topic; the new version appears here for review.")


@app.post("/approvals/{item_id}/unpublish")
def unpublish_item(item_id: int, request: Request, csrf: str = Form(""),
                   ctx: Ctx = Depends(require("approvals.decide"))):
    check_csrf(ctx, csrf)
    item = ctx.db.get(ContentItem, item_id)
    if item is None or item.status != "published":
        return _back(request, "/approvals", "Only published items can be unpublished", "error")
    queue.enqueue(ctx.db, "content.unpublish", f"unpublish:{item.id}:{utcnow():%Y%m%d%H%M%S}",
                  {"item_id": item.id, "by": ctx.user.email}, max_attempts=5)
    audit.record(ctx.db, "content.unpublish_requested", user=ctx.user, entity_type="content", entity_id=item.id,
                 ip=ctx.ip)
    return _back(request, f"/approvals/{item_id}/package", "Unpublish queued. The post returns to draft; nothing is "
                                                           "deleted.")


# --- Knowledge base -------------------------------------------------------------------------------------

TEMPLATES = {"courses": COURSE_COLUMNS, "claims": CLAIM_COLUMNS, "brand": BRAND_COLUMNS}


@app.get("/knowledge", response_class=HTMLResponse)
def knowledge(request: Request, ctx: Ctx = Depends(require("knowledge.view"))):
    from app.blog import templates as tpls
    return render(ctx, request, "knowledge.html", "knowledge", templates=tpls.library(),
                  templates_off=tpls.disabled(ctx.db),
                  courses=ctx.db.scalars(select(Course).order_by(
                      case((Course.review_status == "REVIEW", 0), (Course.review_status == "HOLD", 1), else_=2),
                      Course.name)).all(),
                  claims=ctx.db.scalars(select(Claim).order_by(Claim.kind, Claim.text)).all(),
                  brand=ctx.db.scalars(select(BrandSetting).order_by(BrandSetting.key)).all())


@app.get("/knowledge/template/{kind}.csv", response_class=PlainTextResponse)
def knowledge_template(kind: str, ctx: Ctx = Depends(require("knowledge.view"))):
    if kind not in TEMPLATES:
        raise Forbidden()
    examples = {
        "courses": "98,SAP FICO,ERP,REVIEW,Not recorded,Online – live instructor-led,Not explicitly recorded,"
                   "\"General ledger • Accounts receivable • Asset accounting\",,CyberAscent completion certificate,"
                   "No vendor exam claim established,https://www.cyberascent.com/course/sap-fico,Curriculum topics,"
                   "outcomes_excerpt;duration_missing,Duration missing,yes",
        "claims": "approved,Placement assistance provided,,\nbanned,100% placement guarantee,"
                  "100\\s*%\\s*(job|placement),Never promise outcomes",
        "brand": "tone_of_voice,\"Professional, confident, friendly\"\ncolour_primary,#060268",
    }
    return PlainTextResponse(",".join(TEMPLATES[kind]) + "\n" + examples[kind] + "\n", media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{kind}-template.csv"'})


@app.post("/knowledge/{kind}")
async def knowledge_upload(kind: str, request: Request, file: UploadFile = File(...), csrf: str = Form(""),
                           ctx: Ctx = Depends(require("knowledge.manage"))):
    check_csrf(ctx, csrf)
    if kind not in LOADERS:
        raise Forbidden()
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        return _back(request, "/knowledge", "File is larger than 2 MB", "error")
    try:
        with ctx.db.begin_nested():
            res = LOADERS[kind](ctx.db, raw, (file.filename or kind)[:200], ctx.user)
            changed = approvals.recheck_pending(ctx.db, ctx.user)
    except LoadError as e:
        return _back(request, "/knowledge", "Not loaded: " + " · ".join(e.problems[:4]), "error")
    except UnicodeDecodeError:
        return _back(request, "/knowledge", "Not loaded: save the sheet as “CSV UTF-8”", "error")
    return _back(request, "/knowledge", f"Loaded {res}. Re-checked pending content ({changed} changed).")


# --- Jobs -----------------------------------------------------------------------------------------------

@app.get("/jobs", response_class=HTMLResponse)
def jobs(request: Request, ctx: Ctx = Depends(require("jobs.view"))):
    from app import ops
    return render(ctx, request, "jobs.html", "jobs", stats=queue.stats(ctx.db), disk=ops.disk(),
                  dead=ctx.db.scalars(select(Job).where(Job.status == "dead").order_by(Job.id.desc())).all(),
                  recent=ctx.db.scalars(select(Job).order_by(Job.id.desc()).limit(40)).all())


@app.post("/jobs/{job_id}/replay")
def replay(job_id: int, request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("jobs.replay"))):
    check_csrf(ctx, csrf)
    try:
        queue.replay(ctx.db, job_id, ctx.user)
    except ValueError as e:
        return _back(request, "/jobs", str(e), "error")
    return _back(request, "/jobs", f"Job #{job_id} queued again.")


@app.post("/jobs/baseline")
def queue_baseline(request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("jobs.replay"))):
    check_csrf(ctx, csrf)
    stamp = utcnow().strftime("%Y%m%d%H%M")
    for s in ("gsc", "ga4"):
        queue.enqueue(ctx.db, "baseline.capture", f"baseline:{s}:{stamp}", {"source": s}, max_attempts=3)
    audit.record(ctx.db, "baseline.requested", user=ctx.user, ip=ctx.ip)
    return _back(request, "/jobs", "Refresh queued for Search Console and GA4.")


# --- Usage & spend --------------------------------------------------------------------------------------

@app.get("/usage", response_class=HTMLResponse)
def usage(request: Request, ctx: Ctx = Depends(require("usage.view"))):
    db = ctx.db
    month_start = gateway._month_start()
    per_module = []
    for m in (*gateway.MODULES, gateway.TOTAL):
        spent = gateway.month_spend(db, m)
        cap = gateway.cap_for(db, m)
        calls = db.scalar(select(func.count(ModelUsage.id)).where(
            ModelUsage.at >= month_start, *(() if m == gateway.TOTAL else (ModelUsage.module == m,)))) or 0
        per_module.append({"module": m, "spent": float(spent), "calls": calls,
                           "cap": float(cap[0]) if cap else None, "alert_pct": cap[1] if cap else None})
    daily = db.execute(select(func.date_trunc("day", ModelUsage.at).label("d"), ModelUsage.module,
                              func.count(), func.sum(ModelUsage.tokens_in + ModelUsage.tokens_out))
                       .where(ModelUsage.at >= func.now() - func.make_interval(0, 0, 0, 30))
                       .group_by("d", ModelUsage.module).order_by("d")).all()
    return render(ctx, request, "usage.html", "usage", per_module=per_module,
                  daily=[{"d": d.date().isoformat(), "module": m, "calls": c, "tokens": int(t or 0)}
                         for d, m, c, t in daily],
                  alerts=db.scalars(select(Alert).order_by(Alert.acknowledged_at.is_(None).desc(),
                                                           Alert.at.desc()).limit(30)).all(),
                  recent=db.scalars(select(ModelUsage).order_by(ModelUsage.id.desc()).limit(15)).all(),
                  provider=get_settings().model_provider, model=get_settings().model_name)


@app.post("/usage/caps")
def set_cap(request: Request, module: str = Form(...), cap: str = Form(...), alert_pct: int = Form(80),
            csrf: str = Form(""), ctx: Ctx = Depends(require("usage.manage"))):
    check_csrf(ctx, csrf)
    if module not in (*gateway.MODULES, gateway.TOTAL):
        return _back(request, "/usage", "Unknown module", "error")
    try:
        amount = Decimal(cap)
        if amount < 0 or not 1 <= alert_pct <= 100:
            raise ValueError
    except Exception:
        return _back(request, "/usage", "Enter a cap in US dollars and an alert % between 1 and 100", "error")
    row = ctx.db.get(SpendCap, module) or SpendCap(module=module)
    row.monthly_cap_usd, row.alert_at_pct = amount, alert_pct
    ctx.db.merge(row)
    audit.record(ctx.db, "spend.cap_set", user=ctx.user, detail={"module": module, "inr": str(amount),
                                                                 "alert_pct": alert_pct}, ip=ctx.ip)
    return _back(request, "/usage", f"Cap saved for {module}.")


@app.post("/alerts/{alert_id}/ack")
def ack(alert_id: int, request: Request, csrf: str = Form(""), ctx: Ctx = Depends(require("usage.view"))):
    check_csrf(ctx, csrf)
    a = ctx.db.get(Alert, alert_id)
    if a and a.acknowledged_at is None:
        a.acknowledged_at, a.acknowledged_by = utcnow(), ctx.user.id
        audit.record(ctx.db, "alert.acknowledged", user=ctx.user, entity_type="alert", entity_id=a.id, ip=ctx.ip)
    return _back(request, "/usage")


# --- Audit & users --------------------------------------------------------------------------------------

@app.get("/audit", response_class=HTMLResponse)
def audit_page(request: Request, q: str = "", ctx: Ctx = Depends(require("audit.view"))):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(200)
    if q:
        stmt = stmt.where(AuditLog.action.ilike(f"%{q}%") | AuditLog.actor_label.ilike(f"%{q}%"))
    return render(ctx, request, "audit.html", "audit", rows=ctx.db.scalars(stmt).all(), q=q)


@app.get("/users", response_class=HTMLResponse)
def users(request: Request, ctx: Ctx = Depends(require("users.manage"))):
    from app.permissions import MATRIX
    return render(ctx, request, "users.html", "users", users=ctx.db.scalars(select(User).order_by(User.id)).all(),
                  roles=ROLES, matrix=list(MATRIX))


@app.post("/users")
def create_user(request: Request, email: str = Form(...), name: str = Form(...), role: str = Form(...),
                password: str = Form(...), csrf: str = Form(""), ctx: Ctx = Depends(require("users.manage"))):
    check_csrf(ctx, csrf)
    email = email.strip().lower()
    if role not in ROLES or "@" not in email:
        return _back(request, "/users", "Check the email and role", "error")
    if ctx.db.scalar(select(User).where(User.email == email)):
        return _back(request, "/users", "A user with that email exists", "error")
    try:
        ph = hash_password(password)
    except ValueError as e:
        return _back(request, "/users", str(e), "error")
    u = User(email=email, name=name.strip()[:120], role=role, password_hash=ph)
    if role == "delivery_support":
        from datetime import timedelta
        u.access_expires_at = utcnow() + timedelta(days=14)
    ctx.db.add(u)
    ctx.db.flush()
    audit.record(ctx.db, "user.created", user=ctx.user, entity_type="user", entity_id=u.id,
                 detail={"email": email, "role": role}, ip=ctx.ip)
    return _back(request, "/users", f"Created {email}. They set up 2FA at first sign-in.")


@app.post("/users/{user_id}/{action}")
def user_action(user_id: int, action: str, request: Request, csrf: str = Form(""),
                ctx: Ctx = Depends(require("users.manage"))):
    check_csrf(ctx, csrf)
    u = ctx.db.get(User, user_id)
    if u is None or action not in ("reset-2fa", "deactivate", "activate"):
        return _back(request, "/users", "Not found", "error")
    if u.id == ctx.user.id and action == "deactivate":
        return _back(request, "/users", "You cannot deactivate yourself", "error")
    if action == "reset-2fa":
        u.totp_secret, u.totp_enabled, u.totp_last_step = None, False, None
        end_all_sessions(ctx.db, u.id)
    elif action == "deactivate":
        u.is_active = False
        end_all_sessions(ctx.db, u.id)
    else:
        u.is_active = True
    audit.record(ctx.db, f"user.{action}", user=ctx.user, entity_type="user", entity_id=u.id, ip=ctx.ip)
    return _back(request, "/users", "Done.")


# Make `can` and module list available to templates that need them.
templates.env.globals.update(can_role=can, MODULES=(*gateway.MODULES, gateway.TOTAL))


def _fmt_et_pt(when):
    from app.blog.schedule import fmt_et_pt
    return fmt_et_pt(when)


templates.env.globals["fmt_et_pt"] = _fmt_et_pt
_ = ContentVersion  # imported for templates' attribute access via relationships


# Wave 3 pages (growth agent, site health, reporting views) live in their own module; registered last because
# they use the helpers above.
from app.web import growth as _growth

app.include_router(_growth.router)
