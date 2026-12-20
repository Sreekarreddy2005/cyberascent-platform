"""Technical SEO audit (HLD SEO-02): deterministic checks over one crawl → findings.

Every finding has a stable fingerprint (check + URL + key), so a later crawl updates it instead of adding a copy,
and a finding no longer seen on a crawled URL is marked resolved. Ignored findings stay ignored. No model is used.
"""
import hashlib
import json
import re
import statistics
from collections import defaultdict
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SeoCrawl, SeoFinding, SeoPage
from app.security import utcnow
from app.seo.crawl import AI_AGENTS, page_type

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

# check → (severity, short title, what to do). The title and fix are shown to the client; keep them plain.
CHECKS: dict[str, tuple[str, str, str]] = {
    "firewall_blocked": ("critical", "The host firewall blocked the audit crawler",
                         "Whitelist the platform address in Imunify360 (deploy step 5), then re-run the audit."),
    "broken_url": ("high", "Page answers with an error",
                   "Restore the page or 301-redirect it to its replacement, and fix the links that point to it."),
    "duplicate_course": ("high", "Two URLs serve the same course",
                         "Keep one URL, 301-redirect the other to it, and link only the kept URL."),
    "duplicate_content": ("high", "Identical content on more than one URL",
                          "Pick one URL; redirect or canonicalise the others to it."),
    "noindex_in_sitemap": ("high", "Sitemap lists a page that asks not to be indexed",
                           "Remove it from the sitemap, or drop the noindex if the page should rank."),
    "canonical_broken": ("high", "Canonical points to a page that does not answer 200",
                         "Point the canonical at the page itself or at a working URL."),
    "jsonld_invalid": ("high", "Structured data is not valid JSON",
                       "Fix the JSON-LD block; invalid blocks are ignored by search engines."),
    "missing_title": ("high", "Page has no title", "Add a unique title of 30–60 characters."),
    "index_php_duplicate": ("medium", "/index.php/ URL serves a page instead of redirecting",
                            "301-redirect /index.php/… to the clean URL (a rewrite rule in .htaccess)."),
    "duplicate_title": ("medium", "Same title on several pages",
                        "Give each page its own title that names what the page offers."),
    "location_stuffed_title": ("medium", "Title lists US states instead of the page topic",
                               "Use a title that names the page's topic; location lists read as spam."),
    "missing_description": ("medium", "Page has no meta description",
                            "Add a description of 120–160 characters that states what the visitor gets."),
    "canonical_missing": ("medium", "Indexable page has no canonical tag",
                          "Add a self-referencing canonical."),
    "sitemap_redirect": ("medium", "Sitemap lists a URL that redirects", "List the final URL instead."),
    "redirect_chain": ("medium", "Redirect chain (two or more hops)", "Redirect straight to the final URL."),
    "not_in_sitemap": ("medium", "Indexable pages missing from the sitemap",
                       "Add them to sitemap.xml (with lastmod)."),
    "course_schema_missing": ("medium", "Course page has no Course structured data",
                              "Add Course JSON-LD from verified catalogue facts."),
    "course_schema_weak": ("medium", "Course structured data is thin",
                           "Use the real course description and a provider in the Course JSON-LD."),
    "h1_missing": ("medium", "Page has no H1", "Add one H1 that names the page topic."),
    "slow_response": ("medium", "Server response is slow",
                      "Server-side caching for anonymous visitors (LiteSpeed cache) would cut the wait."),
    "template_change": ("medium", "The page template changed since the last crawl",
                        "Confirm the change was intended; it may have been made outside this project."),
    "sitemap_missing": ("high", "No sitemap.xml", "Publish a sitemap and reference it in robots.txt."),
    "robots_missing": ("medium", "No robots.txt", "Publish robots.txt with the sitemap line."),
    "duplicate_description": ("low", "Same meta description on several pages", "Write one per page."),
    "title_length": ("low", "Title too short or too long", "Aim for 30–60 characters."),
    "description_length": ("low", "Description too short or too long", "Aim for 120–160 characters."),
    "h1_multiple": ("low", "More than one H1", "Keep one H1; demote the others to H2."),
    "escaped_quotes": ("low", "Title or description shows a backslash",
                       "Remove the backslash in the site admin; the site's save adds one before quote marks."),
    "orphan_page": ("low", "Sitemap pages that no crawled page links to",
                    "Link them from a related page (hub, course or blog post)."),
    "images_no_alt": ("low", "Images without alt text", "Describe each meaningful image in its alt text."),
    "thin_content": ("low", "Very little text on the page", "Add the facts a learner needs to decide."),
    "sitemap_no_lastmod": ("low", "Sitemap has no lastmod dates", "Add lastmod so changes are picked up sooner."),
    # Raised by other assessments (PageSpeed, Bing, discoverability), not by the crawl: see EXTERNAL_CHECKS.
    "cwv_field_poor": ("high", "Real visitors get a slow or unstable page (Core Web Vitals, field data)",
                       "Work through the PageSpeed opportunities listed for the page, largest savings first."),
    "lab_performance_low": ("medium", "Lighthouse performance score is low (lab test)",
                            "Work through the PageSpeed opportunities listed; field data decides."),
    "robots_blocks_search": ("critical", "robots.txt blocks a search crawler from public pages",
                             "Allow the search crawler on public pages in robots.txt."),
    "x_robots_noindex": ("high", "Server header asks search engines not to index a public page",
                         "Remove the X-Robots-Tag noindex header for this page."),
    "soft_404": ("medium", "Page answers 200 but shows a not-found or empty page",
                 "Return 404 (or 301 to the right page) instead of 200."),
    "structured_data_duplicate": ("medium", "The same structured data type appears more than once on a page",
                                  "Keep one block per type; merge or remove the duplicate."),
    "bing_not_crawled": ("low", "Bing has not crawled an important page",
                         "Make sure the page is in the sitemap and linked; IndexNow after the next change."),
    "ai_crawler_policy": ("low", "AI crawler access is not stated in robots.txt",
                          "Decide which AI assistants may read the site; write it down in robots.txt."),
}

