"""Wave 3 growth agent: crawl, audit, search intelligence, opportunities, tickets (approval → release → verify →
rollback), safety controls, AI-visibility panel, campaign tags. A fake website and fake Google clients stand in for
the network; nothing here touches cyberascent.com."""
import json
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app import approvals
from app.jobs.worker import run_one
from app.models import Alert, ContentItem, Job, SeoChange, SeoFinding, SeoRecommendation, Topic
from app.net import Fetched
from app.seo import audit, crawl, geo, intel, opportunities, tickets, utm
from tests.conftest import make_user

ROOT = "https://www.cyberascent.com"
STUFFED = "Best Online IT Training in Delaware, Washington, California"


def page(title, body="", *, desc=None, canonical=None, h1=("Heading",), jsonld=None, links=(), words=300):
    head = f"<title>{title}</title>"
    if desc is not None:
        head += f'<meta name="description" content="{desc}">'
    if canonical:
        head += f'<link rel="canonical" href="{canonical}">'
    for j in jsonld or []:
        head += f'<script type="application/ld+json">{json.dumps(j)}</script>'
    head += '<script src="https://www.googletagmanager.com/gtag/js?id=G-ENJ51X9R99"></script>'
    text = body or " ".join(["learn"] * words)
    h = "".join(f"<h1>{x}</h1>" for x in h1)
    a = "".join(f'<a href="{x}">x</a>' for x in links)
    return f"<html><head>{head}</head><body>{h}<p>{text}</p>{a}</body></html>"


def site():
    course = lambda name, desc="Learn it live with an instructor.": {
        "@type": "Course", "name": name, "description": desc, "provider": {"@type": "Organization"}}
    act = page("Actimize", "Actimize course text " * 20, desc="Short", canonical=ROOT + "/course/actimize-training-cyberascent",
               h1=("NICE Actimize", "Enquire"), jsonld=[course("Actimize", "Introduction")])
    return {
        ROOT + "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow:\nSitemap: " + ROOT + "/sitemap.xml"),
        ROOT + "/sitemap.xml": (200, "application/xml", "<urlset>" + "".join(
            f"<url><loc>{ROOT}{p}</loc></url>" for p in ("/", "/course/actimize-training-cyberascent",
                                                       "/course/ab-initio-etl-training-online", "/course/collibra",
                                                       "/course/old-hold-course", "/course/actimize")) + "</urlset>"),
        ROOT + "/": (200, "text/html", page(STUFFED, desc="Live online IT training for working professionals in the "
                                                     "US. Book a demo or talk to an advisor today.",
                                           canonical=ROOT + "/", jsonld=[{"@type": "EducationalOrganization"}],
                                           links=["/course/actimize-training-cyberascent", "/course/actimize-aml-dup",
                                                  "/blog.html", "/index.php/Courses", "/broken-page",
                                                  "/course/ab-initio-etl-training-online"])),
        ROOT + "/course/actimize-training-cyberascent": (200, "text/html", act),
        ROOT + "/course/actimize-aml-dup": (200, "text/html", act.replace(
            ROOT + "/course/actimize-training-cyberascent", ROOT + "/course/actimize-aml-dup")),
        ROOT + "/course/ab-initio-etl-training-online": (200, "text/html", page(
            "Ab Initio ETL Training Online | CyberAscent", desc="x" * 130,
            canonical=ROOT + "/course/ab-initio-etl-training-online", jsonld=[course("Ab Initio")])),
        ROOT + "/course/collibra": (200, "text/html", page("Collibra Training | CyberAscent", desc="y" * 130,
                                                           canonical=ROOT + "/course/collibra",
                                                           jsonld=[course("Collibra")])),
        ROOT + "/course/old-hold-course": (200, "text/html", page("Old Hold Course", desc="z" * 120 + "\\'s course",
                                                                  canonical=ROOT + "/course/old-hold-course")),
        ROOT + "/course/actimize": (301, "", ROOT + "/course/actimize-training-cyberascent"),
        ROOT + "/blog.html": (200, "text/html", page(STUFFED, desc="w" * 130, canonical=ROOT + "/blog.html")),
        ROOT + "/index.php/Courses": (200, "text/html", page("Your cart Is Empty", desc="v" * 130,
                                                             canonical=ROOT + "/Courses")),
        ROOT + "/broken-page": (404, "text/html", "<html><title>Not found</title></html>"),
    }


