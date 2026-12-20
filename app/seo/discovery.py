"""Discoverability assessment: can search engines and AI systems find, fetch and index the public pages, and is
each mechanism correct, in need of work, or unnecessary? Read-only; builds on the latest crawl.

Crawler purposes are kept apart, because blocking one kind must not block another:
  search     indexes pages for a search engine's results
  ai_search  fetches pages so an AI assistant can cite them in answers (separate from training)
  user       fetches one page because a person asked an assistant to read it
  training   collects pages to train models; robots "tokens" such as Google-Extended and Applebot-Extended are
             not crawlers at all (the search crawler fetches; the token decides training use)
Recommendation: allow search, ai_search and user agents on public pages. Training is the client's policy choice
(open item); the assessment reports the current state and changes nothing.

Sources: Google Search Central (robots.txt, Google-Extended, X-Robots-Tag, soft 404, sitemaps, URL Inspection
API), Bing Webmaster guidelines and IndexNow, OpenAI / Anthropic / Perplexity / Apple crawler documentation.
llms.txt is a community proposal with no confirmed use by Google or Bing for ranking: optional, low priority.
"""
import re
from collections import Counter
from urllib import robotparser
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import net
from app.models import SeoCrawl, SeoFinding, SeoPage, SeoReport
from app.seo import audit as seo_audit
from app.seo import crawl

CRAWLERS = [  # (robots token, purpose, what it is for)
    ("Googlebot", "search", "Google Search"),
    ("Bingbot", "search", "Bing search; Bing's index also feeds Copilot and other assistants' web results"),
    ("Applebot", "search", "Siri, Spotlight and Safari suggestions"),
    ("OAI-SearchBot", "ai_search", "ChatGPT search results and citations"),
    ("Claude-SearchBot", "ai_search", "Claude search results"),
    ("PerplexityBot", "ai_search", "Perplexity's search index"),
    ("DuckAssistBot", "ai_search", "DuckDuckGo AI answers"),
    ("ChatGPT-User", "user", "a page a ChatGPT user asked to read"),
    ("Claude-User", "user", "a page a Claude user asked to read"),
    ("Perplexity-User", "user", "a page a Perplexity user asked to read"),
    ("GPTBot", "training", "OpenAI model training"),
    ("ClaudeBot", "training", "Anthropic model training"),
    ("Google-Extended", "training", "Gemini training and grounding (token; does not affect Google Search)"),
    ("Applebot-Extended", "training", "Apple model training (token)"),
    ("CCBot", "training", "Common Crawl, used to train many models"),
    ("Meta-ExternalAgent", "training", "Meta AI training"),
]
SOFT_404 = re.compile(r"\b(404|page not found|not found|no longer available|does not exist)\b", re.IGNORECASE)
SAMPLE_PATHS = ("/", "/all-courses", "/book-demo.html", "/blog.html")
PRIVATE_PATHS = ("/api/v1/health", "/testing/", "/admin")


def _robots(lines: list[str]) -> robotparser.RobotFileParser:
    rp = robotparser.RobotFileParser()
    rp.parse(lines)
    return rp


def assess_robots(summary: dict, root: str, course_sample: str | None) -> dict:
    robots = summary.get("robots") or {}
    lines = robots.get("lines") or []
    rp = _robots(lines)
    paths = list(SAMPLE_PATHS) + ([course_sample] if course_sample else [])
    agents = []
    for token, purpose, what in CRAWLERS:
        allowed = {p: rp.can_fetch(token, root + p) for p in paths}
        agents.append({"agent": token, "purpose": purpose, "what": what, "public_allowed": all(allowed.values()),
                       "blocked_paths": [p for p, ok in allowed.items() if not ok]})
    private = {p: rp.can_fetch("*", root + p) for p in PRIVATE_PATHS}
    return {"status": robots.get("status"), "lines": lines[:60], "agents": agents,
            "sitemaps": [x.split(":", 1)[1].strip() for x in lines if x.lower().startswith("sitemap:")],
            "private_paths_open": [p for p, ok in private.items() if ok],
            "explicit_agents": sorted({x.split(":", 1)[1].strip() for x in lines
                                       if x.lower().startswith("user-agent:")})}


