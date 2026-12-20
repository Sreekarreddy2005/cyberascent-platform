"""Automated execution of approved SEO tickets: plan (before-snapshot in the approved version), compare-and-swap
execution, verification on the rendered page, automatic rollback, business rollback, conflicts, freeze, production
gate, IndexNow, Bing site lock, PageSpeed parsing, discoverability and monitoring. The website is a fake that
behaves like the real SEO API (local/test_api.py tests the real one)."""
import json
from datetime import timedelta
from html import escape

import pytest
from sqlalchemy import select

from app import approvals
from app.config import get_settings
from app.jobs.worker import run_one
from app.models import (
    Alert,
    AuditLog,
    ContentItem,
    IndexNowSubmission,
    Job,
    SeoChange,
    SeoFinding,
    SeoRecommendation,
)
from app.security import utcnow
from app.seo import bing, discovery, execute, indexnow, monitor, pagespeed, tickets
from tests.conftest import make_user
from tests.test_seo import build

SLUG = "actimize-training-cyberascent"


class Site:
    """The website's SEO API and pages, with the same compare-and-swap and replay rules as Api.php."""

    def __init__(self):
        self.courses = {SLUG: {"title": "Actimize", "meta_description": "Old description.", "h1": None,
                               "image_alt": None, "faq": None, "links": None, "section": None, "_name": "Actimize"},
                        "nice-actimize": {"title": "NICE Actimize", "meta_description": "x", "h1": None,
                                          "image_alt": None, "faq": None, "links": None, "section": None,
                                          "_name": "NICE Actimize"}}
        self.redirects: dict[str, str] = {}
        self.pages: dict[str, dict] = {}  # fixed pages: stored title / description (None = the page's own text)
        self.page_defaults: dict[str, dict] = {}
        self.log: dict[str, str] = {}
        self.writes = 0
        self.render_broken = False

    def _get(self, t, k, f):
        if t == "course_redirect":
            return self.redirects.get(k)
        if t == "page":
            return self.pages.setdefault(k, {"title": None, "meta_description": None})[f]
        return self.courses[k][f]

    def _set(self, t, k, f, v):
        self.writes += 1
        if t == "course_redirect":
            if v is None:
                self.redirects.pop(k, None)
            else:
                self.redirects[k] = v
        elif t == "page":
            self.pages.setdefault(k, {"title": None, "meta_description": None})[f] = v
        else:
            self.courses[k][f] = v

    def page(self, t, k):
        if t == "page":
            path = next((p for p, key in execute.STATIC_PAGES.items() if key == k), None)
            return None if path is None else {"type": t, "key": k, "path": path, "id": 1,
                                              "fields": dict(self.pages.get(k) or {"title": None,
                                                                                    "meta_description": None})}
        if t == "course_redirect":
            return {"type": t, "key": k, "path": f"/course/{k}", "fields": {"target": self.redirects.get(k)}}
        c = self.courses.get(k) if t == "course" else None
        if c is None:
            return None
        return {"type": t, "key": k, "path": f"/course/{k}", "fields": {x: y for x, y in c.items() if x[0] != "_"},
                "defaults": {"h1": c["_name"], "image_alt": "CourseImg"}}

    def change(self, b):
        if b["external_ref"] in self.log:
            return {"result": "replayed", "change": {"result": self.log[b["external_ref"]]}}
        cur = self._get(b["type"], b["key"], b["field"])
        if execute.same(cur, b["value"]):
            res = "already_applied"
        elif not execute.same(cur, b["expected"]):
            res = "conflict"
        else:
            res = "applied"
            self._set(b["type"], b["key"], b["field"], b["value"])
        self.log[b["external_ref"]] = res
        path = (self.page("page", b["key"]) or {}).get("path") if b["type"] == "page" else f"/course/{b['key']}"
        out = {"result": res, "current": self._get(b["type"], b["key"], b["field"]), "path": path}
        return {**out, "_status": 409} if res == "conflict" else out

    def html(self, path):
        if path in execute.STATIC_PAGES:
            k = execute.STATIC_PAGES[path]
            stored, own = self.pages.get(k) or {}, self.page_defaults.get(k) or {}
            t = stored.get("title") or own.get("title", "Default")
            d = stored.get("meta_description") or own.get("meta_description", "Default description")
            return 200, (f'<html><head><title>{escape(t)}</title><meta name="description" content="{escape(d)}">'
                         f"</head><body><h1>Page</h1></body></html>")
        slug = path.rsplit("/", 1)[-1]
        c = self.courses.get(slug)
        if c is None:
            return 404, "<html></html>"
        if self.render_broken:  # a cached or broken template: the page does not show stored values
            c = {**c, "title": "Stale", "h1": None, "faq": None}
        h = [f"<html><head><title>{escape(c['title'])}</title>",
             f'<meta name="description" content="{escape(c["meta_description"])}">']
        if c["faq"]:
            ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": x["q"]} for x in c["faq"]]}
            h.append(f'<script type="application/ld+json">{json.dumps(ld)}</script>')
        h.append(f'</head><body><div class="banner25"> <img src="x.jpg" alt="{escape(c["image_alt"] or "CourseImg")}">'
                 f'</div><h1>{escape(c["h1"] or c["_name"])}</h1>')
        if c["faq"]:
            h.append('<div class="ca-seo-faq">' + "".join(f"<h3>{escape(x['q'])}</h3><p>{escape(x['a'])}</p>"
                                                          for x in c["faq"]) + "</div>")
        if c["links"]:
            h.append('<div class="ca-seo-links">' + "".join(
                f'<p>{escape(x["before"])} <a href="http://bench{x["path"]}">{escape(x["anchor"])}</a>'
                f'{escape(x["after"])}</p>' for x in c["links"]) + "</div>")
        return 200, "".join(h) + "</body></html>"

    def location(self, path):
        old = path.rsplit("/", 1)[-1]
        if old in self.redirects:
            return 301, f"https://www.cyberascent.com/course/{self.redirects[old]}"
        return (200 if old in self.courses else 404), None


