"""Blog learning loop (12 Dec 2026): weekly review, causes, lessons (accepted before use), revisions of live posts.
Scripted models, a mock website, synthetic Search Console rows; no network."""
import json
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app import approvals, gateway
from app.blog import learning, pipeline, revise
from app.blog import templates as T
from app.connectors import website
from app.jobs import handlers
from app.models import Alert, AuditLog, ContentItem, Job, Lesson, MetricRow, Snapshot
from app.security import utcnow
from tests import test_phase2a_blog as B
from tests.conftest import make_user
from tests.test_marketing_blog import B_course, marketing_responder, pages  # noqa: F401
from tests.test_phase2a_blog import site  # noqa: F401

TODAY = date(2026, 12, 12)


def post(db, n, days_ago, *, template="explainer", intent="explainer", course_id=103):
    """A published blog post with the meta the review reads (no generation needed)."""
    slug = f"post-{n}"
    meta = {"type": "blog_package", "slug": slug, "canonical_url": f"https://www.cyberascent.com/blog-details/{slug}",
            "template": {"id": template, "name": template}, "intent": intent, "course_ids": [course_id],
            "keyword": f"keyword {n}", "meta_title": f"Post {n} | CyberAscent", "meta_description": "d" * 100}
    item = approvals.submit(db, external_ref=f"ca-blog-t{n}", module="blog", kind="blog_post", channel="blog",
                            title=f"Post number {n} about things", body="Body text.", meta=meta, author="agent:blog")
    item.status = "published"
    item.scheduled_for = utcnow().replace(year=TODAY.year, month=TODAY.month, day=TODAY.day) - timedelta(days=days_ago)
    db.flush()
    return item


def gsc(db, item, *, impressions, clicks, position, days=28):
    """Spread totals evenly over the post's first `days` days in one blog_perf snapshot."""
    snap = Snapshot(source="blog_perf", period_start=TODAY, period_end=TODAY, summary={})
    db.add(snap)
    db.flush()
    start = item.scheduled_for.date()
    for d in range(days):
        db.add(MetricRow(snapshot_id=snap.id, grain="blog_url_us", key=item.current_version.meta["canonical_url"],
                         day=start + timedelta(days=d),
                         values={"impressions": impressions / days, "clicks": clicks / days, "position": position}))
    db.flush()


# --- review and causes -------------------------------------------------------------------------------------

def test_scorecards_compare_the_same_window_and_name_causes(db, B_course):  # noqa: F811
    low = post(db, 1, 40)
    gsc(db, low, impressions=20, clicks=0, position=40)
    snippet = post(db, 2, 40)
    gsc(db, snippet, impressions=600, clicks=2, position=6)
    close = post(db, 3, 40)
    gsc(db, close, impressions=300, clicks=12, position=12)
    early = post(db, 4, 9)
    out = learning.review(db, TODAY)
    by = {c["item_id"]: c for c in out["cards"]}
    assert by[low.id]["causes"] == ["low_demand"]
    assert "weak_snippet" in by[snippet.id]["causes"] and "striking_distance" not in by[snippet.id]["causes"]
    assert by[close.id]["causes"] == ["striking_distance"]
    assert by[early.id]["stage"] == 0 and by[early.id]["causes"] == []  # 9 days old: too early to judge
    assert by[snippet.id]["stage"] == 28 and round(by[snippet.id]["impressions"]) == 600
    snap, cards = learning.latest_review(db)
    assert snap.id == out["snapshot"] and len(cards) == 4


def test_revisions_are_not_counted_as_posts(db, B_course):  # noqa: F811
    from app.blog import performance
    p = post(db, 1, 40)
    approvals.submit(db, external_ref="ca-blog-t1-rev1", module="blog", kind="blog_revision", channel="blog",
                     title="Revised", body="x", meta={**p.current_version.meta, "revision_of": p.id},
                     author="agent:blog").status = "published"
    db.flush()
    assert [i.id for i, _ in performance.published_posts(db)] == [p.id]


# --- lessons -----------------------------------------------------------------------------------------------