def assess(db: Session, *, fetcher=None, inspect=None, bing_info: dict | None = None) -> dict:
    """One report plus findings. `fetcher` (llms.txt) and `inspect` (Search Console URL Inspection) for tests."""
    run = db.scalar(select(SeoCrawl).where(SeoCrawl.status == "done").order_by(SeoCrawl.id.desc()).limit(1))
    if run is None:
        return {"status": "no_crawl"}
    root = crawl.site_root().rstrip("/")
    pages = db.scalars(select(SeoPage).where(SeoPage.crawl_id == run.id)).all()
    {p.url: p for p in pages}
    summary = run.summary or {}
    courses = [p for p in pages if "/course/" in p.url and p.status == 200 and not p.redirects]
    rep: dict = {"crawl": run.id, "pages": len(pages)}
    rep["robots"] = assess_robots(summary, root, urlsplit(courses[0].url).path if courses else None)

    # llms.txt (optional; never a ranking or citation guarantee)
    try:
        got = (fetcher or crawl.default_fetcher)(root + "/llms.txt")
        rep["llms_txt"] = {"status": got.status, "present": got.status == 200}
    except net.FetchError as e:
        rep["llms_txt"] = {"status": None, "present": False, "error": str(e)[:120]}

    # Sitemap: listed URLs must be live, final, canonical and indexable.
    in_sm = [p for p in pages if p.in_sitemap]
    bad = {"error": [], "redirect": [], "noindex": [], "canonical_elsewhere": []}
    for p in in_sm:
        if p.status >= 400 or p.status == 0:
            bad["error"].append(p.url)
        elif p.redirects or 300 <= p.status < 400:
            bad["redirect"].append(p.url)
        elif "noindex" in ((p.robots_meta or "") + (p.x_robots or "")).lower():
            bad["noindex"].append(p.url)
        elif p.canonical and p.canonical.rstrip("/") != p.url.rstrip("/"):
            bad["canonical_elsewhere"].append(p.url)
    indexable = [p for p in pages if p.status == 200 and not p.redirects
                 and "noindex" not in ((p.robots_meta or "") + (p.x_robots or "")).lower()
                 and (not p.canonical or p.canonical.rstrip("/") == p.url.rstrip("/"))]
    rep["sitemap"] = {"listed": len(in_sm), **{k: len(v) for k, v in bad.items()},
                      "samples": {k: v[:8] for k, v in bad.items() if v},
                      "indexable_not_listed": [p.url for p in indexable if not p.in_sitemap][:20],
                      "lastmod": (summary.get("sitemap") or {}).get("lastmod")}

    # Header and meta robots, soft 404s, structured data duplicates.
    xr = [p for p in pages if p.status == 200 and "noindex" in (p.x_robots or "").lower()]
    seo_audit.record_external(db, "x_robots_noindex", [
        {"url": p.url, "detail": f"X-Robots-Tag: {p.x_robots}."} for p in xr], "discovery")
    not_found_hashes = {p.text_hash for p in pages if p.status == 404 and p.text_hash}
    soft = [p for p in pages if p.status == 200 and not p.redirects and (
        (p.text_hash and p.text_hash in not_found_hashes) or
        (SOFT_404.search(p.title or "") and (p.words or 0) < 150))]
    seo_audit.record_external(db, "soft_404", [
        {"url": p.url, "detail": f"Title “{p.title}”, {p.words} words."} for p in soft], "discovery")
    dupes = []
    schema_by_type: dict[str, Counter] = {}
    for p in pages:
        if p.status != 200 or p.redirects:
            continue
        types = Counter(t for e in (p.jsonld or []) for t in (e.get("types") or []) if t and t != "ListItem")
        ptype = "course" if "/course/" in p.url else "blog" if "/blog-details/" in p.url else "other"
        schema_by_type.setdefault(ptype, Counter()).update(set(types))
        twice = sorted(t for t, n in types.items() if n > 1 and t not in ("Question", "Answer", "Offer",
                                                                           "CourseInstance", "Person"))
        if twice:
            dupes.append({"url": p.url, "key": ",".join(twice), "detail": f"Repeated: {', '.join(twice)}.",
                          "evidence": {"types": dict(types)}})
    seo_audit.record_external(db, "structured_data_duplicate", dupes, "discovery")
    rep["structured_data"] = {k: dict(v.most_common(8)) for k, v in schema_by_type.items()}
    rep["structured_data_duplicates"] = len(dupes)
    blocked = [a for a in rep["robots"]["agents"] if a["purpose"] == "search" and not a["public_allowed"]]
    seo_audit.record_external(db, "robots_blocks_search", [
        {"url": root + "/robots.txt", "key": a["agent"], "detail": f"{a['agent']} is blocked from "
                                                                     f"{', '.join(a['blocked_paths'])}."}
        for a in blocked], "discovery")

    # Google index status for priority pages (Search Console URL Inspection; read-only, 2,000 a day).
    rep["google_index"] = _inspect(db, inspect, root, courses)
    # Bing index status (from the Bing site report, if any).
    if bing_info is None:
        last = db.scalar(select(SeoReport).where(SeoReport.kind == "bing_site").order_by(SeoReport.id.desc())
                         .limit(1))
        bing_info = (last.data or {}).get("url_info", {}) if last else {}
    rep["bing_index"] = {"checked": len(bing_info), "crawled": sum(1 for v in bing_info.values() if v.get("crawled")),
                         "not_crawled": [u for u, v in bing_info.items() if not v.get("crawled")][:20]}
    from app.seo import indexnow
    rep["indexnow"] = {**indexnow.status(), "real_submission": indexnow.mode()[0]}
    rep["firewall"] = {"blocked": bool(summary.get("blocked")),
                       "note": "Our audit crawler was not challenged. The host's Imunify360 can still challenge "
                               "other machine clients; Bing crawl stats and Search Console crawl stats show "
                               "whether search crawlers get through."}
    open_checks = {f.check for f in db.scalars(select(SeoFinding).where(SeoFinding.status.in_(("open",
                                                                                                "ticketed"))))}
    rep["verdict"] = verdict(rep, open_checks)
    db.add(SeoReport(kind="discovery", data=rep))
    db.flush()
    return {"status": "ok", "verdict": {k: v["state"] for k, v in rep["verdict"].items()}}


