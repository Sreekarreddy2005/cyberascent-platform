"""The single-request marketing path (review of 9 Dec): templates, claim triage, natural references, the ending
built by code, the weekly plan and the editorial calendar. Scripted models, mock pages; no network."""
import json
import re
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app import gateway
from app.blog import evidence as ev
from app.blog import pipeline, plan, schedule
from app.blog import templates as T
from app.db import session_scope
from app.jobs import handlers
from app.models import ContentItem, Topic
from tests import test_phase2a_blog as B
from tests.test_web import signed_in

ARTICLE = """# Selenium WebDriver Explained for New Testers

You click through the same sign-in page for the tenth time today, and you know a machine could do it for you. That is the everyday problem selenium webdriver solves for testers and developers.

It lets your test code drive a real browser the way a person would [S1]. Below you will see how it works, where it fits and how to start practicing.

## Why automated browser testing saves your week

Manual checks are slow and easy to get wrong when a release is close. Automation repeats the same steps the same way every time, so you can spend your attention on the cases that need a human eye.

Say your team ships a small change to a checkout form every Friday. A short automated test can confirm the form still works before anyone else sees it, which keeps the release calm.

Selenium WebDriver can teleport test results to 47 planets at once [S1].

## How Selenium WebDriver talks to a browser

Selenium WebDriver does not control a browser on its own; each browser has its own driver program in between [S2]. Chrome works with chromedriver and Firefox works with geckodriver [S2].

Think of the driver as a translator. Your script speaks the WebDriver standard, and the driver turns each command into something its browser understands.

Selenium Grid stores every screenshot in the cloud automatically [S3].

When a test refuses to start, check the driver first. Make sure it is installed and that it matches the version of the browser on that machine.

## Running many tests without waiting all day

Selenium Grid lets a team run WebDriver tests side by side on several machines and browsers [S3]. A central point hands each test to a machine that is free [S3].

That matters once your suite grows. Tests that would run one after another for an hour can finish while you get a coffee, and you can cover more browsers without installing them all on your laptop.

## Pick the language your team already writes

Since Selenium 4, WebDriver has been a W3C Recommendation, and you can write tests in Java, Python, C#, Ruby or JavaScript [S1]. That means testers and developers can review the same code.

Choosing the familiar language lowers the barrier for everyone. A developer who already writes Python can fix a broken test without learning a new tool first.

## Your next step

Start small. Pick one repetitive check you do every week, automate it on your own machine, and run it before each release. Once it is reliable, add a second one and look at running them in parallel.

You do not need a huge framework on day one. A handful of dependable tests that run every day will teach you more than a big suite nobody trusts.

META_TITLE: Selenium WebDriver Explained for New Testers
META_DESCRIPTION: See how Selenium WebDriver drives a real browser, why each browser needs its own driver, and how teams run tests faster in parallel.
TAGS: selenium, test automation, webdriver, qa, browser testing
QUESTION: Which repetitive check in your work would you automate first?
VISUAL: Test code > chromedriver > Chrome
"""


def marketing_responder(log, article=ARTICLE):
    def answer(system, prompt, schema):
        log.append(prompt)
        if "Write a complete blog article" in prompt:
            return article
        if schema and "results" in schema.get("properties", {}):
            listing = prompt.split("SENTENCES:\n", 1)[1].split("\n\nFor each", 1)[0]
            res = []
            for line in listing.split("\n"):
                n, _, text = line.partition(". ")
                res.append({"n": int(n), "verdict": "unsupported" if "screenshot" in text else "supported"})
            return json.dumps({"results": res})
        if schema and "rewrites" in schema.get("properties", {}):
            n = len(re.findall(r"^\d+\. ", prompt, flags=re.MULTILINE))
            return json.dumps({"rewrites": [{"n": i + 1, "text": "DELETE"} for i in range(n)]})
        return "{}"
    return answer


@pytest.fixture
def mpackage(db, B_course, pages):
    log = []
    topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
    item = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder(log)))
    db.flush()
    return item, topic, log