@pytest.fixture
def site(monkeypatch):
    s = Site()
    monkeypatch.setattr(execute, "api", lambda client=None: s)
    return s


def _ticket(db, owner, key=f"metadata:/course/{SLUG}"):
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.dedupe_key == key))
    return tickets.create_ticket(db, rec, owner)


def _approve_and_run(db, item, owner):
    approvals.approve(db, item.id, item.current_version.id, owner)
    db.commit()
    assert run_one("t")
    db.expire_all()
    return db.get(ContentItem, item.id)


# --- plan -------------------------------------------------------------------------------------------------------

def test_plan_snapshots_the_site_and_says_how_each_change_is_applied():
    s = Site()
    out = execute.plan([
        {"url": f"https://www.cyberascent.com/course/{SLUG}", "field": "title", "before": "crawl", "after": "New"},
        {"url": "https://www.cyberascent.com/", "field": "title", "before": "x", "after": "Home"},
        {"url": f"https://www.cyberascent.com/course/{SLUG}", "field": "canonical", "before": "a", "after": "b"},
        {"url": "https://www.cyberascent.com/course/dead-old", "field": "redirect_301", "before": "200",
         "after": f"https://www.cyberascent.com/course/{SLUG}"},
        {"url": "https://www.cyberascent.com/course/nice-actimize", "field": "redirect_301", "before": "200",
         "after": f"https://www.cyberascent.com/course/{SLUG}"},
        {"url": f"https://www.cyberascent.com/course/{SLUG}", "field": "faq_block", "before": None,
         "after": "<section><h3>Who is it for?</h3><p>Analysts.</p><h3>Is it live?</h3><p>Yes.</p></section>"},
        {"url": "https://www.cyberascent.com/course/nice-actimize", "field": "internal_link", "before": None,
         "after": f"https://www.cyberascent.com/course/{SLUG} | Actimize training"},
        {"url": "https://www.cyberascent.com/course/nice-actimize", "field": "internal_link", "before": None,
         "after": "https://www.cyberascent.com/course/other | Other training"},
    ], s)
    assert out[0]["exec"] == {"type": "course", "key": SLUG, "field": "title", "expected": "Actimize", "value": "New"}
    assert out[0]["before"] == "Actimize"  # what the site shows, not the crawl
    assert out[1]["exec"] == {"type": "page", "key": "home", "field": "title", "expected": None, "value": "Home",
                              "render_default": "x"}  # fixed pages: stored through the SEO API since 20 Dec
    assert "template" in out[2]["manual"]
    assert out[3]["exec"]["type"] == "course_redirect" and out[3]["exec"]["value"] == SLUG
    assert "Both URLs are live" in out[4]["manual"]
    assert out[5]["exec"]["value"] == [{"q": "Who is it for?", "a": "Analysts."}, {"q": "Is it live?", "a": "Yes."}]
    assert len(out[6]["exec"]["value"]) == 2 and out[7]["exec"] == {"same_as": 6}


def test_without_the_website_key_everything_goes_to_the_developer():
    out = execute.plan([{"url": f"https://www.cyberascent.com/course/{SLUG}", "field": "title", "before": "a",
                         "after": "b"}])
    assert "exec" not in out[0] and out[0]["manual"]


