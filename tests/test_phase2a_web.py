"""Portal routes for the blog agent: Topics (Gate 1), the article package (Gate 2), media, schedule, cadence."""
import re

import pytest
from sqlalchemy import select

from app import gateway
from app.blog import evidence as ev
from app.blog import pipeline
from app.db import session_scope
from app.models import AuditLog, ContentItem, PlatformSetting, Topic
from tests import test_phase2a_blog as B
from tests.test_web import signed_in


@pytest.fixture(autouse=True)
def _sections_mode(monkeypatch):
    """These tests drive the section-by-section path (kept for long guides); the single-request marketing path
    is tested in test_marketing_blog.py."""
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "blog_generation_mode", "sections")


@pytest.fixture
def pkg(monkeypatch):
    monkeypatch.setattr(ev, "_cached_page", lambda db, url, run, **kw: ("Page", B.SOURCE_TEXT, "0" * 64))
    monkeypatch.setattr(ev, "robots_allows", lambda url, **kw: True)
    with session_scope() as db:
        from app.knowledge.loader import load_claims
        from app.models import Course
        load_claims(db, b"kind,text,pattern\nbanned,No.1 institute,no\\.?\\s*1\n", "t.csv", None)
        db.add(Course(slug="selenium", name="Selenium", category="Software Testing", source="t", source_id=103,
                      page_url="https://www.cyberascent.com/course/selenium", review_status="REVIEW"))
        db.flush()
        item = pipeline.generate(db, B.make_topic(db), gateway.FakeProvider(B.responder([])))
        return item.id


def test_topics_page_shows_cards_and_sources():
    c, _ = signed_in("marketing_owner")
    with session_scope() as db:
        B.make_topic(db, status="proposed").evidence = {
            "intent": "explainer", "components": {"business_fit": 20, "us_demand": 8},
            "signals": [{"source": "Search Console", "label": "US impressions", "value": 42, "us": True}],
            "course": {"id": 103, "name": "Selenium"}, "proposed_slot": "2027-01-12T14:00:00+00:00"}
    r = c.get("/topics")
    assert r.status_code == 200
    assert "Selenium WebDriver: How It Works" in r.text and "US impressions" in r.text
    assert "Tue 12 Jan 2027, 9:00 AM ET" in r.text and "Approve for drafting" in r.text


def test_topics_page_is_read_only_for_viewers():
    c, _ = signed_in("admin")
    with session_scope() as db:
        B.make_topic(db, status="proposed")
    r = c.get("/topics")
    assert r.status_code == 200 and "Approve for drafting" not in r.text


def test_gate1_approve_through_the_web():
    c, csrf = signed_in("marketing_owner")
    with session_scope() as db:
        tid = B.make_topic(db, status="proposed").id
    r = c.post(f"/topics/{tid}/approve", data={"csrf": csrf, "title": ""})
    assert r.status_code == 303
    with session_scope() as db:
        assert db.get(Topic, tid).status == "approved"


def test_cadence_setting_is_bounded_and_audited():
    c, csrf = signed_in("marketing_owner")
    assert c.post("/settings/cadence", data={"csrf": csrf, "per_week": 5}).status_code == 303
    with session_scope() as db:
        assert db.get(PlatformSetting, "blog_cadence") is None
    c.post("/settings/cadence", data={"csrf": csrf, "per_week": 2})
    with session_scope() as db:
        assert db.get(PlatformSetting, "blog_cadence").value == {"posts_per_week": 2}
        assert db.scalar(select(AuditLog).where(AuditLog.action == "settings.cadence")) is not None