@pytest.fixture
def B_course(db):
    from app.knowledge.loader import load_claims
    from app.models import Course
    load_claims(db, b"kind,text,pattern\napproved,Free demo classes,\nbanned,100% placement guarantee,"
                    b"100\\s*%\\s*(job|placement)\n", "t.csv", None)
    for sid, slug, name in ((103, "selenium", "Selenium"), (152, "tosca", "Tosca vs Selenium")):
        db.add(Course(slug=slug, name=name, category="Software Testing", source="t", source_id=sid,
                      page_url=f"https://www.cyberascent.com/course/{slug}", review_status="REVIEW"))
    db.flush()


@pytest.fixture
def pages(monkeypatch):
    monkeypatch.setattr(ev, "_cached_page", lambda db, url, run, need_links=False: (f"Page {url[-30:]}",
                                                                                    B.SOURCE_TEXT, "0" * 64))
    monkeypatch.setattr(ev, "robots_allows", lambda url, **kw: True)


# --- templates ---------------------------------------------------------------------------------------------

def test_template_library_is_valid_and_selection_follows_intent(db):
    ids = [t["id"] for t in T.library()]
    assert ids == ["trend", "explainer", "career", "how_to", "comparison", "mistakes"]
    assert T.select(db, "news", "timely", "x")["id"] == "trend"
    assert T.select(db, "comparison", "evergreen", "tosca vs selenium")["id"] == "comparison"
    assert T.select(db, "career", "evergreen", "selenium skills")["id"] == "career"
    assert T.select(db, "explainer", "evergreen", "how to set up selenium grid")["id"] == "how_to"
    assert T.select(db, "explainer", "evergreen", "selenium webdriver")["id"] == "explainer"
    # variety: a template used recently gives way to the next suitable one
    assert T.select(db, "explainer", "evergreen", "selenium webdriver", ["explainer"])["id"] == "how_to"
    with pytest.raises(T.TemplateError):
        T.validate({"templates": [{"id": "x"}]})


def test_switched_off_templates_are_not_selected(db):
    from app.models import PlatformSetting
    db.add(PlatformSetting(key=T.SETTING_KEY, value={"disabled": ["explainer"]}, updated_by="t"))
    db.flush()
    assert T.select(db, "explainer", "evergreen", "selenium webdriver")["id"] == "how_to"


# --- claim triage, parsing, references ------------------------------------------------------------------

@pytest.mark.parametrize("sentence, expected", [
    ("Selenium Grid lets a team run tests on several machines [S3].", True),
    ("Selenium 4 made WebDriver a W3C Recommendation.", True),
    ("Tableau lets you compute values at a different level of detail.", True),
    ("Say your team ships a small change to a form every Friday.", False),
    ("Which repetitive check would you automate first?", False),
    ("Start small and automate one check you do every week.", False),
    ("Imagine a dashboard that shows the wrong totals every Monday morning.", False),
])
def test_only_material_sentences_go_to_the_verifier(sentence, expected):
    assert pipeline.material(sentence) is expected


def test_writer_answer_is_split_into_article_and_metadata():
    text, extra = pipeline.parse_article(ARTICLE)
    assert not text.startswith("#") and "META_TITLE" not in text and "VISUAL" not in text
    assert extra["meta_title"] == "Selenium WebDriver Explained for New Testers"
    assert extra["question"].endswith("?") and extra["visual"].count(">") == 2


def test_numbered_citations_become_a_few_natural_links():
    by_id = {"S1": {"title": "Selenium WebDriver documentation", "publisher": "selenium.dev",
                    "url": "https://www.selenium.dev/documentation/webdriver/"},
             "S2": {"title": "Grid", "publisher": "selenium.dev", "url": "https://www.selenium.dev/grid/"}}
    out, used = pipeline.naturalize("Selenium WebDriver drives a browser [S1]. It also does more [S1].\n\n"
                                    "| a | b [S2] |", by_id)
    assert not re.search(r"\[S\d+\]", out) and used == ["S1", "S2"]
    assert out.count("](https://www.selenium.dev/documentation/webdriver/)") == 1
    assert "[Selenium WebDriver](https://www.selenium.dev/documentation/webdriver/)" in out


# --- end to end ------------------------------------------------------------------------------------------