class FakeSite:
    def __init__(self):
        self.pages = site()
        self.requests = []

    def __call__(self, url):
        self.requests.append(url)
        if url not in self.pages:
            return Fetched(url, 404, "text/html", b"<html></html>", {}, 5)
        status, ctype, body = self.pages[url]
        if status in (301, 302):
            return Fetched(url, status, "", b"", {"location": body}, 5, body)
        return Fetched(url, status, ctype, body.encode(), {"content-type": ctype, "x-powered-by": "CA"}, 900)

    def set_title(self, path, title):
        status, ctype, body = self.pages[ROOT + path]
        import re
        self.pages[ROOT + path] = (status, ctype, re.sub(r"<title>.*?</title>", f"<title>{title}</title>", body))


COURSES = (
    "source_id,name,category,review_status,duration,mode,certification,page_url\n"
    "1,NICE Actimize Training – AML; SAM & RCM,AML & Compliance,REVIEW,,Online – live instructor-led,"
    f"CyberAscent completion certificate,{ROOT}/course/actimize-training-cyberascent\n"
    "2,Ab Initio ETL Training Online,ETL,REVIEW,,Online – live instructor-led,CyberAscent completion certificate,"
    f"{ROOT}/course/ab-initio-etl-training-online\n"
    f"3,Collibra,Data Governance,REVIEW,,Online – live instructor-led,,{ROOT}/course/collibra\n"
    f"4,Old Hold Course,Other,HOLD,,,,{ROOT}/course/old-hold-course\n"
)


def load(db):
    from app.knowledge.loader import load_claims, load_courses
    load_courses(db, COURSES.encode(), "t.csv", None)
    load_claims(db, b"kind,text,pattern\nbanned,100% placement guarantee,100\\s*%\\s*(job|placement)\n", "t.csv",
                None)


def run_crawl(db, fake=None):
    fake = fake or FakeSite()
    return crawl.crawl(db, max_pages=50, delay=0, fetcher=fake, sleep=lambda s: None), fake


# --- fake Google clients ----------------------------------------------------------------------------------

class _Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


QP = [("actimize training", "/course/actimize-training-cyberascent", 0, 88, 25.0),
      ("oracle xstore pos training", "/course/oracle-xstore", 0, 40, 18.3),
      ("what is ab initio", "/course/ab-initio-etl-training-online", 0, 30, 12.0),
      ("cyberascent", "/", 1, 20, 1.2)]


class FakeGSC:
    def sites(self):
        return type("S", (), {"list": lambda s: _Exec({"siteEntry": [{"siteUrl": "sc-domain:cyberascent.com"}]})})()

    def searchanalytics(self):
        outer = self

        class Q:
            def query(self, siteUrl, body):
                return _Exec({"rows": outer.rows(body)})
        return Q()

    def rows(self, body):
        dims = body["dimensions"]
        if body.get("startRow"):
            return []
        r = lambda keys, c, i, p: {"keys": keys, "clicks": c, "impressions": i, "ctr": c / i if i else 0,
                                   "position": p}
        if dims == ["query", "page"]:
            return [r([q, ROOT + p], c, i, pos) for q, p, c, i, pos in QP]
        if dims == ["page"]:
            return [r([ROOT + p], c, i, pos) for _, p, c, i, pos in QP]
        if dims == ["query"]:
            return [r([q], c, i, pos) for q, _, c, i, pos in QP]
        if dims == ["country"]:
            return [r(["usa"], 1, 178, 20.0), r(["ind"], 30, 900, 15.0)]
        if dims == ["date"]:
            return [r([(date(2026, 12, 1) + timedelta(days=i)).isoformat()], 0, 10, 30.0) for i in range(5)]
        return []