def test_lessons_change_nothing_until_accepted_and_are_capped(db, B_course):  # noqa: F811
    owner = make_user(db, "marketing_owner")
    for n in (1, 2):
        gsc(db, post(db, n, 40, intent="career"), impressions=10, clicks=0, position=50)
    rev = learning.review(db, TODAY)
    lessons = learning.derive(db, rev["cards"])
    low = next(x for x in lessons if x.cause == "low_demand")
    assert low.status == "proposed" and low.confidence == "medium" and low.effect == {"topic_score": -5}
    assert low.scope == {"intent": "career", "pillar": "IT careers"}
    assert learning.topic_adjustment(learning.accepted(db), intent="career", pillar="IT careers")[0] == 0
    # re-running the review refreshes the same lesson instead of adding another
    learning.derive(db, learning.review(db, TODAY)["cards"])
    assert db.scalar(select(Lesson).where(Lesson.cause == "low_demand")).id == low.id
    assert len(db.scalars(select(Lesson).where(Lesson.cause == "low_demand")).all()) == 1
    learning.decide(db, low.id, owner, "accept")
    assert learning.topic_adjustment(learning.accepted(db), intent="career", pillar="IT careers")[0] == -5
    assert learning.topic_adjustment(learning.accepted(db), intent="explainer", pillar="IT careers")[0] == 0
    for i in range(3):  # however many lessons agree, the learned part stays within ±10
        db.add(Lesson(source="performance", cause=f"x{i}", scope={"intent": "career"}, statement="s",
                      effect={"topic_score": -5}, confidence="high", status="accepted", dedupe_key=f"k{i}"))
    db.flush()
    assert learning.topic_adjustment(learning.accepted(db), intent="career", pillar="IT careers")[0] == -10
    assert db.scalar(select(AuditLog).where(AuditLog.action == "lesson.accepted"))
    with pytest.raises(ValueError, match="marketing owner"):
        learning.decide(db, low.id, make_user(db, "admin"), "retire")


def test_a_dismissed_lesson_stays_quiet(db, B_course):  # noqa: F811
    owner = make_user(db, "marketing_owner")
    gsc(db, post(db, 1, 40), impressions=10, clicks=0, position=50)
    x = learning.derive(db, learning.review(db, TODAY)["cards"])[0]
    learning.decide(db, x.id, owner, "dismiss", "Too early to judge")
    assert learning.derive(db, learning.review(db, TODAY)["cards"]) == []
    assert db.get(Lesson, x.id).status == "dismissed" and db.get(Lesson, x.id).note == "Too early to judge"


def test_feedback_lessons_from_rejections_and_approver_edits(db, B_course):  # noqa: F811
    owner = make_user(db, "marketing_owner")
    meta = {"type": "blog_package", "template": {"id": "career", "name": "Career"}}
    for n, reason in ((1, "inaccurate"), (2, "inaccurate"), (3, "timing")):
        it = approvals.submit(db, external_ref=f"r{n}", module="blog", kind="blog_post", channel="blog",
                              title=f"Draft {n}", body="b", meta=meta, author="agent:blog")
        approvals.reject(db, it.id, it.current_version_id, owner, reason, "Duration is wrong" if n == 2 else None)
    for n in (4, 5):
        it = approvals.submit(db, external_ref=f"e{n}", module="blog", kind="blog_post", channel="blog",
                              title=f"Agent headline {n}", body="Keep this sentence about the course. "
                              "Drop this sentence that says nothing useful at all here.", meta=meta,
                              author="agent:blog")
        approvals.submit(db, external_ref=f"e{n}", module="blog", kind="blog_post", channel="blog",
                         title=f"Approver headline {n}", body="Keep this sentence about the course.", meta=meta,
                         author="x", user=owner)
    got = {x.cause: x for x in learning.feedback_lessons(db, utcnow())}
    assert set(got) == {"reject_inaccurate", "edited_title"}  # timing is scheduling, not a writing lesson
    assert got["reject_inaccurate"].confidence == "medium" and "course facts" in got["reject_inaccurate"].guidance
    assert got["reject_inaccurate"].evidence["items"][1]["note"] == "Duration is wrong"
    assert "Approver headline 5" in got["edited_title"].guidance
    assert got["edited_title"].scope == {"template": "career"}


