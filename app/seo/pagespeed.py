"""PageSpeed Insights for the pages that matter commercially (read-only; Google fetches the live page).

Two kinds of data, never mixed:
- Lab (Lighthouse, one simulated load): performance score, LCP, FCP, TBT, CLS, Speed Index, server response time.
  INP cannot be measured in a lab; TBT is its lab stand-in.
- Field (Chrome UX Report, real Chrome users over 28 days): LCP, INP, CLS, FCP, TTFB at the 75th percentile with
  Google's good / needs-improvement / poor category. Low-traffic pages have no field data of their own: then the
  origin's (whole site) data is shown and labelled so, or nothing. Nothing is estimated or filled in.

Page selection: fixed money pages (home, all courses, book a demo, contact) plus the course and blog pages with
the most US search impressions, up to `pagespeed_max_urls`. A URL + strategy measured within `pagespeed_cache_days`
is skipped (incremental). One call every `pagespeed_delay` seconds. Free API (quota 25,000 calls a day).
"""
import json
import time
from datetime import timedelta
from urllib.parse import quote, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, net
from app.config import get_settings
from app.models import PageSpeedResult
from app.redact import redact
from app.research.collectors import Run
from app.security import utcnow

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
FIXED = ("/", "/all-courses", "/book-demo.html", "/contact-us.html", "/blog.html")
LAB = {"largest-contentful-paint": "lcp_ms", "first-contentful-paint": "fcp_ms", "total-blocking-time": "tbt_ms",
       "cumulative-layout-shift": "cls", "speed-index": "si_ms", "server-response-time": "ttfb_ms",
       "interactive": "tti_ms"}
FIELD = {"LARGEST_CONTENTFUL_PAINT_MS": "lcp_ms", "INTERACTION_TO_NEXT_PAINT": "inp_ms",
         "CUMULATIVE_LAYOUT_SHIFT_SCORE": "cls", "FIRST_CONTENTFUL_PAINT_MS": "fcp_ms",
         "EXPERIMENTAL_TIME_TO_FIRST_BYTE": "ttfb_ms"}
CORE = ("lcp_ms", "inp_ms", "cls")  # Core Web Vitals
LAB_LCP_OUTLIER_MS = 10_000


def priority_urls(db: Session, limit: int | None = None) -> list[str]:
    from app.seo import intel
    s = get_settings()
    root = s.seo_site_url.rstrip("/")
    out = [root + p if p != "/" else root + "/" for p in FIXED]
    snap = intel.latest(db)
    if snap is not None:
        ranked = sorted(intel.rows(db, snap, "page_us", "current"), key=lambda r: -(r.values.get("impressions") or 0))
        for r in ranked:
            path = urlsplit(r.key).path
            if r.key.startswith(root + "/") and (path.startswith(("/course/", "/blog-details/"))):
                out.append(r.key)
    return list(dict.fromkeys(out))[: limit or s.pagespeed_max_urls]


def parse(payload: dict) -> dict:
    lr = payload.get("lighthouseResult") or {}
    audits = lr.get("audits") or {}
    perf = ((lr.get("categories") or {}).get("performance") or {}).get("score")
    lab = {}
    for aid, name in LAB.items():
        v = (audits.get(aid) or {}).get("numericValue")
        if v is not None:
            lab[name] = round(v, 3) if name == "cls" else round(v)
    field, scope = {}, None
    for src, sc in ((payload.get("loadingExperience") or {}, "url"), (payload.get("originLoadingExperience") or {},
                                                                     "origin")):
        if src.get("origin_fallback") and sc == "url":
            continue  # the page's own data is missing: Google substituted the origin's; use the labelled copy
        metrics = src.get("metrics") or {}
        if not metrics:
            continue
        for k, name in FIELD.items():
            m = metrics.get(k)
            if m and m.get("percentile") is not None:
                p = m["percentile"]
                field[name] = {"p75": round(p / 100, 2) if name == "cls" else int(p), "category": m.get("category")}
        if field:
            scope = sc
            field["overall"] = src.get("overall_category")
            break
    opps = []
    for aid, a in audits.items():
        d = a.get("details") or {}
        saving = d.get("overallSavingsMs") or max((a.get("metricSavings") or {}).values() or [0])
        score = a.get("score")
        if score is not None and score < 0.9 and saving and saving >= 100:
            opps.append({"id": aid, "title": a.get("title"), "savings_ms": int(saving),
                         "savings_bytes": int(d.get("overallSavingsBytes") or 0)})
    opps.sort(key=lambda o: -o["savings_ms"])
    return {"score": round(perf * 100) if perf is not None else None, "lab": lab, "field": field,
            "field_scope": scope, "opportunities": opps[:8], "lighthouse": lr.get("lighthouseVersion")}