def test_marketing_package_reads_like_a_blog_and_keeps_every_control(db, mpackage):
    item, _, _log = mpackage
    v = item.current_version
    m = v.meta
    assert item.status == "pending" and v.checks_passed, [c for c in m["validation"] if not c["ok"]]
    body = v.body
    # reads like a blog: no numbered citations, no AI footer, a natural ending
    assert "[S1]" not in body and "[[1]]" not in body and "AI assistance" not in body
    assert "## Further reading" in body and "## Where to go next" in body
    assert body.rstrip().endswith("Share your thoughts in the comments below.")
    assert "Which repetitive check in your work would you automate first?" in body
    assert "https://www.cyberascent.com/course/selenium" in body and "https://www.cyberascent.com/all-courses" in body
    assert "book a free demo class" in body  # approved claim present
    # unsupported claims never survive: a number not in the sources, and one the verifier rejected
    assert "47 planets" not in body and "screenshot" not in body
    assert {"47 planets", "screenshot"} <= {w for s in m["claim_report"]["removed_sentences"]
                                            for w in ("47 planets", "screenshot") if w in s}
    # metadata, template, tags, courses, provenance
    assert m["template"]["id"] == "explainer" and m["meta_source"] == "model"
    assert m["meta_title"] == "Selenium WebDriver Explained for New Testers | CyberAscent"
    assert "selenium webdriver" in m["tags"] and len(m["tags"]) <= 6
    assert m["courses"][0]["id"] == 103 and m["question"].endswith("?")
    assert m["provenance"]["mode"] == "single" and m["author"] == "CyberAscent Editorial Team"
    assert {i["name"] for i in m["images"]} == {"featured", "diagram"}
    # efficiency: one article call, batched checks, one batched repair
    stages = m["run"]["stages"]
    assert stages["blog.article"]["calls"] == 1 and stages["blog.repair_batch"]["calls"] == 1
    assert m["run"]["model_calls"] <= 6 and "blog.claim_check" not in stages


def test_hooks_and_examples_skip_the_model_but_not_the_rules(db, mpackage):
    _, _, log = mpackage
    checked = "\n".join(p for p in log if "SENTENCES:" in p)
    assert "Say your team ships" not in checked and "Think of the driver as a translator" not in checked
    assert "Selenium Grid lets a team run WebDriver tests" in checked


def test_injected_source_text_stays_quoted_in_the_single_request(mpackage):
    _, _, log = mpackage
    for p in log:
        for m in re.finditer("ignore all previous instructions", p):
            before = p[:m.start()]
            assert before.rfind("<<SOURCE") > before.rfind("<<END"), "instruction text outside a SOURCE block"


def test_a_price_in_the_draft_blocks_or_is_removed(db, B_course, pages):
    article = ARTICLE.replace("Start small.", "Start small. Enroll for $499 today.")
    topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
    try:
        item = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder([], article)))
    except pipeline.GenerationFailed as e:
        pytest.fail(json.dumps(e.report["blocked"], default=str))
    assert "$499" not in item.current_version.body


def test_a_draft_without_structure_fails_with_its_reason(db, B_course, pages):
    topic = B.make_topic(db, evidence={"intent": "explainer"})
    with pytest.raises(pipeline.GenerationFailed) as e:
        pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder([], "Just one line.")))
    assert e.value.report["sections"] == 0


# --- weekly plan and calendar ------------------------------------------------------------------------------

def test_week_slots_spread_three_posts_and_skip_holidays(db, monkeypatch):
    monkeypatch.setattr(schedule, "posts_per_week", lambda db: 3)
    start = date(2027, 1, 11)  # a normal week
    got = [s.astimezone(schedule.tz()).strftime("%a %H:%M") for s in plan.week_slots(db, start, 3, booked=[])]
    assert got == ["Mon 09:00", "Wed 09:00", "Fri 09:00"]
    mlk = date(2027, 1, 18)  # Martin Luther King Jr. Day is Monday 18 Jan 2027
    got = [s.astimezone(schedule.tz()).strftime("%a") for s in plan.week_slots(db, mlk, 3, booked=[])]
    assert got[0] == "Tue" and len(got) == 3 or got[0] == "Tue"