class FakeGA:
    def properties(self):
        outer = self

        class P:
            def runReport(self, property, body):
                return _Exec({"rows": outer.rows([d["name"] for d in body["dimensions"]])})

            def keyEvents(self):
                return type("K", (), {"list": lambda s, parent: _Exec({"keyEvents": [{"eventName": "purchase"}]})})()
        return P()

    def rows(self, dims):
        def row(keys, **m):
            return {"dimensionValues": [{"value": k} for k in keys],
                    "metricValues": [{"value": str(v)} for v in m.values()]}
        if dims == ["landingPage", "sessionDefaultChannelGroup"]:
            return [row(["/course/actimize-training-cyberascent", "Organic Search"], s=20, e=10, k=0),
                    row(["/course/collibra", "Organic Search"], s=18, e=5, k=0),
                    row(["/", "Direct"], s=100, e=30, k=0)]
        if dims == ["pagePath", "eventName"]:
            return [row(["/course/actimize-training-cyberascent", "form_start"], c=5),
                    row(["/course/actimize-training-cyberascent", "form_submit"], c=2),
                    row(["/", "form_submit"], c=4), row(["/", "scroll"], c=50)]
        if dims == ["sessionSource", "sessionMedium"]:
            return [row(["chatgpt.com", "referral"], s=10, e=6, k=0), row(["google", "organic"], s=50, e=20, k=0)]
        if dims == ["date", "sessionSource"]:
            return [row(["20261201", "chatgpt.com"], s=3, e=2), row(["20261201", "google"], s=9, e=2)]
        if dims == ["country"]:
            return [row(["United States"], s=40, e=20)]
        if dims == ["sessionDefaultChannelGroup"]:
            return [row(["Organic Search"], s=50, e=20, k=0), row(["AI Assistant"], s=5, e=3, k=0)]
        return []


def collect(db):
    ga = FakeGA()
    return intel.collect(db, gsc=FakeGSC(), ga4=ga, admin=ga, today=date(2026, 12, 20))


# --- crawl and audit --------------------------------------------------------------------------------------

def test_crawl_reads_robots_sitemap_redirects_and_pages(db):
    run, fake = run_crawl(db)
    assert run.status == "done" and run.pages >= 10
    s = run.summary
    assert s["sitemap"]["urls"] == 6 and s["robots"]["agents"]["GPTBot"] is True
    pages = {p.url: p for p in run_pages(db, run)}
    assert pages[ROOT + "/course/actimize"].redirects == [[301, ROOT + "/course/actimize-training-cyberascent"]]
    assert pages[ROOT + "/broken-page"].status == 404
    act = pages[ROOT + "/course/actimize-training-cyberascent"]
    assert act.h1 == ["NICE Actimize", "Enquire"] and act.fingerprint["page_type"] == "course"
    assert act.fingerprint["ga"] == ["G-ENJ51X9R99"]
    assert all(u.startswith(ROOT) for u in fake.requests)  # never leaves the site


def run_pages(db, run):
    from app.models import SeoPage
    return db.scalars(select(SeoPage).where(SeoPage.crawl_id == run.id)).all()


def test_crawl_stops_on_firewall_challenge(db):
    fake = FakeSite()
    fake.pages[ROOT + "/"] = (403, "text/html", "<html>Imunify360 bot protection</html>")
    run, _ = run_crawl(db, fake)
    assert run.summary["blocked"] and "firewall" in run.note
    audit.run(db, run.id)
    f = db.scalar(select(SeoFinding).where(SeoFinding.check == "firewall_blocked"))
    assert f.severity == "critical"


def test_crawl_honours_robots_disallow(db):
    fake = FakeSite()
    fake.pages[ROOT + "/robots.txt"] = (200, "text/plain", "User-agent: *\nDisallow: /course/\n")
    run, _ = run_crawl(db, fake)
    assert not any("/course/" in u for u in fake.requests)
    assert run.summary["skipped_by_robots"] >= 1


def test_audit_finds_the_known_issues_and_is_idempotent(db):
    run, _ = run_crawl(db)
    first = audit.run(db, run.id)
    checks = {f.check for f in db.scalars(select(SeoFinding))}
    for c in ("broken_url", "location_stuffed_title", "duplicate_title", "duplicate_content", "h1_multiple",
              "course_schema_weak", "index_php_duplicate", "sitemap_redirect", "ai_crawler_policy",
              "sitemap_no_lastmod", "slow_response", "escaped_quotes"):
        assert c in checks, c
    again = audit.run(db, run.id)
    assert again["new"] == 0 and again["findings"] == first["findings"]