def _call(url: str, strategy: str) -> dict:
    key = get_settings().pagespeed_api_key
    q = f"{API}?url={quote(url, safe='')}&strategy={strategy}&category=PERFORMANCE&key={quote(key)}"
    # Lighthouse runs a full page load on Google's side: 20-60 s is normal, so allow longer than other calls.
    got = net.fetch_retrying(q, attempts=2, allow={"www.googleapis.com"}, accept=("application/json",),
                             max_bytes=12 * 1024 * 1024, timeout=net.httpx.Timeout(90.0, connect=8.0))
    if got.status != 200:
        try:
            msg = (json.loads(got.body).get("error") or {}).get("message", "")
        except ValueError:
            msg = ""
        raise net.FetchError(f"PageSpeed HTTP {got.status} {redact(msg)[:120]}")
    return json.loads(got.body)


def collect(db: Session, *, urls: list[str] | None = None, caller=None, sleep=time.sleep, force: bool = False) -> dict:
    s = get_settings()
    run = Run(db, "pagespeed", simulated=caller is not None)
    if not s.pagespeed_api_key and caller is None:
        run.finish("not_configured", "Set CA_PAGESPEED_API_KEY (docs/integrations.md)")
        return {"status": "not_configured"}
    urls = urls or priority_urls(db)
    fresh_after = utcnow() - timedelta(days=s.pagespeed_cache_days)
    done = skipped = 0
    first = True
    for url in urls:
        if urlsplit(url).hostname != "www.cyberascent.com":
            continue
        for strategy in ("mobile", "desktop"):
            if not force and db.scalar(select(PageSpeedResult.id).where(
                    PageSpeedResult.url == url, PageSpeedResult.strategy == strategy, PageSpeedResult.ok.is_(True),
                    PageSpeedResult.fetched_at >= fresh_after).limit(1)):
                skipped += 1
                continue
            if not first:
                sleep(s.pagespeed_delay)
            first = False
            try:
                p = parse((caller or _call)(url, strategy))
                db.add(PageSpeedResult(url=url, strategy=strategy, ok=True, **p))
                run.run.rows += 1
                done += 1
            except (net.FetchError, ValueError, KeyError) as e:
                run.problem(f"{urlsplit(url).path} {strategy}: {e}")
                db.add(PageSpeedResult(url=url, strategy=strategy, ok=False, error=redact(str(e))[:300]))
    db.flush()
    findings = refresh_findings(db)
    finished = run.finish()
    return {"status": finished.status, "measured": done, "cached": skipped, **findings}


def latest(db: Session) -> dict[tuple[str, str], PageSpeedResult]:
    out: dict[tuple[str, str], PageSpeedResult] = {}
    for r in db.scalars(select(PageSpeedResult).where(PageSpeedResult.ok.is_(True))
                        .order_by(PageSpeedResult.fetched_at)):
        out[(r.url, r.strategy)] = r
    return out


def refresh_findings(db: Session) -> dict:
    """Field data decides "poor" (real users); a low lab score is a separate, lower-severity finding."""
    from app.seo import audit as seo_audit
    poor, low = [], []
    for (url, strategy), r in latest(db).items():
        bad = {k: v for k, v in (r.field or {}).items() if k in CORE and isinstance(v, dict)
               and v.get("category") in ("SLOW", "AVERAGE")}
        if bad and r.field_scope == "url":
            poor.append({"url": url, "key": strategy,
                         "detail": f"{strategy}: " + ", ".join(f"{k.split('_')[0].upper()} {v['p75']} "
                                                              f"({'poor' if v['category'] == 'SLOW' else 'needs improvement'})"
                                                              for k, v in bad.items()) + " (real users, 75th percentile).",
                         "evidence": {"field": r.field, "opportunities": r.opportunities[:5]}})
        lcp = (r.lab or {}).get("lcp_ms")
        # Score under 50, or a lab LCP far beyond the 4 s "poor" line (an outlier even on the slow simulated phone).
        if strategy == "mobile" and ((r.score is not None and r.score < 50) or (lcp and lcp >= LAB_LCP_OUTLIER_MS)):
            low.append({"url": url, "key": strategy,
                        "detail": f"Mobile Lighthouse score {r.score}/100"
                                  + (f", largest paint {lcp / 1000:.1f}s" if lcp else "")
                                  + " (lab, one simulated load). Largest savings: " +
                                  "; ".join(f"{o['title']} (~{o['savings_ms'] / 1000:.1f}s)"
                                            for o in r.opportunities[:3]) + ".",
                        "evidence": {"lab": r.lab, "opportunities": r.opportunities[:5]}})
    a = seo_audit.record_external(db, "cwv_field_poor", poor, "pagespeed")
    b = seo_audit.record_external(db, "lab_performance_low", low, "pagespeed")
    audit.record(db, "seo.pagespeed", actor="agent:seo", detail={"field_poor": a["open"], "lab_low": b["open"]})
    return {"field_poor": a["open"], "lab_low": b["open"]}