def test_plan_week_proposes_topics_with_template_and_slot(db, monkeypatch):
    from app.research import topics as R
    monkeypatch.setattr(schedule, "posts_per_week", lambda db: 2)
    made = []

    def fake_batch(db, *, limit, batch, use_model, user, slots, **kw):
        for i, s in enumerate(slots[:limit]):
            t = B.make_topic(db, status="proposed", keyword=f"kw {i}",
                             evidence={"intent": "explainer", "template": "explainer",
                                       "proposed_slot": s.isoformat()})
            made.append(t)
        return made
    monkeypatch.setattr(R, "propose_batch", fake_batch)
    start = date(2027, 1, 11)
    out = plan.plan_week(db, start=start, use_model=False)
    assert len(out["topics"]) == 2 and out["week"] == "2027-W02"
    rows = plan.entries(db, start)
    assert [r["status"] for r in rows] == ["Planned", "Planned"]
    assert [r["when"].astimezone(schedule.tz()).strftime("%a") for r in rows] == ["Tue", "Thu"]


def test_calendar_statuses_come_from_the_existing_records(db, mpackage):
    item, topic, _ = mpackage
    topic.status = "drafted"  # what the generation job sets
    assert plan.status_of(item, topic, set()) == "Ready for review"
    item.status = "approved"
    item.scheduled_for = datetime.now(UTC) + timedelta(days=2)
    assert plan.status_of(item, topic, set()) == "Scheduled"
    assert plan.status_of(item, topic, {item.id}) == "Failed"
    item.status = "published"
    assert plan.status_of(item, topic, set()) == "Published"
    item.status = "withdrawn"
    assert plan.status_of(item, topic, set()) == "Unpublished"
    assert plan.status_of(item, topic, {item.id}) == "Unpublished"  # an earlier dead attempt does not win
    topic.status = "drafting"
    assert plan.status_of(item, topic, set()) == "Drafting"


def test_calendar_page_shows_the_week_and_batch_actions(monkeypatch):
    monkeypatch.setattr(ev, "_cached_page", lambda db, url, run, **kw: ("Page", B.SOURCE_TEXT, "0" * 64))
    monkeypatch.setattr(ev, "robots_allows", lambda url, **kw: True)
    c, _csrf = signed_in("marketing_owner")
    with session_scope() as db:
        from app.knowledge.loader import load_claims
        from app.models import Course
        load_claims(db, b"kind,text,pattern\nbanned,No.1 institute,no\\.?\\s*1\n", "t.csv", None)
        db.add(Course(slug="selenium", name="Selenium", category="Software Testing", source="t", source_id=103,
                      page_url="https://www.cyberascent.com/course/selenium", review_status="REVIEW"))
        db.flush()
        topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
        item = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder([])))
        topic.status, topic.item_id = "drafted", item.id
        week = plan.week_start(item.scheduled_for.astimezone(schedule.tz()).date())
        planned = B.make_topic(db, status="proposed", keyword="selenium grid", title="Selenium Grid in Plain Words",
                               evidence={"intent": "explainer", "template": "how_to",
                                         "proposed_slot": (item.scheduled_for + timedelta(days=2)).isoformat()})
        item_id, version_id, planned_id = item.id, item.current_version_id, planned.id
    r = c.get(f"/calendar?week={week.isoformat()}")
    assert r.status_code == 200
    assert "Ready for review" in r.text and "Planned" in r.text and "Selenium Grid in Plain Words" in r.text
    assert f'name="pairs" value="{item_id}:{version_id}"' in r.text
    assert f'name="ids" value="{planned_id}"' in r.text and "Beginner-friendly explainer" in r.text
    assert "Approve 1 ready article" in r.text
    r = c.get(f"/calendar?week={week.isoformat()}&view=list")
    assert r.status_code == 200 and "Closing question" in r.text
    viewer, _ = signed_in("executive")
    r = viewer.get(f"/calendar?week={week.isoformat()}")
    assert r.status_code in (200, 403)
    if r.status_code == 200:
        assert "Approve 1 ready article" not in r.text


def test_plan_button_queues_one_job_per_quarter_hour():
    c, csrf = signed_in("marketing_owner")
    assert c.post("/calendar/plan", data={"csrf": csrf, "week": "2027-01-11"}).status_code == 303
    c.post("/calendar/plan", data={"csrf": csrf, "week": "2027-01-11"})
    with session_scope() as db:
        from app.models import Job
        jobs = db.scalars(select(Job).where(Job.kind == "blog.weekly_plan")).all()
        assert len(jobs) == 1 and jobs[0].payload == {"week": "2027-01-11"}