def test_redirects_and_canonicalised_copies_are_not_duplicates(db):
    fake = FakeSite()
    # A copy that already points its canonical at the kept URL is consolidated, not a duplicate.
    status, ctype, body = fake.pages[ROOT + "/course/ab-initio-etl-training-online"]
    fake.pages[ROOT + "/index.php/course/ab-initio-etl-training-online"] = (status, ctype, body)
    fake.pages[ROOT + "/"] = (200, "text/html", fake.pages[ROOT + "/"][2].replace(
        '"/broken-page"', '"/broken-page"><a href="/index.php/course/ab-initio-etl-training-online"'))
    run, _ = run_crawl(db, fake)
    audit.run(db, run.id)
    dups = db.scalars(select(SeoFinding).where(SeoFinding.check == "duplicate_content")).all()
    assert [sorted(f.evidence["urls"]) for f in dups] == [
        [ROOT + "/course/actimize-aml-dup", ROOT + "/course/actimize-training-cyberascent"]]
    # The 301 is judged as a redirect only: no page checks run on the target's copied content.
    assert not db.scalars(select(SeoFinding).where(SeoFinding.url == ROOT + "/course/actimize",
                                                   SeoFinding.check != "sitemap_redirect")).all()


def test_fixed_issue_is_resolved_and_template_change_detected(db):
    run1, fake = run_crawl(db)
    audit.run(db, run1.id)
    fake.pages[ROOT + "/broken-page"] = (200, "text/html", page("Recovered page title here", desc="q" * 130,
                                                                 canonical=ROOT + "/broken-page"))
    # Someone else changes the course template: Course JSON-LD gone from every course page.
    for k, v in list(fake.pages.items()):
        if "/course/" in k and v[0] == 200:
            fake.pages[k] = (200, v[1], v[2].replace('"@type": "Course"', '"@type": "Thing"'))
    run2, _ = run_crawl(db, fake)
    audit.run(db, run2.id)
    broken = db.scalar(select(SeoFinding).where(SeoFinding.check == "broken_url"))
    assert broken.status == "resolved"
    drift = db.scalar(select(SeoFinding).where(SeoFinding.check == "template_change"))
    assert drift is not None and "jsonld_types" in drift.detail


# --- search intelligence ----------------------------------------------------------------------------------

def test_collect_and_read_model(db):
    out = collect(db)
    assert out["qp_us_rows"] == 8  # current and previous
    us = intel.us_summary(db)
    assert us["current"]["clicks"] == 1 and us["current"]["nb_clicks"] == 0
    assert {p["name"]: p["value"] for p in us["positions"]}["11–20"] == 2
    near = intel.striking_distance(db)
    assert [r["query"] for r in near][:1] in (["oracle xstore pos training"], ["what is ab initio"])
    assert all(not r["branded"] for r in near)
    fam = {f["family"]: f for f in intel.family_demand(db)}
    assert fam["actimize"]["form_start"] == 5 and fam["actimize"]["impressions"] == 88 * 1
    ai = intel.ai_referrals(db)
    assert ai["sessions"] == 10 and ai["assistant_channel"] == 5
    assert intel.key_events(db) == ["purchase"]


# --- opportunities ----------------------------------------------------------------------------------------

def build(db):
    load(db)
    collect(db)
    run, fake = run_crawl(db)
    audit.run(db, run.id)
    opportunities.generate(db)
    db.flush()
    return fake


def test_opportunities_cover_each_kind_and_respect_course_status(db):
    build(db)
    recs = {r.dedupe_key: r for r in db.scalars(select(SeoRecommendation))}
    kinds = {r.kind for r in recs.values()}
    assert {"metadata", "consolidate", "technical", "content_gap", "aeo", "conversion", "authority"} <= kinds
    assert "metadata:/course/old-hold-course" not in recs  # HOLD courses are never promoted
    meta = recs["metadata:/course/actimize-training-cyberascent"]
    after = {c["field"]: c["after"] for c in meta.proposal["changes"]}
    assert after["title"] == "NICE Actimize Training Online | Live Instructor-Led | CyberAscent"[:60] or \
        len(after["title"]) <= 60
    assert "certificate" in after["meta_description"] and len(after["meta_description"]) <= 160
    home = recs["metadata:/"]
    assert "Delaware" not in home.proposal["changes"][0]["after"]
    gap = recs["content_gap:what is ab initio"]
    assert gap.evidence["course_id"] == 2
    cons = next(r for r in recs.values() if r.kind == "consolidate")
    assert cons.risk == "high" and cons.proposal["changes"][0]["field"] == "redirect_301"
    assert recs["conversion:key_event"].bucket == "critical"
    from app.compliance import find_price
    for r in recs.values():  # no agent copy ever carries a price or a fee
        for c in r.proposal.get("changes", []):
            assert find_price(c["after"]) is None, (r.dedupe_key, c["after"])


