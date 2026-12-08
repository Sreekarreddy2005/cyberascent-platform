"""CyberAscent portal (FastAPI + Jinja). Run: uvicorn app.web.main:app"""
import json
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
from app.config import get_settings
from app.jobs import queue
from app.knowledge.loader import COURSE_COLUMNS, CLAIM_COLUMNS, BRAND_COLUMNS, LOADERS, LoadError
from app.models import (ROLES, Alert, AuditLog, BrandSetting, Claim, ContentItem, ContentVersion, Course, Job,
                        ModelUsage, SpendCap, User)
from app.permissions import can
from app.security import (authenticate, create_session, end_all_sessions, end_session, hash_password,
                          new_totp_secret, totp_uri, utcnow, verify_totp)
from app.web.auth import COOKIE, PRE_CSRF, Ctx, Forbidden, Redirect, check_csrf, client_ip, current_session, \
    get_db, require

HERE = Path(__file__).parent
app = FastAPI(title="CyberAscent Portal", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

ROLE_LABELS = {"admin": "Admin", "marketing_owner": "Marketing owner", "sales": "Sales",
               "executive": "Executive", "delivery_support": "Delivery support"}
CHANNEL_LABELS = {"linkedin": "LinkedIn", "instagram": "Instagram", "facebook": "Facebook", "reddit": "Reddit",
                  "blog": "Company blog", "whatsapp": "WhatsApp", "email": "Email"}
NAV = [
    ("overview", "Overview", "dashboard.view"),
    ("search", "Search visibility", "search.view"),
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
        kw.setdefault("badges", {"approvals": pending, "usage": alerts})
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
    resp.set_cookie(COOKIE, token, httponly=True, secure=s.cookie_secure, samesite="lax",
                    max_age=s.session_hours * 3600)


def _back(request: Request, fallback: str, msg: str | None = None, kind: str = "ok"):
    url = request.headers.get("referer") or fallback
    if not url.startswith(str(request.base_url)):
        url = fallback
    resp = RedirectResponse(url, status_code=303)
    if msg:
        resp.set_cookie("ca_flash", json.dumps({"m": msg, "k": kind}), max_age=30, httponly=True, samesite="lax")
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
                    secure=get_settings().cookie_secure)
    return resp


ERRORS = {"invalid": "Email or password is not right.",
          "locked": "Too many attempts. This account is locked for 15 minutes.",
          "expired": "This account's access period has ended. Ask an admin.",
          "csrf": "The sign-in form expired. Please try again."}


@app.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), pre_csrf: str = Form(""),
          db: Session = Depends(get_db)):
    cookie = request.cookies.get(PRE_CSRF, "")
    if not cookie or not secrets.compare_digest(cookie, pre_csrf):
        return RedirectResponse("/login?error=csrf", status_code=303)
    user, reason = authenticate(db, email, password)
    if user is None:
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
        user.totp_secret = new_totp_secret()
    qr = segno.make(totp_uri(user), error="m").svg_data_uri(scale=5, border=2)
    return templates.TemplateResponse(request, "setup_2fa.html", {
        "qr": qr, "secret": user.totp_secret, "csrf": sess.csrf_token, "error": error, "user": None, "nav": []})


@app.post("/setup-2fa")
def setup_2fa(request: Request, code: str = Form(...), csrf: str = Form(""), sess=Depends(current_session),
              db: Session = Depends(get_db)):
    if sess is None:
        return RedirectResponse("/login", status_code=303)
    if not secrets.compare_digest(csrf, sess.csrf_token):
        raise Forbidden()
    if not verify_totp(sess.user, code):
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
    if not verify_totp(sess.user, code):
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
    return render(ctx, request, "search.html", "search", ranges=analytics.RANGES, range=r,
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
    return _decide(lambda: approvals.approve(ctx.db, item_id, version_id, ctx.user, ctx.ip), ctx, request,
                   "Approved. It will publish at its scheduled time.")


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
    v = item.current_version
    try:
        with ctx.db.begin_nested():
            approvals.submit(ctx.db, external_ref=item.external_ref, module=item.module, kind=item.kind,
                             channel=item.channel, title=title.strip(), body=body.strip(), meta=v.meta if v else {},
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


# --- Knowledge base -------------------------------------------------------------------------------------

TEMPLATES = {"courses": COURSE_COLUMNS, "claims": CLAIM_COLUMNS, "brand": BRAND_COLUMNS}


@app.get("/knowledge", response_class=HTMLResponse)
def knowledge(request: Request, ctx: Ctx = Depends(require("knowledge.view"))):
    return render(ctx, request, "knowledge.html", "knowledge",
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
    return render(ctx, request, "jobs.html", "jobs", stats=queue.stats(ctx.db),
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
    caps = {c.module: c for c in db.scalars(select(SpendCap)).all()}
    for m in (*gateway.MODULES, gateway.TOTAL):
        spent = gateway.month_spend(db, m)
        cap = caps.get(m)
        calls = db.scalar(select(func.count(ModelUsage.id)).where(
            ModelUsage.at >= month_start, *(() if m == gateway.TOTAL else (ModelUsage.module == m,)))) or 0
        per_module.append({"module": m, "spent": float(spent), "calls": calls,
                           "cap": float(cap.monthly_cap_inr) if cap else None,
                           "alert_pct": cap.alert_at_pct if cap else None})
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
        return _back(request, "/usage", "Enter a cap in ₹ and an alert % between 1 and 100", "error")
    row = ctx.db.get(SpendCap, module) or SpendCap(module=module)
    row.monthly_cap_inr, row.alert_at_pct = amount, alert_pct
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
_ = ContentVersion  # imported for templates' attribute access via relationships