US_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|"
             "Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|"
             "Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|"
             "North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|"
             "Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming")
STATES_RE = re.compile(rf"\b({US_STATES})\b")
WEAK_COURSE_DESC = re.compile(r"^\s*(introduction|overview|course|description)?\s*\.?\s*$", re.IGNORECASE)
THIN_WORDS = 250
SLOW_MS = 800


def fingerprint(check: str, url: str | None, key: str = "") -> str:
    return hashlib.sha256(f"{check}|{url or ''}|{key}".encode()).hexdigest()


def _norm(s: str | None) -> str:
    return " ".join((s or "").lower().split())


def _noindex(p: SeoPage) -> bool:
    return "noindex" in (p.robots_meta or "") or "noindex" in (p.x_robots or "").lower()


def _self(url: str) -> str:
    return url.rstrip("/") or url


def evaluate(crawl: SeoCrawl, pages: list[SeoPage], previous: list[SeoPage] | None = None) -> list[dict]:
    """All findings for one crawl, as dicts (check, url, key, detail, evidence). Pure: no database access."""
    out: list[dict] = []

    def add(check, url=None, key="", detail="", **evidence):
        out.append({"check": check, "url": url, "key": key, "detail": detail, "evidence": evidence})

    s = crawl.summary or {}
    if s.get("blocked"):
        add("firewall_blocked", detail=f"The crawl stopped: {s['blocked']}. {crawl.pages} page(s) were read.",
            crawled=crawl.pages)
    robots = s.get("robots") or {}
    if robots.get("status") not in (None, 200):
        add("robots_missing", detail=f"/robots.txt answered {robots.get('status')}.")
    elif robots.get("status") == 200:
        named = {ln.split(":", 1)[1].strip().lower() for ln in robots.get("lines", [])
                 if ln.lower().startswith("user-agent:")}
        stated = [a for a in AI_AGENTS[2:] if a.lower() in named]
        if not stated:
            allowed = [a for a, ok in (robots.get("agents") or {}).items() if ok]
            add("ai_crawler_policy", detail="robots.txt has one rule for every crawler; no AI assistant is named. "
                "Today all of them may read the site: " + ", ".join(allowed) + ".", allowed=allowed)
    sm = s.get("sitemap") or {}
    if sm and not sm.get("found"):
        add("sitemap_missing", detail=sm.get("error") or "/sitemap.xml was not found.")
    elif sm.get("urls") and not sm.get("lastmod"):
        add("sitemap_no_lastmod", detail=f"None of the {sm['urls']} sitemap URLs has a lastmod date.",
            count=sm["urls"])

    by_url = {p.url: p for p in pages}
    inbound: dict[str, list[str]] = defaultdict(list)
    for p in pages:
        for link in p.links or []:
            if link != p.url:
                inbound[link].append(p.url)

    # A URL that redirected carries its target's content; it is judged as a redirect, not as a page.
    ok = [p for p in pages if p.status == 200 and p.fingerprint and not p.redirects]
    indexable = [p for p in ok if not _noindex(p) and (not p.canonical or _self(p.canonical) == _self(p.url))]

    for p in pages:
        if p.error and p.status == 0:
            continue  # network trouble: not evidence of a broken page
        if p.status >= 400 and p.status not in (403, 429):
            links_in = inbound.get(p.url, [])
            add("broken_url", p.url, detail=f"Answers {p.status}. "
                + (f"Linked from {len(links_in)} page(s). " if links_in else "")
                + ("Listed in the sitemap." if p.in_sitemap else ""),
                status=p.status, linked_from=links_in[:10], in_sitemap=p.in_sitemap)
        if p.redirects:
            if p.in_sitemap:
                add("sitemap_redirect", p.url, detail=f"Redirects to {p.redirects[-1][1]}.", hops=p.redirects)
            if len(p.redirects) >= 2:
                add("redirect_chain", p.url, detail=" → ".join(f"{h[0]} {h[1]}" for h in p.redirects),
                    hops=p.redirects)
        if urlsplit(p.url).path.lower().startswith("/index.php/") and p.status == 200:
            add("index_php_duplicate", p.url, detail=f"Answers 200 (canonical: {p.canonical or 'none'}).",
                canonical=p.canonical)

    for p in ok:
        ptype = page_type(p.url)
        if not p.title:
            add("missing_title", p.url)
        else:
            if not 25 <= len(p.title) <= 65:
                add("title_length", p.url, detail=f"{len(p.title)} characters: “{p.title[:90]}”", length=len(p.title))
            states = set(STATES_RE.findall(p.title))
            if len(states) >= 2:
                add("location_stuffed_title", p.url, detail=f"“{p.title}”", states=sorted(states))
        shown = [f for f, v in (("title", p.title), ("description", p.meta_description)) if v and re.search(r"\\[\"']", v)]
        if shown:
            add("escaped_quotes", p.url, detail=f"Backslash before a quote mark in the {' and '.join(shown)}.",
                fields=shown)
        if _noindex(p):
            if p.in_sitemap:
                add("noindex_in_sitemap", p.url, detail=f"robots: {p.robots_meta or p.x_robots}")
            continue
        if not p.meta_description:
            add("missing_description", p.url)
        elif not 70 <= len(p.meta_description) <= 170:
            add("description_length", p.url, detail=f"{len(p.meta_description)} characters.",
                length=len(p.meta_description))
        if not p.canonical:
            add("canonical_missing", p.url)
        else:
            target = by_url.get(p.canonical) or by_url.get(_self(p.canonical) + "/") or by_url.get(_self(p.canonical))
            if target is not None and (target.status != 200 or target.redirects):
                add("canonical_broken", p.url, detail=f"Canonical {p.canonical} answers {target.status}"
                    + (" after a redirect" if target.redirects else "") + ".", canonical=p.canonical)
        h1 = p.h1 or []
        if not h1:
            add("h1_missing", p.url)
        elif len(h1) > 1:
            add("h1_multiple", p.url, detail=" | ".join(h[:80] for h in h1[:4]), h1=h1[:4])
        if any(e.get("error") for e in p.jsonld or []):
            add("jsonld_invalid", p.url, detail=next(e["error"] for e in p.jsonld if e.get("error")))
        if ptype == "course":
            courses = [e for e in p.jsonld or [] if "Course" in (e.get("types") or [])]
            if not courses:
                add("course_schema_missing", p.url)
            else:
                c = courses[0]
                weak = []
                if len(c.get("description") or "") < 50 or WEAK_COURSE_DESC.match(c.get("description") or ""):
                    weak.append(f"description is “{(c.get('description') or '')[:60]}”")
                if not c.get("has_provider"):
                    weak.append("no provider")
                if weak:
                    add("course_schema_weak", p.url, detail="; ".join(weak) + ".", course=c)
        if ptype in ("course", "blog_post") and (p.words or 0) < THIN_WORDS:
            add("thin_content", p.url, detail=f"{p.words or 0} words of visible text.", words=p.words)

    # Groups: one finding per group of URLs, keyed on what they share.
    def groups(key_fn, pool):
        g = defaultdict(list)
        for p in pool:
            k = key_fn(p)
            if k:
                g[k].append(p.url)
        return {k: sorted(v) for k, v in g.items() if len(v) > 1}

    for k, urls in groups(lambda p: _norm(p.title), indexable).items():
        add("duplicate_title", urls[0], key=k, detail=f"“{k[:90]}” on {len(urls)} pages.", urls=urls[:50])
    for k, urls in groups(lambda p: _norm(p.meta_description), indexable).items():
        add("duplicate_description", urls[0], key=k, detail=f"Shared by {len(urls)} pages.", urls=urls[:50])
    # Only self-canonical URLs: a 301 or a canonical to the kept URL already consolidates the copy.
    dup_text = groups(lambda p: p.text_hash if (p.words or 0) >= 50 else None, indexable)
    for k, urls in dup_text.items():
        add("duplicate_content", urls[0], key=k, detail=f"{len(urls)} URLs serve the same text: "
            + ", ".join(urlsplit(u).path for u in urls[:5]), urls=urls[:20])
    course_pages = [p for p in indexable if page_type(p.url) == "course"]
    for k, urls in groups(lambda p: _norm((p.h1 or [None])[0]) or None, course_pages).items():
        if any(set(urls) <= set(v) for v in dup_text.values()):
            continue  # already reported as identical content
        add("duplicate_course", urls[0], key=k, detail=f"“{k[:80]}” at " + ", ".join(urlsplit(u).path for u in urls),
            urls=urls)

    missing = defaultdict(list)
    for p in indexable:
        if not p.in_sitemap and page_type(p.url) in ("course", "blog_post", "home", "blog_list", "service"):
            missing[page_type(p.url)].append(p.url)
    for ptype, urls in missing.items():
        add("not_in_sitemap", None, key=ptype, detail=f"{len(urls)} {ptype.replace('_', ' ')} page(s) are not in "
            "the sitemap.", page_type=ptype, urls=sorted(urls)[:50], count=len(urls))
    orphans = sorted(p.url for p in ok if p.in_sitemap and not inbound.get(p.url) and page_type(p.url) != "home")
    if orphans:
        add("orphan_page", None, detail=f"{len(orphans)} sitemap page(s) have no link from any crawled page.",
            urls=orphans[:50], count=len(orphans))
    no_alt = sorted((p.url, p.images_no_alt) for p in ok if p.images_no_alt)
    if no_alt:
        add("images_no_alt", None, detail=f"{sum(n for _, n in no_alt)} image(s) on {len(no_alt)} page(s).",
            pages=[{"url": u, "images": n} for u, n in no_alt[:50]])

    times = sorted(p.ttfb_ms for p in ok if p.ttfb_ms)
    if len(times) >= 5:
        med = statistics.median(times)
        p75 = times[int(len(times) * 0.75)]
        if med > SLOW_MS:
            add("slow_response", None, detail=f"Median {med:.0f} ms, 75th percentile {p75} ms over {len(times)} "
                "pages (measured from the platform's location, which is not the visitor's).",
                median_ms=med, p75_ms=p75, pages=len(times))

    if previous:
        out.extend(template_changes(previous, pages))
    return out