def test_regenerate_keeps_decisions_and_drops_stale_proposals(db):
    build(db)
    owner = make_user(db, "marketing_owner")
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.kind == "authority"))
    opportunities.dismiss(db, rec, owner, "not now")
    out = opportunities.generate(db)
    assert out["created"] == 0
    assert db.get(SeoRecommendation, rec.id).status == "dismissed"


def test_content_gap_becomes_a_gate_1_topic(db):
    build(db)
    owner = make_user(db, "marketing_owner")
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.dedupe_key == "content_gap:what is ab initio"))
    topic = opportunities.send_to_topics(db, rec, owner)
    assert topic.status == "proposed" and topic.course_ids == [2]
    assert topic.evidence["source"] == "seo_gap" and rec.status == "sent_to_topics"
    with pytest.raises(ValueError):
        opportunities.send_to_topics(db, rec, owner)


# --- tickets: approval → release → verify → rollback ------------------------------------------------------

def _meta_ticket(db, owner):
    rec = db.scalar(select(SeoRecommendation).where(
        SeoRecommendation.dedupe_key == "metadata:/course/actimize-training-cyberascent"))
    return rec, tickets.create_ticket(db, rec, owner)


def test_ticket_goes_through_approval_and_is_released_then_verified(db, monkeypatch):
    fake = build(db)
    owner = make_user(db, "marketing_owner")
    _rec, item = _meta_ticket(db, owner)
    v = item.current_version
    assert item.module == "seo" and item.status == "pending" and v.checks_passed, v.checks
    assert v.meta["changes"][0]["before"] == "Actimize" and "Actimize" not in v.body.split("Title:")[0][-5:]
    approvals.approve(db, item.id, v.id, owner)
    db.commit()
    monkeypatch.setattr(tickets, "fetch_live", fake)
    assert run_one("t")
    db.expire_all()
    item = db.get(ContentItem, item.id)
    assert item.status == "published"
    rows = db.scalars(select(SeoChange).where(SeoChange.item_id == item.id)).all()
    assert {r.state for r in rows} == {"released"} and len(rows) == 2
    assert db.scalar(select(Alert).where(Alert.kind == "seo_release")) is not None
    # The developer applies the title only.
    new_title = next(c["after"] for c in v.meta["changes"] if c["field"] == "title")
    fake.set_title("/course/actimize-training-cyberascent", new_title)
    out = tickets.verify(db, fetcher=fake, sleep=lambda s: None)
    assert out["applied"] == 1 and out["not_applied"] == 1
    # Rollback: a reverse ticket that needs approval like any other.
    back = tickets.create_rollback(db, item, owner)
    assert back.status == "pending"
    rb = {c["field"]: c for c in back.current_version.meta["changes"]}
    assert rb["title"]["after"] == "Actimize" and rb["title"]["before"] == new_title
    data = tickets.export(db, item)
    assert "Before:" in tickets.export_markdown(data) and data["changes"][0]["state"] in ("applied", "released")


def test_live_page_changed_by_someone_else_blocks_release(db, monkeypatch):
    fake = build(db)
    owner = make_user(db, "marketing_owner")
    _, item = _meta_ticket(db, owner)
    approvals.approve(db, item.id, item.current_version.id, owner)
    db.commit()
    fake.set_title("/course/actimize-training-cyberascent", "Edited by the site maintainer")
    monkeypatch.setattr(tickets, "fetch_live", fake)
    run_one("t")
    db.expire_all()
    assert db.scalar(select(SeoChange.id)) is None
    assert db.get(ContentItem, item.id).status == "approved"
    assert db.scalar(select(Alert).where(Alert.kind == "seo_conflict")) is not None
    assert db.scalar(select(Job).where(Job.kind == "content.publish")).status == "dead"


def test_freeze_and_daily_limit_defer_release(db, monkeypatch):
    fake = build(db)
    owner = make_user(db, "marketing_owner")
    _, item = _meta_ticket(db, owner)
    approvals.approve(db, item.id, item.current_version.id, owner)
    tickets.set_freeze(db, True, owner, "maintenance")
    db.commit()
    monkeypatch.setattr(tickets, "fetch_live", fake)
    run_one("t")
    db.expire_all()
    job = db.scalar(select(Job).where(Job.kind == "content.publish"))
    assert job.status == "queued" and job.attempts == 0 and db.scalar(select(SeoChange.id)) is None
    tickets.set_freeze(db, False, owner)
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "seo_release_daily_limit", 0)
    with pytest.raises(Exception) as e:
        tickets.release(db, db.get(ContentItem, item.id), fetcher=fake)
    assert "Daily limit" in str(e.value)