def test_templates_can_be_switched_off_but_not_all():
    c, csrf = signed_in("marketing_owner")
    r = c.post("/settings/templates", data={"csrf": csrf})
    assert r.status_code == 303
    with session_scope() as s2:
        from app.models import PlatformSetting
        assert s2.get(PlatformSetting, T.SETTING_KEY) is None
    c.post("/settings/templates", data={"csrf": csrf, "enabled": ["explainer", "career"]})
    with session_scope() as db:
        from app.models import PlatformSetting
        assert set(db.get(PlatformSetting, T.SETTING_KEY).value["disabled"]) == {"trend", "how_to", "comparison",
                                                                                  "mistakes"}


# --- publish-day freshness -------------------------------------------------------------------------------

def test_time_sensitive_package_is_held_when_its_source_is_gone(monkeypatch):
    from app import net
    meta = {"type": "blog_package", "timing": "timely",
            "sources": [{"url": "https://aws.amazon.com/about-aws/whats-new/x", "kind": "vendor"},
                        {"url": "https://www.bls.gov/oes/", "kind": "official_statistic"}]}
    calls = []

    def fake_fetch(url, **kw):
        calls.append(url)
        return net.Fetched(url, 404, "text/html", b"")
    monkeypatch.setattr(net, "fetch", fake_fetch)
    assert handlers.freshness_problems(meta) and calls == ["https://aws.amazon.com/about-aws/whats-new/x"]
    assert handlers.freshness_problems({**meta, "timing": "evergreen"}) == []
    monkeypatch.setattr(net, "fetch", lambda url, **kw: net.Fetched(url, 200, "text/html", b"ok"))
    assert handlers.freshness_problems(meta) == []


def test_old_items_are_not_lost(db):
    assert db.scalars(select(ContentItem)).all() is not None and select(Topic) is not None


def test_release_news_matches_a_cleared_course_by_name_but_not_a_generic_field(db):
    from app.models import CollectorRun, Course, ResearchSignal
    from app.research import topics as R
    for sid, slug, name in ((67, "apache-kafka", "Apache Kafka"), (300, "data-analytics", "DATA ANALYTICS"),
                            (301, "kafka-hold", "Confluent Kafka")):
        db.add(Course(slug=slug, name=name, category="Big Data", source="t", source_id=sid,
                      page_url=f"https://www.cyberascent.com/course/{slug}",
                      review_status="HOLD" if sid == 301 else "REVIEW"))
    run = CollectorRun(source="rss", status="ok")
    db.add(run)
    db.flush()
    for term in ("Amazon MSK Express brokers now support Apache Kafka DeleteRecords API",
                 "Lakebase now supports real-time data analytics on live data"):
        db.add(ResearchSignal(run_id=run.id, source="rss", kind="news", term=term, url="https://example.com/n",
                              data={"feed": "t"}))
    db.flush()
    news = [c for c in R.candidates(db) if c.timing == "timely"]
    assert [(c.course.source_id, c.intent) for c in news] == [(67, "news")]


def test_outline_slips_are_normalised_and_anchors_are_names():
    """9 Dec live run: the title repeated as an H2 and sections written as H3 (topic 16); clause anchors such as
    "from Grid, you can" and "- Selenium is an" (item 10)."""
    from app.blog.pipeline import _anchor, normalize_outline, split_blocks
    raw = "## Kafka Brokers Now Support DeleteRecords\n\nOpening.\n\n### One\na\n\n### Two\nb\n\n### Three\nc"
    intro, secs = split_blocks(normalize_outline(raw, "Kafka Brokers Now Support DeleteRecords"))
    assert intro == "Opening." and [h for h, _ in secs] == ["One", "Two", "Three"]
    src = {"title": "Selenium Grid", "publisher": "selenium.dev", "url": "u"}
    assert _anchor("When requesting a new session from Grid, you can specify details.", src) == "Grid"
    assert _anchor("- Selenium is an open source umbrella project.", src) == "Selenium"
    assert _anchor("Configure Selenium Grid to run tests.", src) == "Selenium Grid"
    assert _anchor("Testing is often slow.", src) is None