def test_accepted_writer_lesson_reaches_the_prompt_and_is_recorded(db, B_course, pages):  # noqa: F811
    owner = make_user(db, "marketing_owner")
    x = Lesson(source="feedback", cause="reject_off_brand", scope={"template": "explainer"}, statement="s",
               guidance="UNIQUE-GUIDANCE: no exclamation marks.", effect={"writer": True}, confidence="medium",
               status="proposed", dedupe_key="g1")
    other = Lesson(source="feedback", cause="reject_claim", scope={"template": "career"}, statement="s",
                   guidance="OTHER-TEMPLATE guidance", effect={"writer": True}, confidence="high",
                   status="accepted", dedupe_key="g2")
    db.add_all([x, other])
    db.flush()
    learning.decide(db, x.id, owner, "accept")
    log = []
    topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
    item = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder(log)))
    article_prompt = next(p for p in log if "Write a complete blog article" in p)
    assert "UNIQUE-GUIDANCE" in article_prompt and "OTHER-TEMPLATE" not in article_prompt
    assert item.current_version.meta["lessons_applied"] == [x.id]


def test_template_preferences_move_avoided_templates_back(db):
    assert T.select(db, "explainer", "evergreen", "selenium webdriver")["id"] == "explainer"
    avoid = Lesson(source="performance", cause="weak_engagement", scope={"template": "explainer"}, statement="s",
                   effect={"template": "avoid"}, confidence="medium", status="accepted", dedupe_key="t1")
    prefs = learning.template_preferences([avoid])
    assert T.select(db, "explainer", "evergreen", "selenium webdriver", [], prefs)["id"] == "how_to"
    # still used when it is the only suitable template
    assert T.select(db, "news", "timely", "x", [], {"trend": -1})["id"] == "trend"


# --- revisions -----------------------------------------------------------------------------------------------

def snippet_answer(log):
    def answer(system, prompt, schema):
        log.append(prompt)
        return json.dumps({"headline": "Selenium WebDriver Explained: Automate Your First Browser Test",
                           "meta_title": "Selenium WebDriver: Automate Browser Tests",
                           "meta_description": "See how Selenium WebDriver drives a real browser, why each browser "
                                               "needs its own driver, and how to start automating checks."})
    return answer


@pytest.fixture
def live_post(db, B_course, pages, site, monkeypatch):  # noqa: F811
    log = []
    topic = B.make_topic(db, evidence={"intent": "explainer", "template": "explainer"})
    item = pipeline.generate(db, topic, gateway.FakeProvider(marketing_responder(log)))
    topic.item_id, topic.status = item.id, "drafted"
    client = site["client"]()
    monkeypatch.setattr(website, "Client", lambda *a, **k: client)
    website.publish(db, item)
    item.status = "published"
    db.flush()
    return item, topic


def test_snippet_revision_goes_through_gate2_and_updates_the_live_post_in_place(db, live_post, site):  # noqa: F811
    _apply_snippet_revision(db, live_post, site)


def _apply_snippet_revision(db, live_post, site):  # noqa: F811
    item, _ = live_post
    owner = make_user(db, "marketing_owner")
    log = []
    queries = [{"query": "selenium webdriver tutorial", "impressions": 400, "clicks": 2, "position": 7.5}]
    rev = revise.create(db, item, "weak_snippet", queries, gateway.FakeProvider(snippet_answer(log)))
    rv = rev.current_version
    assert rev.kind == "blog_revision" and rev.status == "pending" and rev.scheduled_for is None
    assert rev.external_ref == f"{item.external_ref}-rev1" and rv.meta["revision_of"] == item.id
    assert rv.meta["slug"] == item.current_version.meta["slug"] and rv.body == item.current_version.body
    assert "selenium webdriver tutorial" in log[0]
    assert site["posts"][item.external_ref]["title"] == item.current_version.title  # live post untouched so far
    with pytest.raises(website.PublishRefused, match="cannot be previewed"):
        website.preview(db, rev)
    approvals.approve(db, rev.id, rv.id, owner)
    job = db.scalar(select(Job).where(Job.kind == "content.publish", Job.payload["item_id"].as_integer() == rev.id))
    out = handlers.publish(db, job)
    assert out["outcome"] == "published" and out["verified"], out
    live = site["posts"][item.external_ref]
    assert live["state"] == "published" and live["title"] == rv.title and live["keep_live"] is True
    assert site["saves"][-1] == {"ref": item.external_ref, "title": rv.title, "keep": True}
    db.flush()  # the worker commits here; refresh would otherwise discard the unflushed change
    db.refresh(item)
    assert item.status == "published" and item.current_version.title == rv.title  # record follows the live text
    assert item.current_version.meta["revised_by_item"] == rev.id and "revision_of" not in item.current_version.meta
    assert rev.status == "published"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "content.revised_live"))
    return rev