def test_edit_returns_ticket_to_pending_and_guards(db):
    build(db)
    owner = make_user(db, "marketing_owner")
    rec, item = _meta_ticket(db, owner)
    approvals.approve(db, item.id, item.current_version.id, owner)
    tickets.create_ticket(db, rec, owner, {0: "NICE Actimize AML Training Online | CyberAscent"})
    item = db.get(ContentItem, item.id)
    assert item.status == "pending" and item.current_version.version_no == 2
    with pytest.raises(tickets.TicketError):
        tickets.create_ticket(db, rec, owner, {0: "<script>x</script>"})
    with pytest.raises(tickets.TicketError):
        tickets.create_ticket(db, rec, owner, {0: "x" * 90})
    tech = db.scalar(select(SeoRecommendation).where(SeoRecommendation.kind == "technical"))
    with pytest.raises(tickets.TicketError):
        tickets.create_ticket(db, tech, owner, {0: "rewrite the task"})


def test_ticket_with_price_in_new_text_cannot_be_approved(db):
    build(db)
    owner = make_user(db, "marketing_owner")
    rec, item = _meta_ticket(db, owner)
    tickets.create_ticket(db, rec, owner, {0: "Actimize Training, fees from $499 | CyberAscent"})
    item = db.get(ContentItem, item.id)
    assert not item.current_version.checks_passed
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(db, item.id, item.current_version.id, owner)


def test_blast_radius_and_field_allow_list(db):
    build(db)
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.kind == "metadata"))
    with pytest.raises(tickets.TicketError):
        tickets._validate([{"url": f"{ROOT}/p{i}", "field": "title", "before": None, "after": "T"}
                           for i in range(20)])
    with pytest.raises(tickets.TicketError):
        tickets._validate([{"url": ROOT + "/", "field": "body_html", "before": None, "after": "x"}])
    with pytest.raises(tickets.TicketError):
        tickets._validate([{"url": "https://other.example/", "field": "title", "before": None, "after": "x"}])
    assert rec is not None


def test_live_state_rules():
    live = {"status": 200, "title": "New", "links": [ROOT + "/course/x"], "headings": ["Is it live?"]}
    assert tickets.live_state({"field": "title", "before": "Old", "after": "New"}, live)[0] == "applied"
    assert tickets.live_state({"field": "title", "before": "New", "after": "Next"}, live)[0] == "not_applied"
    assert tickets.live_state({"field": "title", "before": "A", "after": "B"}, live)[0] == "conflict"
    assert tickets.live_state({"field": "internal_link", "after": ROOT + "/course/x | x"}, live)[0] == "applied"
    assert tickets.live_state({"field": "faq_block", "after": "<h3>Is it live?</h3>"}, live)[0] == "applied"
    redirect = {"status": 301, "location": ROOT + "/keep"}
    assert tickets.live_state({"field": "redirect_301", "after": ROOT + "/keep"}, redirect)[0] == "applied"


# --- AI-visibility panel and campaign tags ----------------------------------------------------------------

def test_geo_panel_records_and_analyses(db):
    assert geo.load_questions(db) >= 40
    assert geo.load_questions(db) == 0
    owner = make_user(db, "marketing_owner")
    q = db.scalar(select(geo.GeoQuestion).limit(1))
    run = geo.record(db, question_id=q.id, provider="perplexity", user=owner,
                     answer="Top options: 1. CyberAscent offers live Actimize classes (https://www.cyberascent.com/"
                            "course/actimize-training-cyberascent). 2. MindMajix. See also https://www.reddit.com/r/x")
    assert run.mentioned and run.recommended and run.cited and run.competitors == ["MindMajix"]
    assert "www.reddit.com" in run.sources
    s = geo.summary(db)
    assert s["mention_rate"] == 1.0 and s["answers"] == 1
    with pytest.raises(ValueError):
        geo.record(db, question_id=q.id, provider="nope", user=owner, answer="x")
    with pytest.raises(geo.ProviderNotEnabled):
        geo.ask_via_api("perplexity", q.text)


def test_utm_standard():
    url = utm.tag(ROOT + "/course/collibra?ref=1", source="linkedin", medium="social", campaign="2027-01 collibra")
    assert url.endswith("ref=1&utm_source=linkedin&utm_medium=social&utm_campaign=2027-01-collibra")
    with pytest.raises(ValueError):
        utm.tag("https://evil.example/", source="linkedin", medium="social", campaign="2027-01-x")
    with pytest.raises(ValueError):
        utm.tag(ROOT + "/", source="linkedin", medium="social", campaign="collibra")