def _inspect(db: Session, inspect, root: str, courses: list) -> dict:
    from app.seo import pagespeed
    urls = pagespeed.priority_urls(db, limit=15)
    if inspect is None:
        try:
            from app.baseline import capture
            svc = capture._service("searchconsole", "v1")
            site = capture._gsc_site(svc)

            def inspect(u):
                return svc.urlInspection().index().inspect(body={"inspectionUrl": u, "siteUrl": site}).execute()
        except Exception as e:  # noqa: BLE001 — no Google credentials (tests, a fresh install): report, don't fail
            return {"available": False, "why": f"{type(e).__name__}: {str(e)[:120]}"}
    out = {}
    for u in urls:
        try:
            r = (inspect(u) or {}).get("inspectionResult", {}).get("indexStatusResult", {})
        except Exception as e:  # noqa: BLE001 — permission or quota: recorded per URL
            out[u] = {"error": f"{type(e).__name__}: {str(e)[:100]}"}
            continue
        out[u] = {"verdict": r.get("verdict"), "coverage": r.get("coverageState"), "robots": r.get("robotsTxtState"),
                  "indexing": r.get("indexingState"), "last_crawl": r.get("lastCrawlTime"),
                  "google_canonical": r.get("googleCanonical"), "user_canonical": r.get("userCanonical")}
    ok = [v for v in out.values() if "error" not in v]
    return {"available": bool(ok), "checked": len(out), "indexed": sum(1 for v in ok if v.get("verdict") == "PASS"),
            "urls": out}