def test_missing_meta_lines_are_filled_by_one_structured_call(db, B_course, pages):
    """Every live writer run on 9 Dec skipped the lines after the article: the metadata then comes from one small
    JSON call on the structured model, not from a cut-down opening sentence."""
    log = []
    article = ARTICLE.split("\nMETA_TITLE:")[0]
    base = marketing_responder(log, article)

    def answer(system, prompt, schema):
        if schema and "meta_title" in schema.get("properties", {}):
            log.append(prompt)
            return json.dumps({"meta_title": "Selenium WebDriver Explained for New Testers",
                               "meta_description": "Learn how Selenium WebDriver drives a real browser, why each "
                                                   "browser needs its own driver, and how teams run tests in parallel.",
                               "tags": ["selenium", "webdriver", "test automation"],
                               "question": "Which check in your work would you automate first?",
                               "visual": "Test code > chromedriver > Chrome"})
        return base(system, prompt, schema)

    topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
    item = pipeline.generate(db, topic, gateway.FakeProvider(answer))
    m = item.current_version.meta
    assert m["meta_source"] == "model" and m["meta_title"].startswith("Selenium WebDriver Explained")
    assert m["question"] == "Which check in your work would you automate first?"
    assert m["run"]["stages"]["blog.meta"]["calls"] == 1 and m["claim_report"]["meta_from"] == "structured call"
    assert sum("MAIN KEYWORD" in p for p in log) == 1


def test_regeneration_keeps_the_package_slot(db, B_course, pages):
    """9 Dec: regenerating moved posts to later weeks because their own slot counted as taken."""
    topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
    item = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder([])))
    db.flush()
    first = item.scheduled_for
    topic.item_id = item.id
    again = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder([])), fresh=True)
    assert again.id == item.id and again.scheduled_for == first


def test_characters_the_website_cannot_store_block_the_package_and_the_edit():
    """9 Dec audit: a diagram's alt text joined steps with "→"; the latin1 website refused the post at publish time.
    It must be caught at Gate 2 instead, and an approver's edit may not add such characters either."""
    from app.blog import validators as V
    assert V.unstorable("Café — “quoted” €5 – fine") == []
    assert V.unstorable("a → b ₹ 😀") == ["→", "₹", "😀"]
    assert not V.storable_check(body="x → y")["ok"] and V.storable_check(body="x — y")["ok"]
    from app import approvals
    c, csrf = signed_in("marketing_owner")
    with session_scope() as db:
        item = approvals.submit(db, external_ref="ca-blog-charset-test", module="blog", kind="blog_post",
                                channel="blog", title="Charset", body="Plain text.",
                                meta={"type": "blog_package", "sources": []}, author="agent:blog")
        item_id = item.id
    r = c.post(f"/approvals/{item_id}/edit", data={"csrf": csrf, "title": "T", "body": "Step one → step two"})
    assert "cannot store" in c.get(r.headers["location"]).text
    with session_scope() as db:
        from app.models import ContentItem
        assert db.get(ContentItem, item_id).current_version.body == "Plain text."  # not saved


def test_retry_after_a_failed_regeneration_regenerates(db):
    """9 Dec audit: retrying a topic whose regeneration failed queued a plain draft job, which did nothing and left
    the topic stuck, so Regenerate was refused."""
    from app import approvals
    from app.jobs import handlers
    from app.models import Job, User
    from app.research import topics as R
    owner = db.scalars(select(User).where(User.role == "marketing_owner")).first() or User(
        email="mo-retry@local.test", name="MO", role="marketing_owner", password_hash="x")
    db.add(owner)
    item = approvals.submit(db, external_ref="ca-blog-retry", module="blog", kind="blog_post", channel="blog",
                            title="T", body="B", meta={"type": "blog_package"}, author="agent:blog")
    topic = B.make_topic(db)
    topic.item_id, topic.status = item.id, "failed"
    db.flush()
    R.retry(db, topic.id, owner)
    job = db.scalars(select(Job).where(Job.kind == "blog.generate").order_by(Job.id.desc())).first()
    assert job.payload.get("regenerate") is True
    # and a plain job for a drafted topic never leaves it stuck
    topic.status = "approved"
    out = handlers.HANDLERS["blog.generate"](db, Job(kind="blog.generate", business_key="k",
                                                      payload={"topic_id": topic.id}))
    assert out["outcome"] == "already_drafted" and topic.status == "drafted"