def test_indexnow_is_off_without_a_key():
    from app.seo import indexnow
    assert indexnow.status()["enabled"] is False
    with pytest.raises(indexnow.NotEnabled):
        indexnow.ping([ROOT + "/"])


def test_weekly_job_runs_every_stage_and_survives_google_errors(db, monkeypatch):
    from app.seo import jobs as seo_jobs
    load(db)
    fake = FakeSite()

    def boom(db_, **kw):
        raise RuntimeError("Google down")
    monkeypatch.setattr(intel, "collect", boom)
    out = seo_jobs.weekly(db, crawl_kwargs={"fetcher": fake, "sleep": lambda s: None, "delay": 0},
                          commit=db.flush)
    assert "error" in out["collect"] and out["crawl"]["pages"] > 5 and out["audit"]["findings"] > 5
    assert out["opportunities"]["total"] > 0


def test_plan_tick_schedules_the_growth_agent(monkeypatch):
    from app.config import get_settings
    from app.db import session_scope
    from app.jobs import worker
    monkeypatch.setattr(get_settings(), "blog_autoplan", False)
    monkeypatch.setattr(get_settings(), "seo_autorun", True)
    worker.plan_tick()
    worker.plan_tick()
    with session_scope() as s:
        kinds = sorted(j.kind for j in s.scalars(select(Job)))
    assert kinds == ["seo.indexnow", "seo.measure", "seo.site_intel", "seo.verify", "seo.weekly"]


def test_topic_model_unchanged_for_blog_pipeline(db):
    # The growth agent's topics use the same evidence keys the blog pipeline reads.
    build(db)
    owner = make_user(db, "marketing_owner")
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.kind == "content_gap"))
    t = opportunities.send_to_topics(db, rec, owner)
    for k in ("components", "signals", "intent", "lane", "proposed_slot", "course"):
        assert k in t.evidence
    assert db.get(Topic, t.id) is not None


# --- portal -----------------------------------------------------------------------------------------------

def test_portal_pages_with_data_and_ticket_flow(db):
    from tests.test_web import signed_in
    build(db)
    db.commit()
    c, csrf = signed_in("marketing_owner")
    for path in ("/growth", "/health", "/visibility", "/visibility/panel", "/demand", "/funnel", "/content",
                 "/nurture", "/growth?bucket=critical", "/health?severity=high"):
        r = c.get(path)
        assert r.status_code == 200, path
    rec = db.scalar(select(SeoRecommendation).where(
        SeoRecommendation.dedupe_key == "metadata:/course/actimize-training-cyberascent"))
    page_ = c.get(f"/growth/rec/{rec.id}").text
    assert "Google result today" in page_ and "Actimize" in page_
    r = c.post(f"/growth/rec/{rec.id}/ticket", data={"csrf": csrf, "after_0": "NICE Actimize AML Training | CyberAscent"})
    assert r.status_code == 303 and r.headers["location"].startswith("/growth/ticket/")
    item_id = int(r.headers["location"].rsplit("/", 1)[1])
    t = c.get(f"/growth/ticket/{item_id}").text
    assert "NICE Actimize AML Training | CyberAscent" in t and "Approve this version" in t
    md = c.get(f"/growth/ticket/{item_id}/export.md")
    assert md.status_code == 200 and "Before:" in md.text and "attachment" in md.headers["content-disposition"]
    assert c.get(f"/growth/ticket/{item_id}/export.json").json()["ticket"] == item_id
    # The generic approvals edit cannot rewrite a ticket's body (the change lives in its fields).
    r = c.post(f"/approvals/{item_id}/edit", data={"csrf": csrf, "title": "x", "body": "y"})
    assert r.status_code == 303
    with __import__("app.db", fromlist=["session_scope"]).session_scope() as s:
        assert s.get(ContentItem, item_id).current_version.body != "y"
    # Panel answer from the portal.
    q = db.scalar(select(geo.GeoQuestion).limit(1))
    r = c.post("/visibility/panel", data={"csrf": csrf, "question_id": q.id, "provider": "chatgpt",
                                          "answer": "Try MindMajix or Edureka."})
    assert r.status_code == 303