def test_applied_revision_page_shows_the_text_it_replaced(db, live_post, site):  # noqa: F811
    from app.db import session_scope
    from tests.test_web import signed_in
    item, _ = live_post
    before = item.current_version.title
    rev = _apply_snippet_revision(db, live_post, site)
    db.commit()
    c, _ = signed_in("admin")
    page = c.get(f"/approvals/{rev.id}/package").text
    assert "Revision of a live post" in page and ">Before<" in page and before in page
    assert "Preview on website" not in page and "/regenerate" not in page
    with session_scope() as s:
        assert s.get(ContentItem, item.id).current_version.title == rev.current_version.title


def test_an_overlong_snippet_description_is_cut_like_a_new_package(db, live_post):
    item, _ = live_post
    long_desc = ("See how Selenium WebDriver drives a real browser, why each browser needs its own driver, and how "
                 "teams run their checks faster in parallel across many machines and browsers every single day.")

    def answer(system, prompt, schema):
        return json.dumps({"headline": "Selenium WebDriver Explained: Automate Your First Browser Test",
                           "meta_title": "Selenium WebDriver: Automate Browser Tests", "meta_description": long_desc})
    rev = revise.create(db, item, "weak_snippet", [], gateway.FakeProvider(answer))
    d = rev.current_version.meta["meta_description"]
    assert len(long_desc) > 155 and 70 <= len(d) <= 155 and long_desc.startswith(d.rstrip(".")[:60])


def test_a_site_without_keep_live_gets_the_original_text_back(db, live_post, site):  # noqa: F811
    item, _ = live_post
    owner = make_user(db, "marketing_owner")
    rev = revise.create(db, item, "weak_snippet", [], gateway.FakeProvider(snippet_answer([])))
    approvals.approve(db, rev.id, rev.current_version_id, owner)
    site["no_keep_live"] = True
    with pytest.raises(website.PublishRefused, match="keep_live"):
        website.revise(db, rev)
    live = site["posts"][item.external_ref]
    assert live["state"] == "published" and live["title"] == item.current_version.title


def test_rewrite_revision_keeps_the_address_and_follows_the_brief(db, live_post):
    item, _ = live_post
    log = []
    queries = [{"query": "selenium grid setup", "impressions": 300, "clicks": 5, "position": 12.0}]
    rev = revise.create(db, item, "striking_distance", queries, gateway.FakeProvider(marketing_responder(log)))
    rv = rev.current_version
    prompt = next(p for p in log if "Write a complete blog article" in p)
    assert "REVISION BRIEF" in prompt and "selenium grid setup" in prompt
    assert rv.meta["slug"] == item.current_version.meta["slug"] and rv.title == item.current_version.title
    assert rv.meta["revision"]["kind"] == "rewrite" and rv.meta["media_ref"] == rev.external_ref
    assert rev.kind == "blog_revision" and rev.scheduled_for is None


def test_revise_job_is_staged_and_refuses_a_second_open_revision(db, live_post, monkeypatch):
    item, _ = live_post
    real = revise.create
    monkeypatch.setattr(revise, "create", lambda db_, it, cause, q, provider=None, before_call=None:
                        real(db_, it, cause, q, gateway.FakeProvider(snippet_answer([])), before_call))
    job = Job(id=0, kind="blog.revise", business_key="r", payload={"item_id": item.id, "cause": "weak_snippet"})
    out = handlers.blog_revise(db, job)
    assert out["outcome"] == "submitted" and "blog.revise" in handlers.STAGED
    assert handlers.blog_revise(db, job)["outcome"] == "skipped"  # one open revision per post