def test_production_gate_refuses_the_live_site(monkeypatch):
    from app.connectors import website
    s = get_settings()
    monkeypatch.setattr(s, "website_api_url", "https://www.cyberascent.com")
    with pytest.raises(website.PublishRefused, match="ALLOW_LIVE_SEO_EXECUTION"):
        website.Client(purpose="seo")
    monkeypatch.setattr(s, "env", "production")
    monkeypatch.setattr(s, "allow_live_publish", True)  # the publishing approval does not open SEO execution
    with pytest.raises(website.PublishRefused):
        website.Client(purpose="seo")


# --- execution --------------------------------------------------------------------------------------------------

def test_approved_ticket_is_applied_verified_recorded_and_queued_for_indexnow(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _ticket(db, owner)
    v = item.current_version
    title = next(c for c in v.meta["changes"] if c["field"] == "title")
    assert title["exec"]["expected"] == "Actimize" and "applied automatically" in v.body
    item = _approve_and_run(db, item, owner)
    assert item.status == "published"
    assert site.courses[SLUG]["title"] == title["after"]
    rows = db.scalars(select(SeoChange).where(SeoChange.item_id == item.id)).all()
    assert rows and all(r.state == "verified" and r.method == "api" and r.site_ref and r.verified_at for r in rows)
    assert all(r.baseline is not None for r in rows)
    q = db.scalars(select(IndexNowSubmission)).all()
    assert len(q) == 1 and q[0].url == f"https://www.cyberascent.com/course/{SLUG}" and q[0].status == "queued"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "seo.executed")) is not None