DRIFT_KEYS = ("jsonld_types", "ga", "has_canonical", "has_description", "powered_by", "link_rels")


def template_signature(pages: list[SeoPage]) -> dict[str, dict]:
    """Per page type, the most common value of each template feature (one odd page does not count)."""
    by_type: dict[str, list[dict]] = defaultdict(list)
    for p in pages:
        if p.status == 200 and p.fingerprint:
            by_type[p.fingerprint.get("page_type") or page_type(p.url)].append(p.fingerprint)
    sig = {}
    for ptype, fps in by_type.items():
        sig[ptype] = {}
        for k in DRIFT_KEYS:
            vals = [json.dumps(f.get(k), sort_keys=True) for f in fps]
            top = max(sorted(set(vals)), key=vals.count)
            sig[ptype][k] = {"value": json.loads(top), "share": round(vals.count(top) / len(vals), 2), "n": len(fps)}
    return sig


def template_changes(before: list[SeoPage], after: list[SeoPage]) -> list[dict]:
    a, b = template_signature(before), template_signature(after)
    out = []
    for ptype in sorted(set(a) & set(b)):
        changed = {k: {"before": a[ptype][k]["value"], "after": b[ptype][k]["value"]} for k in DRIFT_KEYS
                   if a[ptype][k]["value"] != b[ptype][k]["value"] and b[ptype][k]["n"] >= 2}
        if changed:
            out.append({"check": "template_change", "url": None, "key": ptype + "|" + json.dumps(changed, sort_keys=True),
                        "detail": f"{ptype.replace('_', ' ')} pages: " + "; ".join(
                            f"{k} {v['before']} → {v['after']}" for k, v in changed.items()),
                        "evidence": {"page_type": ptype, "changed": changed}})
    return out