def test_portal_roles_and_csrf_on_growth_actions(db):
    from tests.test_web import signed_in
    build(db)
    db.commit()
    rec = db.scalar(select(SeoRecommendation).where(SeoRecommendation.kind == "metadata"))
    ex, ex_csrf = signed_in("executive")
    assert ex.get("/growth").status_code == 200
    assert ex.post(f"/growth/rec/{rec.id}/ticket", data={"csrf": ex_csrf}).status_code == 403
    assert ex.post("/growth/freeze", data={"csrf": ex_csrf, "on": "1"}).status_code == 403
    sales, _ = signed_in("sales")
    assert sales.get("/growth").status_code == 403 and sales.get("/funnel").status_code == 200
    admin, a_csrf = signed_in("admin")
    assert admin.post("/growth/run/audit", data={"csrf": "wrong"}).status_code == 403
    assert admin.post("/growth/run/audit", data={"csrf": a_csrf}).status_code == 303
    assert admin.post("/growth/run/audit", data={"csrf": a_csrf}).status_code == 303  # second is absorbed
    with __import__("app.db", fromlist=["session_scope"]).session_scope() as s:
        assert len(s.scalars(select(Job).where(Job.kind == "seo.audit")).all()) == 1
    # Admin manages the agent but cannot approve tickets (separation of duties).
    item = tickets.create_ticket(db, rec, make_user(db, "marketing_owner", "mo2@t.test"))
    db.commit()
    r = admin.post(f"/approvals/{item.id}/approve", data={"csrf": a_csrf, "version_id": item.current_version.id})
    assert r.status_code == 403


def test_fixed_page_copy_fits_search_limits():
    for path, (t, d) in opportunities.PAGE_TITLES.items():
        assert 30 <= len(t) <= 60 and 110 <= len(d) <= 160, path


def test_metadata_copy_keeps_what_is_sound():
    from types import SimpleNamespace

    from app.seo.opportunities import (
        core_name,
        course_title,
        missing_query_terms,
        shorten_title,
        trim_description,
    )
    xstore = SimpleNamespace(name="Oracle Xstore Training Online | Oracle X Store POS Course | Cyber Ascent",
                             category="Retail")
    # "pos" is searched, missing from the title, and in the verified course name; "salary" is not verified.
    q = [{"query": "oracle xstore pos training", "impressions": 52}, {"query": "xstore salary", "impressions": 30}]
    terms = missing_query_terms(xstore, q, "Oracle Xstore Training Online | CyberAscent")
    assert terms == ["POS"]
    assert course_title(xstore, terms) == "Oracle Xstore POS Training Online | CyberAscent"
    assert missing_query_terms(xstore, q, "Oracle Xstore Training Online | Retail POS Course | Cyber Ascent") == []
    # A long description is shortened in the client's own words, not replaced.
    long = ("Learn Oracle Xstore with retail POS concepts, store operations, configuration awareness, support "
            "scenarios, real-time examples, interview preparation, and career guidance.")
    short = trim_description(long)
    assert short == ("Learn Oracle Xstore with retail POS concepts, store operations, configuration awareness, "
                     "support scenarios, real-time examples and interview preparation.")
    assert len(short) <= 160
    assert trim_description("Fine as it is.") is None
    pbi = ("Course Overview: In this course, you will learn how to programmatically embed Power BI content by using "
           "the Power BI REST API and the Power BI client APIs, enforce row-level security (RLS) for embedded content, "
           "automate common Power BI setup ta")
    assert trim_description(pbi) is None  # sentence commas are not list items
    assert trim_description('\\"Commerce Cloud is a customizable e-commerce platform that streamlines operations and '
                            'enhances customer experiences for retailers of every size. With seamless integra') == (
        "Commerce Cloud is a customizable e-commerce platform that streamlines operations and enhances customer "
        "experiences for retailers of every size.")
    assert trim_description("x" * 200) is None  # cannot be shortened sensibly: the generated copy is used instead
    # A long title is shortened in the client's words; the vendor's capitals stay.
    assert shorten_title("ACCELQ Training Online | Codeless Automation Course | Cyber Ascent") == \
        "ACCELQ Training Online | Codeless Automation | CyberAscent"
    assert shorten_title("Tricentis Tosca Training Online | Automation Course | Cyber Ascent") == \
        "Tricentis Tosca Training Online | Automation | CyberAscent"
    assert core_name("ACCELQ Training Online | Codeless Automation Course") == "ACCELQ"