def test_retry_never_applies_twice(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _ticket(db, owner)
    _approve_and_run(db, item, owner)
    writes = site.writes
    db.expire_all()
    item = db.get(ContentItem, item.id)
    out = execute.run(db, item, site=site)  # the same version again (a retried job)
    assert site.writes == writes and out["verified"] >= 1


def test_page_changed_after_approval_is_a_conflict_and_nothing_is_written(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _ticket(db, owner)
    approvals.approve(db, item.id, item.current_version.id, owner)
    db.commit()
    site.courses[SLUG]["title"] = "Edited by the site maintainer"
    writes = site.writes
    run_one("t")
    db.expire_all()
    assert site.writes == writes and site.courses[SLUG]["title"] == "Edited by the site maintainer"
    assert db.get(ContentItem, item.id).status == "approved"
    assert {r.state for r in db.scalars(select(SeoChange))} == {"conflict"}
    assert db.scalar(select(Alert).where(Alert.kind == "seo_conflict")) is not None
    job = db.scalar(select(Job).where(Job.kind == "content.publish"))
    assert job.status == "succeeded" and job.result["outcome"] == "conflict"


def test_failed_verification_rolls_the_whole_ticket_back(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _ticket(db, owner)
    before = dict(site.courses[SLUG])
    site.render_broken = True
    _approve_and_run(db, item, owner)
    assert site.courses[SLUG]["title"] == before["title"]
    assert site.courses[SLUG]["meta_description"] == before["meta_description"]
    states = {r.state for r in db.scalars(select(SeoChange))}
    assert states == {"rolled_back"}
    assert db.scalar(select(Alert).where(Alert.kind == "seo_failed")) is not None
    assert db.get(ContentItem, item.id).status == "approved"


def test_business_rollback_needs_approval_and_restores_exactly(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _approve_and_run(db, _ticket(db, owner), owner)
    applied = site.courses[SLUG]["title"]
    back = tickets.create_rollback(db, item, owner)
    assert back.status == "pending" and site.courses[SLUG]["title"] == applied  # nothing happens before approval
    t = next(c for c in back.current_version.meta["changes"] if c["field"] == "title")
    assert t["exec"]["expected"] == applied and t["exec"]["value"] == "Actimize"
    db.commit()
    _approve_and_run(db, back, owner)
    assert site.courses[SLUG]["title"] == "Actimize"
    orig = db.scalars(select(SeoChange).where(SeoChange.item_id == item.id)).all()
    assert {r.state for r in orig} == {"rolled_back"}


def test_rollback_never_overwrites_a_later_change(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _approve_and_run(db, _ticket(db, owner), owner)
    back = tickets.create_rollback(db, item, owner)
    db.commit()
    site.courses[SLUG]["title"] = "The maintainer's newer title"
    _approve_and_run(db, back, owner)
    assert site.courses[SLUG]["title"] == "The maintainer's newer title"
    assert db.scalar(select(Alert).where(Alert.kind == "seo_conflict")) is not None


def test_freeze_defers_execution(db, site):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _ticket(db, owner)
    tickets.set_freeze(db, True, owner, "launch week")
    _approve_and_run(db, item, owner)
    assert site.writes == 0 and db.get(ContentItem, item.id).status == "approved"


# --- IndexNow ---------------------------------------------------------------------------------------------------

def test_indexnow_dedupes_and_simulates_unless_enabled_for_production(db, monkeypatch):
    u = "https://www.cyberascent.com/course/x"
    assert indexnow.enqueue(db, u, "fp1", "seo_change") and not indexnow.enqueue(db, u, "fp1", "seo_change")
    assert not indexnow.enqueue(db, "https://evil.example/x", "fp", "seo_change")
    out = indexnow.process(db, poster=lambda body: pytest.fail("must not send"))
    assert out["simulated"] == 1 and "off" in out["why"]
    s = get_settings()
    monkeypatch.setattr(s, "indexnow_enabled", True)
    monkeypatch.setattr(s, "env", "production")
    monkeypatch.setattr(s, "indexnow_key", "abcdef123456")
    from app.net import Fetched
    ok_file = lambda url: Fetched(url, 200, "text/plain", b"abcdef123456", {}, 1)
    indexnow.enqueue(db, u, "fp2", "seo_change")
    codes = iter([429, 202])
    out = indexnow.process(db, fetcher=ok_file, poster=lambda body: next(codes))
    row = db.scalar(select(IndexNowSubmission).where(IndexNowSubmission.fingerprint == "fp2"))
    assert row.status == "queued" and row.attempts == 1 and "retry" in row.note
    row.next_try_at = utcnow() - timedelta(seconds=1)
    indexnow.process(db, fetcher=ok_file, poster=lambda body: next(codes))
    assert row.status == "sent" and row.response_code == 202


# --- Bing ---------------------------------------------------------------------------------------------------------

def test_bing_is_locked_to_cyberascent_and_read_methods(monkeypatch):
    monkeypatch.setattr(get_settings(), "bing_webmaster_api_key", "dummy-bing-key-123456")
    with pytest.raises(bing.BingRefused):
        bing.call("SubmitUrl", fetch=lambda m, p: {})
    with pytest.raises(bing.BingRefused):
        bing.call("GetUserSites", fetch=lambda m, p: {})
    with pytest.raises(bing.BingRefused):
        bing.call("GetUrlInfo", fetch=lambda m, p: {}, url="https://baagupadu.example/")
    monkeypatch.setattr(get_settings(), "bing_site_url", "https://other.example/")
    with pytest.raises(bing.BingRefused):
        bing.call("GetQueryStats", fetch=lambda m, p: {})


def test_bing_collect_stores_a_site_report(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "bing_webmaster_api_key", "dummy-bing-key-123456")
    seen = []

    def fake(method, params):
        seen.append((method, params.get("siteUrl")))
        return {"d": {
            "GetQueryStats": [{"Query": "actimize training", "Impressions": 30, "Clicks": 2,
                               "AvgImpressionPosition": 8.0, "Date": "/Date(1797000000000)/"}],
            "GetPageStats": [], "GetRankAndTrafficStats": [], "GetCrawlStats": [], "GetCrawlIssues": [],
            "GetFeeds": [{"Url": "https://www.cyberascent.com/sitemap.xml", "Status": "Success", "UrlCount": 197}],
            "GetLinkCounts": {"TotalPages": 0},
            "GetUrlInfo": {"LastCrawledDate": "/Date(-62135596800000)/", "HttpStatus": None}}[method]}
    out = bing.collect(db, urls=["https://www.cyberascent.com/course/x"], fetch=fake)
    assert out["queries"] == 1 and out["not_crawled"] == 1
    assert all(site == "https://www.cyberascent.com/" for _, site in seen)

    def no_traffic_unknown_url(method, params):
        if method == "GetUrlInfo":
            raise bing.BingHTTPError("Bing GetUrlInfo: HTTP 400", 400)
        return {"d": [] if method != "GetLinkCounts" else {"TotalPages": 0}}
    out = bing.collect(db, urls=["https://www.cyberascent.com/course/new"], fetch=no_traffic_unknown_url)
    assert out["status"] == "ok" and out["queries"] == 0 and out["not_crawled"] == 1  # no traffic is not a failure


# --- PageSpeed ----------------------------------------------------------------------------------------------------

PSI = {
    "lighthouseResult": {"lighthouseVersion": "12.6.0", "categories": {"performance": {"score": 0.41}},
                         "audits": {"largest-contentful-paint": {"numericValue": 5210.4},
                                    "cumulative-layout-shift": {"numericValue": 0.183},
                                    "total-blocking-time": {"numericValue": 640},
                                    "server-response-time": {"numericValue": 1830},
                                    "render-blocking-resources": {"score": 0.2, "title": "Eliminate render-blocking "
                                                                  "resources", "details": {"overallSavingsMs": 1450}},
                                    "uses-text-compression": {"score": 1, "details": {"overallSavingsMs": 0}}}},
    "loadingExperience": {"origin_fallback": True, "metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 9999}}},
    "originLoadingExperience": {"overall_category": "SLOW", "metrics": {
        "LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 3900, "category": "AVERAGE"},
        "INTERACTION_TO_NEXT_PAINT": {"percentile": 180, "category": "FAST"},
        "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 12, "category": "AVERAGE"}}},
}


def test_pagespeed_keeps_lab_and_field_apart_and_never_fills_gaps():
    p = pagespeed.parse(PSI)
    assert p["score"] == 41 and p["lab"]["lcp_ms"] == 5210 and p["lab"]["cls"] == 0.183 and "inp_ms" not in p["lab"]
    assert p["field_scope"] == "origin" and p["field"]["lcp_ms"] == {"p75": 3900, "category": "AVERAGE"}
    assert p["field"]["cls"]["p75"] == 0.12 and "fcp_ms" not in p["field"]  # not reported: not invented
    assert [o["id"] for o in p["opportunities"]] == ["render-blocking-resources"]
    empty = pagespeed.parse({"lighthouseResult": {"audits": {}}})
    assert empty["field"] == {} and empty["field_scope"] is None and empty["score"] is None


def test_pagespeed_collect_caches_and_raises_findings(db, monkeypatch):
    calls = []
    url_level = {**PSI, "loadingExperience": PSI["originLoadingExperience"]}
    out = pagespeed.collect(db, urls=["https://www.cyberascent.com/"],
                            caller=lambda u, s: calls.append((u, s)) or url_level, sleep=lambda s: None)
    assert out["measured"] == 2 and out["lab_low"] == 1 and out["field_poor"] == 2
    again = pagespeed.collect(db, urls=["https://www.cyberascent.com/"], caller=lambda u, s: pytest.fail("cached"),
                              sleep=lambda s: None)
    assert again["cached"] == 2 and len(calls) == 2


# --- discoverability ----------------------------------------------------------------------------------------------

def test_robots_assessment_separates_crawler_purposes():
    r = discovery.assess_robots({"robots": {"status": 200, "lines": [
        "User-agent: GPTBot", "Disallow: /", "", "User-agent: *", "Disallow:", "",
        "Sitemap: https://www.cyberascent.com/sitemap.xml"]}}, "https://www.cyberascent.com", "/course/x")
    by = {a["agent"]: a for a in r["agents"]}
    assert not by["GPTBot"]["public_allowed"] and by["OAI-SearchBot"]["public_allowed"]
    assert by["Googlebot"]["public_allowed"] and by["GPTBot"]["purpose"] == "training"
    assert r["sitemaps"] == ["https://www.cyberascent.com/sitemap.xml"] and "/testing/" in r["private_paths_open"]


def test_discovery_report_from_the_latest_crawl(db):
    build(db)
    from app.net import Fetched
    out = discovery.assess(db, fetcher=lambda u: Fetched(u, 404, "text/html", b"", {}, 1),
                           inspect=lambda u: {"inspectionResult": {"indexStatusResult": {"verdict": "PASS"}}},
                           bing_info={})
    assert out["status"] == "ok"
    v = out["verdict"]
    assert v["llms_txt"] == "unnecessary" and v["ai_training_crawlers"] == "client_decision"
    assert v["google_index"] == "correct" and v["indexnow"] == "improve"


# --- monitoring ---------------------------------------------------------------------------------------------------

def test_monitoring_compares_later_search_numbers(db, site, monkeypatch):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _approve_and_run(db, _ticket(db, owner), owner)
    row = db.scalars(select(SeoChange).where(SeoChange.item_id == item.id, SeoChange.field == "title")).first()
    row.verified_at = utcnow() - timedelta(days=40)
    assert monitor.measure(db)["measured"] == 0  # no newer search data yet: nothing is claimed
    monkeypatch.setattr(execute, "baseline_for", lambda db_, url: {"snapshot": 999, "clicks": 9, "impressions": 400})
    assert monitor.measure(db)["measured"] >= 1
    assert row.outcome["delta_impressions"] == 400 - (row.baseline.get("impressions") or 0)


# --- dashboard ----------------------------------------------------------------------------------------------------

def test_dashboard_shows_stages_execution_speed_bing_and_indexing(db, site, monkeypatch):
    from app.models import User
    from tests.test_web import signed_in
    build(db)
    db.commit()
    c, csrf = signed_in("marketing_owner")
    owner = db.scalar(select(User).where(User.email == "marketing_owner@t.test"))
    item = _ticket(db, owner)
    db.commit()
    t = c.get(f"/growth/ticket/{item.id}").text
    assert "Waiting for approval" in t and "Automatic" in t and "Before (on the site now)" in t
    assert "Apply on (US Eastern)" in t
    r = c.post(f"/growth/ticket/{item.id}/schedule", data={"csrf": csrf, "date_et": "2099-01-05", "time_et": "09:30"})
    assert r.status_code == 303
    db.expire_all()
    assert db.get(ContentItem, item.id).scheduled_for is not None
    assert "applies Mon 05 Jan, 09:30 ET" in c.get(f"/growth/ticket/{item.id}").text
    r = c.post(f"/growth/ticket/{item.id}/schedule", data={"csrf": csrf, "date_et": "2001-01-01", "time_et": "09:00"})
    assert r.status_code == 303 and "/growth/ticket/" in r.headers["location"]
    db.get(ContentItem, item.id).scheduled_for = None
    db.commit()
    item = _approve_and_run(db, db.get(ContentItem, item.id), owner)
    t = c.get(f"/growth/ticket/{item.id}").text
    assert "Applied and verified" in t and "Measuring: baseline" in t and "Create rollback ticket" in t
    ex = c.get(f"/growth/ticket/{item.id}/export.json").json()
    assert all(ch["state"] == "verified" and ch["method"] == "api" and ch["verified_at"] for ch in ex["changes"])
    g = c.get("/growth").text
    assert "Applied and verified" in g and "Search engine notifications" in g and "Simulated" in g
    # Site health: PageSpeed (lab vs field), Bing and the discoverability verdicts.
    url_level = {**PSI, "loadingExperience": PSI["originLoadingExperience"]}
    pagespeed.collect(db, urls=["https://www.cyberascent.com/"], caller=lambda u, s: url_level, sleep=lambda s: None)
    from app.net import Fetched
    discovery.assess(db, fetcher=lambda u: Fetched(u, 404, "text/html", b"", {}, 1), inspect=lambda u: {},
                     bing_info={"https://www.cyberascent.com/": {"crawled": "2026-12-01"}})
    db.commit()
    h = c.get("/health").text
    assert "Page speed" in h and "Lab score" in h and ">41<" in h and "this page</span>" in h
    assert "Crawling and indexing" in h and "Client&#39;s decision" in h and "Model training" in h


# --- dead course URLs --------------------------------------------------------------------------------------------

def test_dead_course_slug_matching_is_conservative():
    from app.seo.opportunities import match_course_slug
    live = ["okta-iam", "data-science", "data-science-python", "aws-devops", "amazon-web-services",
            "business-analyst-training-online", "r-programming", "ai-infrastructure-engineer", "ccnp",
            "mulesoft-training-online-ndash-anypoint-platform-and-integration-course",
            "oracle-xstore-training-online-oracle-x-store-pos-course-cyber-ascent"]
    assert match_course_slug("okta", live) == "okta-iam"
    assert match_course_slug("data-science-training", live) == "data-science"
    assert match_course_slug("data-science-with-python-training", live) == "data-science-python"
    assert match_course_slug("devops-aws", live) == "aws-devops"
    assert match_course_slug("business-analyst-course", live) == "business-analyst-training-online"
    assert match_course_slug("r-programming-training", live) == "r-programming"
    assert match_course_slug("oracle-xstore", live).startswith("oracle-xstore-training")
    assert match_course_slug("mulesoft", live).startswith("mulesoft-training")
    for unclear in ("aws-training", "ai-", "ccnp-cisco-certified-network-professional-new-", "okta-iam", "ai"):
        assert match_course_slug(unclear, live) is None, unclear


def test_redirect_recommendation_for_a_dead_course_url_is_applied_automatically(db, site):
    from app.models import SeoPage
    from app.seo import opportunities
    build(db)
    crawl = db.scalar(select(SeoPage.crawl_id).limit(1))
    db.add(SeoPage(crawl_id=crawl, url="https://www.cyberascent.com/course/actimize-course", status=404))
    db.add(SeoFinding(check="broken_url", url="https://www.cyberascent.com/course/actimize-course", severity="high",
                      title="Page answers with an error", detail="Answers 404.", fingerprint="x" * 40,
                      status="open", evidence={"status": 404, "linked_from": [], "in_sitemap": False}))
    db.flush()
    opportunities.generate(db)
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.kind == "redirect"))
    assert rec is not None, "no redirect recommendation"
    assert rec.proposal["changes"][0]["after"].endswith(f"/course/{SLUG}")
    owner = make_user(db, "marketing_owner")
    item = tickets.create_ticket(db, rec, owner)
    ch = item.current_version.meta["changes"][0]
    assert ch["exec"]["type"] == "course_redirect" and ch["exec"]["value"] == SLUG
    item = _approve_and_run(db, item, owner)
    assert item.status == "published" and site.redirects["actimize-course"] == SLUG


def test_a_page_the_site_cannot_resolve_safely_goes_to_the_developer():
    """The website answers 409 for a slug used by two course rows: the change is planned as manual, with the reason."""
    class Dup(Site):
        def page(self, t, k):
            if k == SLUG:
                raise execute.PublishRefused("The website refuses automated changes to this page: More than one course "
                                             "row uses this slug.")
            return super().page(t, k)
    out = execute.plan([{"url": f"https://www.cyberascent.com/course/{SLUG}", "field": "title", "before": "a",
                         "after": "b"}], Dup())
    assert "exec" not in out[0] and "More than one course row" in out[0]["manual"]


def test_text_with_the_guarantee_wording_is_never_replaced():
    """Client decision of 8 Dec: nothing is removed from course pages, guarantee wording included."""
    from app.seo.opportunities import _Builder
    b = _Builder(None)
    kw = dict(kind="metadata", title="t", issue="i", action="a", benefit="b", effort="S", risk="low", measurement="m",
              approval="a", rollback="r", score_kw={"tier": 1})
    b.add(key="k1", target_url="u1", proposal={"changes": [
        {"url": "u1", "field": "meta_description", "before": "We provide X with a 100% placement guarantee.",
         "after": "Learn X."}]}, **kw)
    b.add(key="k2", target_url="u2", proposal={"changes": [
        {"url": "u2", "field": "meta_description", "before": "Old text.", "after": "Learn Y."}]}, **kw)
    assert "k1" not in b.recs and "k2" in b.recs and b.held_guarantee == ["u1"]
    with pytest.raises(tickets.TicketError, match="guarantee"):
        tickets._guard_guarantee([{"field": "meta_description", "before": "100% Placement GUARANTEE", "after": "x"}])


def test_fixed_page_title_is_applied_automatically_and_rolled_back_to_the_pages_own_text(db, site):
    """Home, about, contact, services...: the site shows its generic default title; the approved page-specific
    title is stored through the SEO API (page type "page") and removing it brings the page's own text back."""
    build(db)
    owner = make_user(db, "marketing_owner")
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.dedupe_key == "metadata:/"))
    before = {c["field"]: c["before"] for c in rec.proposal["changes"]}
    site.page_defaults["home"] = before
    item = tickets.create_ticket(db, rec, owner)
    ch = {c["field"]: c for c in item.current_version.meta["changes"]}
    assert ch["title"]["exec"] == {"type": "page", "key": "home", "field": "title", "expected": None,
                                   "value": ch["title"]["after"], "render_default": before["title"]}
    assert ch["title"]["before"] == before["title"]  # the reviewer sees what the page shows today
    item = _approve_and_run(db, item, owner)
    assert site.pages["home"]["title"] == ch["title"]["after"]
    rows = db.scalars(select(SeoChange).where(SeoChange.item_id == item.id)).all()
    assert {r.state for r in rows} == {"verified"}
    back = tickets.create_rollback(db, item, owner)
    t = next(c for c in back.current_version.meta["changes"] if c["field"] == "title")
    assert t["exec"]["value"] is None and t["exec"]["render_default"] == before["title"]
    db.commit()
    _approve_and_run(db, back, owner)
    assert site.pages["home"] == {"title": None, "meta_description": None}
    _status, html = site.html("/")
    assert f"<title>{escape(before['title'])}</title>" in html
    assert {r.state for r in db.scalars(select(SeoChange).where(SeoChange.item_id == item.id))} == {"rolled_back"}


def test_pages_outside_the_fixed_list_are_never_changed_automatically():
    assert execute.target_of("https://www.cyberascent.com/pricing/grade-1") is None
    assert execute.target_of("https://www.cyberascent.com/self-service.html") is None
    assert execute.target_of("https://www.cyberascent.com/") == ("page", "home")
    from app.seo.opportunities import PAGE_TITLES
    assert set(PAGE_TITLES) <= set(execute.STATIC_PAGES)


def test_text_the_website_cannot_store_is_never_planned_for_automatic_execution():
    out = execute.plan([{"url": f"https://www.cyberascent.com/course/{SLUG}", "field": "title", "before": "x",
                         "after": "Actimize \U0001F680 Training"}], Site())
    assert "exec" not in out[0] and "4-byte" in out[0]["manual"]


def test_temporary_failures_are_retried_a_bounded_number_of_times(monkeypatch):
    from app import net
    calls, waits = [], []

    def fake_fetch(url, **kw):
        calls.append(url)
        if len(calls) == 1:
            raise net.NetworkError("ssl.bing.com: ConnectTimeout")
        if len(calls) == 2:
            return net.Fetched(url, 503, "application/json", b"{}", {"retry-after": "5"})
        return net.Fetched(url, 200, "application/json", b"{}", {})
    monkeypatch.setattr(net, "fetch", fake_fetch)
    assert net.fetch_retrying("https://ssl.bing.com/x", allow={"ssl.bing.com"}, sleep=waits.append).status == 200
    assert len(calls) == 3 and waits == [2.0, 5.0]
    calls.clear()
    monkeypatch.setattr(net, "fetch", lambda url, **kw: (calls.append(url), net.Fetched(url, 503, "", b"", {}))[1])
    assert net.fetch_retrying("https://x", allow=set(), sleep=lambda s: None).status == 503 and len(calls) == 3

    def refused(url, **kw):
        calls.append(url)
        raise net.FetchError("x is not on this source's allow-list")
    calls.clear()
    monkeypatch.setattr(net, "fetch", refused)
    with pytest.raises(net.FetchError):
        net.fetch_retrying("https://x", allow=set(), sleep=lambda s: None)
    assert len(calls) == 1  # a policy refusal is never retried


def test_daily_limit_defers_new_tickets_but_never_an_approved_rollback(db, site, monkeypatch):
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _approve_and_run(db, _ticket(db, owner), owner)
    monkeypatch.setattr(get_settings(), "seo_release_daily_limit", 1)
    other = _ticket(db, owner, key="metadata:/")
    db.commit()
    approvals.approve(db, other.id, other.current_version.id, owner)
    db.commit()
    assert run_one("t")
    job = db.scalar(select(Job).where(Job.kind == "content.publish").order_by(Job.id.desc()))
    assert job.status == "queued" and job.run_after > utcnow() + timedelta(hours=1)  # deferred, nothing written
    assert site.pages.get("home", {}).get("title") is None
    back = tickets.create_rollback(db, item, owner)
    db.commit()
    _approve_and_run(db, back, owner)
    assert site.courses[SLUG]["title"] == "Actimize"  # the rollback ran the same day


def test_network_failure_mid_ticket_is_retried_and_finishes_without_double_writes(db, site):
    """The connection drops after the first change was written: the job fails (retryable), nothing is recorded as
    verified; the retry replays the first change from the website's log and applies the rest exactly once."""
    from app.connectors.website import PublishError
    build(db)
    owner = make_user(db, "marketing_owner")
    item = _ticket(db, owner)
    assert sum(1 for c in item.current_version.meta["changes"] if c.get("exec")) >= 2
    real = site.change
    state = {"n": 0}

    def flaky(b):
        state["n"] += 1
        if state["n"] == 2:
            raise PublishError("website: ConnectError")
        return real(b)
    site.change = flaky
    approvals.approve(db, item.id, item.current_version.id, owner)
    db.commit()
    assert run_one("t")
    db.expire_all()
    assert not db.scalars(select(SeoChange).where(SeoChange.item_id == item.id, SeoChange.state == "verified")).all()
    job = db.scalar(select(Job).where(Job.kind == "content.publish").order_by(Job.id.desc()))
    assert job.status == "queued" and job.attempts == 1
    writes = site.writes
    job.run_after = utcnow()
    db.commit()
    assert run_one("t")
    db.expire_all()
    assert {r.state for r in db.scalars(select(SeoChange).where(SeoChange.item_id == item.id))} == {"verified"}
    assert site.writes == writes + 1  # only the change that had not been written yet


def test_bing_missing_position_is_unknown_not_first_place():
    from app.seo import bing
    rows = [{"Query": "sap fico", "Impressions": 10, "Clicks": 1, "AvgImpressionPosition": 12},
            {"Query": "sap fico", "Impressions": 5, "Clicks": 0, "AvgImpressionPosition": None},
            {"Query": "oracle", "Impressions": 3, "Clicks": 0}]
    out = {r["key"]: r for r in bing._query_rows(rows)}
    assert out["sap fico"]["position"] == 12.0 and out["sap fico"]["impressions"] == 15
    assert out["oracle"]["position"] is None