EXTERNAL_CHECKS = {"cwv_field_poor", "lab_performance_low", "robots_blocks_search",
                   "x_robots_noindex", "soft_404", "structured_data_duplicate", "bing_not_crawled"}


def record_external(db: Session, check: str, items: list[dict], source: str) -> dict:
    """Upsert findings raised outside the crawl (each item: url, key, detail, evidence) and resolve this check's
    earlier findings that are no longer present. Same rows, same Site health page, same tickets as crawl findings."""
    assert check in EXTERNAL_CHECKS, check
    sev, title, fix = CHECKS[check]
    now = utcnow()
    seen, new = set(), 0
    for f in items:
        fp = fingerprint(check, f.get("url"), f.get("key", ""))
        seen.add(fp)
        detail = (f.get("detail", "") + " " if f.get("detail") else "") + "Fix: " + fix
        ev = {**(f.get("evidence") or {}), "source": source}
        row = db.scalar(select(SeoFinding).where(SeoFinding.fingerprint == fp))
        if row is None:
            db.add(SeoFinding(check=check, severity=sev, url=f.get("url"), title=title, detail=detail, evidence=ev,
                              fingerprint=fp, status="open", first_seen=now, last_seen=now))
            new += 1
        else:
            row.detail, row.evidence, row.severity, row.last_seen = detail, ev, sev, now
            if row.status == "resolved":
                row.status, row.resolved_at = "open", None
    resolved = 0
    for row in db.scalars(select(SeoFinding).where(SeoFinding.check == check,
                                                   SeoFinding.status.in_(("open", "ticketed")))):
        if row.fingerprint not in seen:
            row.status, row.resolved_at = "resolved", now
            resolved += 1
    db.flush()
    return {"check": check, "open": len(seen), "new": new, "resolved": resolved}