def verdict(rep: dict, open_checks: set[str]) -> dict:
    """Per mechanism: correct | improve | unnecessary | client_decision, with one line of why."""
    r = rep["robots"]
    training_open = [a["agent"] for a in r["agents"] if a["purpose"] == "training" and a["public_allowed"]]
    search_ok = all(a["public_allowed"] for a in r["agents"] if a["purpose"] in ("search", "ai_search", "user"))
    sm = rep["sitemap"]
    out = {
        "robots_txt": {"state": "correct" if search_ok and r["sitemaps"] else "improve",
                       "why": ("Every search, AI-search and user-request crawler can reach public pages; the sitemap "
                               "is declared." if search_ok else "A search or AI-search crawler is blocked.")
                       + (f" Not blocked: {', '.join(r['private_paths_open'])} (the duplicate /testing/ "
                          "application should be disallowed and removed)." if r["private_paths_open"] else "")},
        "ai_training_crawlers": {"state": "client_decision",
                                 "why": f"Allowed today: {', '.join(training_open) or 'none'}. Allowing or blocking "
                                        "training is the client's policy (open item); search visibility is not "
                                        "affected either way."},
        "llms_txt": {"state": "unnecessary" if not rep["llms_txt"]["present"] else "correct",
                     "why": "Optional: no confirmed use by Google or Bing; a short version is prepared for the client "
                            "to approve, at low priority."},
        "sitemap": {"state": "correct" if not any(sm[k] for k in ("error", "redirect", "noindex",
                                                                   "canonical_elsewhere")) else "improve",
                    "why": f"{sm['listed']} URLs listed; {sm['error']} errors, {sm['redirect']} redirects, "
                           f"{sm['noindex']} noindex, {sm['canonical_elsewhere']} canonicalised elsewhere; "
                           f"{len(sm['indexable_not_listed'])} indexable pages not listed."},
        "canonicals": {"state": "improve" if {"canonical_missing", "canonical_broken"} & open_checks else "correct",
                       "why": "From the crawl's canonical checks."},
        "meta_robots_and_headers": {"state": "improve" if "x_robots_noindex" in open_checks else "correct",
                                    "why": "No public page carries noindex in a header." if "x_robots_noindex" not in
                                    open_checks else "A public page carries noindex in a header."},
        "redirects": {"state": "improve" if {"redirect_chain", "index_php_duplicate"} & open_checks else "correct",
                      "why": "Chains and /index.php/ copies from the crawl."},
        "broken_links_and_404": {"state": "improve" if "broken_url" in open_checks else "correct",
                                 "why": "Dead course URLs that still get links or impressions can be redirected "
                                        "automatically after approval."},
        "soft_404": {"state": "improve" if "soft_404" in open_checks else "correct", "why": "Crawl text and titles."},
        "orphans": {"state": "improve" if "orphan_page" in open_checks else "correct", "why": "From the crawl."},
        "structured_data": {"state": "improve" if rep["structured_data_duplicates"] or "jsonld_invalid" in open_checks
                            else "correct",
                            "why": "Types found per page type: " + "; ".join(
                                f"{k}: {', '.join(v)}" for k, v in rep["structured_data"].items() if v)
                                   + ". The live Course/Organization markup is the maintainer's; we add none of those."},
        "google_index": {"state": "correct" if rep["google_index"].get("available") else "improve",
                         "why": (f"{rep['google_index'].get('indexed')}/{rep['google_index'].get('checked')} priority "
                                 "pages indexed (URL Inspection)." if rep["google_index"].get("available") else
                                 "URL Inspection unavailable: " + str(rep["google_index"].get("why") or
                                                                      "permission")[:120])},
        "bing_index": {"state": "correct" if rep["bing_index"]["checked"] and not rep["bing_index"]["not_crawled"]
                       else "improve",
                       "why": f"{rep['bing_index']['crawled']}/{rep['bing_index']['checked']} priority pages "
                              "crawled by Bing."},
        "indexnow": {"state": "improve" if not rep["indexnow"]["enabled"] else "correct",
                     "why": "Built and simulated locally; real submission needs a key file on the site (website "
                            "change) and production approval." if not rep["indexnow"]["enabled"] else "Key file live."},
    }
    return out