def test_propose_revisions_two_a_week_with_cooldown(db, B_course):  # noqa: F811
    cards = []
    for n in (1, 2, 3):
        p = post(db, n, 40)
        cards.append({"item_id": p.id, "causes": ["weak_snippet"], "queries": []})
    jobs = learning.propose_revisions(db, cards, now=utcnow())
    assert len(jobs) == 2 and {j.payload["cause"] for j in jobs} == {"weak_snippet"}
    assert learning.propose_revisions(db, cards, now=utcnow()) == []  # same week: business key
    assert learning.propose_revisions(db, [{"item_id": cards[0]["item_id"], "causes": ["low_demand"]}],
                                      now=utcnow() + timedelta(days=7)) == []  # demand is not a revision cause


# --- weekly job and portal -------------------------------------------------------------------------------------

def test_weekly_review_without_published_posts_still_learns_from_feedback(db, B_course):  # noqa: F811
    owner = make_user(db, "marketing_owner")
    meta = {"type": "blog_package", "template": {"id": "career", "name": "Career"}}
    for n in (1, 2):
        it = approvals.submit(db, external_ref=f"r{n}", module="blog", kind="blog_post", channel="blog",
                              title=f"Draft {n}", body="b", meta=meta, author="agent:blog")
        approvals.reject(db, it.id, it.current_version_id, owner, "claim")
    out = handlers.HANDLERS["blog.weekly_review"](db, Job(id=0, kind="blog.weekly_review", business_key="w",
                                                         payload={}))
    assert out["posts"] == 0 and out["lessons_waiting"] == 1 and out["collect"]["posts"] == 0
    assert db.scalar(select(Alert).where(Alert.kind == "blog_review")) is not None


def test_plan_tick_schedules_the_review_before_the_plan(monkeypatch):
    from app.config import get_settings
    from app.db import session_scope
    from app.jobs import worker
    monkeypatch.setattr(get_settings(), "blog_autoplan", True)
    worker.plan_tick()
    with session_scope() as s:
        kinds = {j.kind: j for j in s.scalars(select(Job))}
        assert {"blog.weekly_review", "blog.weekly_plan", "blog.trend_check"} <= set(kinds)
        assert kinds["blog.weekly_review"].run_after.weekday() == 2  # Wednesday (ET), before Thursday's plan


def test_portal_lesson_decisions_need_the_owner_and_csrf():
    from app.db import session_scope
    from tests.test_web import signed_in
    with session_scope() as s:
        x = Lesson(source="feedback", cause="reject_claim", scope={"template": "career"}, statement="Approvers "
                   "rejected 2 drafts", guidance="No promises.", effect={"writer": True}, confidence="medium",
                   status="proposed", dedupe_key="p1")
        s.add(x)
        s.flush()
        lid = x.id
    c, csrf = signed_in("admin")
    assert c.get("/learning").status_code == 200
    assert c.post(f"/learning/lessons/{lid}/accept", data={"csrf": csrf}).status_code == 403
    c, csrf = signed_in("marketing_owner")
    page = c.get("/learning").text
    assert "Approvers rejected 2 drafts" in page and "No promises." in page
    assert c.post(f"/learning/lessons/{lid}/accept", data={"csrf": "wrong"}).status_code == 403
    r = c.post(f"/learning/lessons/{lid}/accept", data={"csrf": csrf})
    assert r.status_code == 303
    with session_scope() as s:
        assert s.get(Lesson, lid).status == "accepted"
    r = c.post(f"/learning/lessons/{lid}/accept", data={"csrf": csrf})
    assert "no+longer" in r.headers.get("set-cookie", "").replace(" ", "+") or r.status_code == 303
    assert c.post("/learning/run", data={"csrf": csrf}).status_code == 303
    with session_scope() as s:
        assert s.scalar(select(Job).where(Job.kind == "blog.weekly_review")) is not None