def run(db: Session, crawl_id: int) -> dict:
    """Evaluate a crawl and store the findings. Idempotent for the same crawl."""
    crawl = db.get(SeoCrawl, crawl_id)
    pages = db.scalars(select(SeoPage).where(SeoPage.crawl_id == crawl_id)).all()
    prev_id = db.scalar(select(SeoCrawl.id).where(SeoCrawl.id < crawl_id, SeoCrawl.status == "done")
                        .order_by(SeoCrawl.id.desc()).limit(1))
    previous = db.scalars(select(SeoPage).where(SeoPage.crawl_id == prev_id)).all() if prev_id else None
    found = evaluate(crawl, pages, previous)
    now = utcnow()
    seen: set[str] = set()
    new = 0
    for f in found:
        sev, title, fix = CHECKS[f["check"]]
        fp = fingerprint(f["check"], f["url"], f["key"])
        if fp in seen:
            continue
        seen.add(fp)
        row = db.scalar(select(SeoFinding).where(SeoFinding.fingerprint == fp))
        detail = (f["detail"] + " " if f["detail"] else "") + "Fix: " + fix
        if row is None:
            db.add(SeoFinding(check=f["check"], severity=sev, url=f["url"], title=title, detail=detail,
                              evidence=f["evidence"], fingerprint=fp, status="open", first_crawl_id=crawl_id,
                              last_crawl_id=crawl_id, first_seen=now, last_seen=now))
            new += 1
        else:
            row.detail, row.evidence, row.severity, row.last_crawl_id, row.last_seen = \
                detail, f["evidence"], sev, crawl_id, now
            if row.status == "resolved":
                row.status, row.resolved_at = "open", None  # it came back
    resolved = 0
    complete = not (crawl.summary or {}).get("blocked")
    crawled = {p.url for p in pages}
    if complete:
        for row in db.scalars(select(SeoFinding).where(SeoFinding.status.in_(("open", "ticketed")))):
            if row.fingerprint in seen or row.check == "template_change" or row.check in EXTERNAL_CHECKS:
                continue
            if row.url is None or row.url in crawled:
                row.status, row.resolved_at = "resolved", now
                resolved += 1
    db.flush()
    counts: dict[str, int] = defaultdict(int)
    for f in found:
        counts[CHECKS[f["check"]][0]] += 1
    crawl.summary = {**(crawl.summary or {}), "findings": dict(counts), "new_findings": new, "resolved": resolved}
    return {"crawl": crawl_id, "findings": len(seen), "new": new, "resolved": resolved, "by_severity": dict(counts)}


def open_findings(db: Session) -> list[SeoFinding]:
    rows = db.scalars(select(SeoFinding).where(SeoFinding.status.in_(("open", "ticketed")))).all()
    return sorted(rows, key=lambda r: (SEVERITY_ORDER[r.severity], r.check, r.url or ""))