def test_package_page_renders_and_starts_the_review_clock(pkg):
    c, _ = signed_in("marketing_owner")
    r = c.get(f"/approvals/{pkg}/package")
    assert r.status_code == 200
    assert "Search result preview" in r.text and "BlogPosting" in r.text and "Fact check" in r.text
    assert "/media/ca-blog-" in r.text and "evil.example" not in r.text
    assert "<script>" not in re.sub(r'<script (?:src|type)="[^"]*"[^>]*>', "", r.text)
    c.get(f"/approvals/{pkg}/package")
    with session_scope() as db:
        opened = db.scalars(select(AuditLog).where(AuditLog.action == "package.opened")).all()
        assert len(opened) == 1  # once per person per version


def test_approve_records_review_time(pkg):
    c, csrf = signed_in("marketing_owner")
    c.get(f"/approvals/{pkg}/package")
    with session_scope() as db:
        vid = db.get(ContentItem, pkg).current_version_id
    c.post(f"/approvals/{pkg}/approve", data={"csrf": csrf, "version_id": vid})
    with session_scope() as db:
        assert db.get(ContentItem, pkg).status == "approved"
        rt = db.scalar(select(AuditLog).where(AuditLog.action == "approval.review_time"))
        assert rt is not None and rt.detail["seconds"] >= 0


def test_media_needs_sign_in_and_a_valid_name(pkg):
    from fastapi.testclient import TestClient

    from app.web.main import app
    with session_scope() as db:
        ref = db.get(ContentItem, pkg).external_ref
    anon = TestClient(app, follow_redirects=False)
    assert anon.get(f"/media/{ref}/featured.png").status_code in (302, 303, 307)
    c, _ = signed_in("marketing_owner")
    r = c.get(f"/media/{ref}/featured.png")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert c.get(f"/media/{ref}/other.png").status_code == 404
    assert c.get("/media/..%2f..%2fsecrets/featured.png").status_code == 404


def test_reschedule_through_the_web(pkg):
    c, csrf = signed_in("marketing_owner")
    r = c.post(f"/approvals/{pkg}/schedule", data={"csrf": csrf, "date_et": "2020-01-07", "time_et": "09:00"})
    assert r.status_code == 303
    with session_scope() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "content.rescheduled")) is None


def test_unpublish_requires_a_published_item(pkg):
    c, csrf = signed_in("marketing_owner")
    c.post(f"/approvals/{pkg}/unpublish", data={"csrf": csrf})
    with session_scope() as db:
        from app.models import Job
        assert db.scalar(select(Job).where(Job.kind == "content.unpublish")) is None


def test_approvals_list_links_the_package(pkg):
    c, _ = signed_in("marketing_owner")
    r = c.get("/approvals")
    assert f"/approvals/{pkg}/package" in r.text and "Open the full package" in r.text


def test_research_request_is_honest_about_duplicates():
    c, csrf = signed_in("marketing_owner")
    r = c.post("/topics-propose", data={"csrf": csrf})
    assert "Research queued" in c.get(r.headers["location"]).text
    r = c.post("/topics-propose", data={"csrf": csrf})
    assert "already queued or running" in c.get(r.headers["location"]).text
    with session_scope() as db:
        from app.models import Job
        db.scalar(select(Job).where(Job.kind == "research.weekly")).status = "succeeded"
    r = c.post("/topics-propose", data={"csrf": csrf})
    assert "already ran" in c.get(r.headers["location"]).text


def test_preview_and_regenerate_need_decide_rights_and_csrf(pkg):
    viewer, vcsrf = signed_in("admin")
    for action in ("preview", "regenerate"):
        assert viewer.post(f"/approvals/{pkg}/{action}", data={"csrf": vcsrf}).status_code == 403
    owner, csrf = signed_in("marketing_owner")
    page = owner.get(f"/approvals/{pkg}/package").text
    assert "Preview on website" in page and ">Regenerate<" in page
    assert owner.post(f"/approvals/{pkg}/regenerate", data={"csrf": "wrong"}).status_code in (400, 403)
    r = owner.post(f"/approvals/{pkg}/regenerate", data={"csrf": csrf}, follow_redirects=True)
    assert "no topic to draft from" in r.text  # this fixture's package was not drafted through Gate 1
