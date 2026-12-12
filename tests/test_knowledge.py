"""Knowledge base from the client's course master, brand kit and claims lists (Wave 1 inputs, 8 Dec 2026):
review status, missing values, price handling, on-hold courses, and the real claims file."""
import csv
import importlib.util
import re
from pathlib import Path

import pytest

from app import compliance
from app.compliance import find_price
from app.db import session_scope
from app.knowledge.loader import LoadError, load_brand, load_claims, load_courses
from app.models import Course
from tests.test_web import signed_in

ROOT = Path(__file__).resolve().parent.parent
HEAD = ("source_id,name,category,review_status,duration,mode,audience,outcomes,certification,vendor_exam_note,"
        "page_url,extraction_basis,flags,review_notes,active\n")


def _courses(*rows: str) -> bytes:
    return (HEAD + "\n".join(rows) + "\n").encode()


GOOD = _courses(
    '98,SAP FICO,ERP,REVIEW,Not recorded,Online – live instructor-led,Not explicitly recorded,'
    '"General ledger • Accounts receivable",CyberAscent completion certificate,No vendor exam claim established,'
    'https://www.cyberascent.com/course/sap-fico,Curriculum topics,outcomes_excerpt;duration_missing,'
    'Duration missing,yes',
    '160,SALESFORCE COMMERCE CLOUD,CRM,REVIEW,,Online,,"Catalog, Pricing, Inventory",,,'
    'https://www.cyberascent.com/course/salesforce-commerce-cloud,,,,yes',
    '110,Workday HCM,ERP,REVIEW,,Online,,Core HCM,,,https://www.cyberascent.com/course/workday-hcm,,,,yes',
    '26,Cyber Security,Cyber Security,HOLD,,Online,,Ethical hacking,,,https://www.cyberascent.com/course/cyber-security,'
    ',,Source contains job guarantee,yes',
    '209,Workday HCM Training Masterclass,ERP,INACTIVE,,,,,,,'
    'https://www.cyberascent.com/course/workday-hcm-training-masterclass,,,Do not recommend,no',
)


def _load_all(db):
    load_courses(db, GOOD, "courses.csv", None)
    load_claims(db, (ROOT / "knowledge/claims.csv").read_bytes(), "claims.csv", None)


# --- Course loading -------------------------------------------------------------------------------------

def test_course_master_loads_status_missing_values_and_flags(db):
    assert load_courses(db, GOOD, "courses.csv", None) == 5
    fico = db.query(Course).filter_by(source_id=98).one()
    assert fico.review_status == "REVIEW" and fico.usable and fico.active
    assert fico.duration is None and fico.audience is None  # "Not recorded" stays missing, never a fact
    assert fico.flags == ["outcomes_excerpt", "duration_missing"]
    assert fico.review_notes == "Duration missing"
    hold = db.query(Course).filter_by(source_id=26).one()
    assert hold.review_status == "HOLD" and not hold.usable and hold.active
    inactive = db.query(Course).filter_by(source_id=209).one()
    assert inactive.review_status == "INACTIVE" and not inactive.active and not inactive.usable


def test_old_minimal_template_still_loads(db):
    load_courses(db, b"name,duration,mode,active\nA course,,Online,yes\nOld course,,Online,no\n", "t.csv", None)
    statuses = {c.name: c.review_status for c in db.query(Course)}
    assert statuses == {"A course": "REVIEW", "Old course": "INACTIVE"}


@pytest.mark.parametrize("row, problem", [
    ('1,X,,MAYBE,,Online,,,,,https://www.cyberascent.com/course/x,,,,yes', "review_status"),
    ('x1,X,,REVIEW,,Online,,,,,https://www.cyberascent.com/course/x,,,,yes', "whole number"),
    ('1,X,,REVIEW,,Online,,,,,https://evil.example/x,,,,yes', "page_url"),
    ('1,X,,REVIEW,,Online,,"Learn SQL for $499",,,https://www.cyberascent.com/course/x,,,,yes', "price"),
    ('1,X,,REVIEW,,Online,"Students on our EMI plan",,,,https://www.cyberascent.com/course/x,,,,yes', "price"),
])
def test_bad_course_rows_are_refused_whole_file(db, row, problem):
    with pytest.raises(LoadError) as e:
        load_courses(db, _courses(row), "bad.csv", None)
    assert any(problem in p for p in e.value.problems)
    assert db.query(Course).count() == 0  # nothing partially loaded


def test_duplicate_source_id_refused(db):
    with pytest.raises(LoadError, match="duplicate source_id"):
        load_courses(db, _courses('5,A,,REVIEW,,Online,,,,,,,,,yes', '5,B,,REVIEW,,Online,,,,,,,,,yes'), "d.csv", None)


def test_pricing_as_a_taught_topic_is_accepted_in_outcomes(db):
    load_courses(db, GOOD, "courses.csv", None)  # 160 contains "Catalog, Pricing, Inventory"
    assert db.query(Course).filter_by(source_id=160).one().outcomes == "Catalog, Pricing, Inventory"


# --- Price check ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text_", [
    "Salesforce Commerce Cloud covers Catalog, Pricing, Inventory.",
    "SAP IS-U explains how Rates and Prices are mapped.",
    "Learn pricing procedures in SAP SD.",
    "Rest Assured API automation and refund methods in Oracle Xstore.",
])
def test_teaching_topics_are_not_price_talk(text_):
    assert find_price(text_) is None


@pytest.mark.parametrize("text_", [
    "Catalog, Pricing, Inventory — all for $499",  # an amount is never excused by a topic phrase
    "Ask about our pricing", "Course fees are low", "Tuition starts soon", "10% off this week",
    "Pay now and save", "Easy EMI options", "Scholarships available",
    # topic-like wording used as sales copy stays blocked
    "Flexible pricing models available!", "Ask about product pricing", "Dynamic pricing this month",
    "Our pricing strategy beats the rest",
])
def test_price_talk_is_caught(text_):
    assert find_price(text_) is not None


# --- Compliance: on-hold / inactive courses and real claims -----------------------------------------------

def _failing(db, body):
    return {c["rule"] for c in compliance.run_checks(db, "Title", body) if not c["ok"]}


def test_on_hold_and_inactive_courses_cannot_be_promoted(db):
    _load_all(db)
    assert "Only courses cleared for marketing" in _failing(db, "Join our Cyber Security batch.")
    assert "Only courses cleared for marketing" in _failing(db, "Try the Workday HCM Training Masterclass.")
    # A usable course whose name is part of an inactive course's name is not blocked
    assert _failing(db, "Workday HCM skills for HR teams in the US.") == set()


def test_clean_post_passes_every_check(db):
    _load_all(db)
    assert _failing(db, "SAP FICO with live trainers, real-time projects and interview preparation.") == set()


def test_nothing_passes_without_the_catalogue(db):
    load_claims(db, (ROOT / "knowledge/claims.csv").read_bytes(), "claims.csv", None)
    assert "Course catalogue available" in _failing(db, "Hello")


CLAIMS = list(csv.DictReader((ROOT / "knowledge/claims.csv").open(encoding="utf-8")))
BANNED = [(c["text"], re.compile(c["pattern"], re.IGNORECASE)) for c in CLAIMS if c["kind"] == "banned"]


def test_claims_file_matches_the_brand_kit():
    assert sum(c["kind"] == "approved" for c in CLAIMS) == 15
    assert len(BANNED) == 11
    assert all(c["note"] for c in CLAIMS)  # every banned claim carries its "use instead"


@pytest.mark.parametrize("text_", [
    "Join our data analytics course with 100% placement guarantee!",
    "We provide UX Developer Online Training with 100% placement.",
    "Thousands trust India's No.1 IT training institute", "America's best IT training institute",
    "Get a guaranteed job within 90 days", "Placement assured for every learner", "Job guarantee program",
    "Guaranteed salary hike after the course", "Pass the AWS exam guaranteed",
    "We are an official AWS training partner", "92% of our students got jobs", "Rated 4.9/5 by learners",
    "Earn a six-figure salary", "This is a completely free course", "Only 3 seats left!",
    "We're hiring: apply for this position",
    # rewordings that must not slip through
    "100 percent placement", "job-guarantee program", "placement-guaranteed", "Number 1 institute",
    "#1 training", "100 per cent pass", "95 percent of our students got hired",
])
def test_banned_claims_are_caught(text_):
    assert any(p.search(text_) for _, p in BANNED), text_


@pytest.mark.parametrize("text_", [
    *[c["text"] for c in CLAIMS if c["kind"] == "approved"],
    *[c["note"] for c in CLAIMS if c["kind"] == "approved"],
    "Free demo classes are available where offered.", "Learn Rest Assured API automation.",
    "Follow best practices for month-end close.", "Certified trainers guide every batch.",
])
def test_approved_wording_is_never_blocked(text_):
    assert not [t for t, p in BANNED if p.search(text_)], text_
    assert find_price(text_) is None


def test_brand_file_loads_and_is_us_only(db):
    assert load_brand(db, (ROOT / "knowledge/brand.csv").read_bytes(), "brand.csv", None) == 18
    from app.models import BrandSetting
    market = db.get(BrandSetting, "market").value["value"]
    assert market.startswith("United States only")


# --- Workbook conversion helper (pure parts; the full workbook run is verified separately) ----------------

def test_truncation_detector():
    spec = importlib.util.spec_from_file_location("build", ROOT / "scripts/build_course_csv.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert build.looks_truncated("x" * 255) and build.looks_truncated("a, b, c,") and build.looks_truncated("a;")
    assert not build.looks_truncated("A complete sentence.")
    assert build._clean("Not explicitly recorded") == "" and build._clean(" 30 Days ") == "30 Days"


# --- Portal page ----------------------------------------------------------------------------------------

def test_knowledge_page_shows_status(db):
    with session_scope() as s:
        load_courses(s, GOOD, "courses.csv", None)
    c, _ = signed_in("marketing_owner")
    page = c.get("/knowledge").text
    assert "Courses agents may use" in page and "On hold" in page and "Inactive" in page
    assert page.index("SAP FICO") < page.index("Cyber Security")  # usable courses listed first


def test_course_text_is_escaped_on_the_page(db):
    evil = _courses('7,"<script>alert(1)</script>",,HOLD,,Online,,"x"" onmouseover=""alert(2)",,,'
                    'https://www.cyberascent.com/course/x,,,"<img src=x onerror=alert(3)>",yes')
    with session_scope() as s:
        load_courses(s, evil, "evil.csv", None)
    c, _ = signed_in("admin")
    page = c.get("/knowledge").text
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)" in page
    assert 'onmouseover="alert(2)' not in page  # quote escaped inside the title attribute
    assert "<img src=x" not in page


def test_sales_and_executive_cannot_see_the_knowledge_base():
    for role in ("sales", "executive"):
        c, _ = signed_in(role)
        assert c.get("/knowledge").status_code == 403


# --- Guard fixes from the Wave 2 revision audit (8 Dec 2026) ----------------------------------------------

@pytest.mark.parametrize("body", [
    "Read more at https://www.cyberascent.com/course/cyber-security today.",      # on-hold course, by link
    "See [the course](/course/workday-hcm-training-masterclass).",                 # inactive course, relative link
    "Explore https://cyberascent.com/course/made-up-course for details.",          # not in the catalogue
    "Our Cyber-Security programme starts soon.",                                   # hyphenated name
    "Join the Cyber Security batch.",                                         # non-breaking space
])
def test_hold_inactive_and_unknown_courses_are_caught_by_link_and_name_variant(db, body):
    _load_all(db)
    assert "Only courses cleared for marketing" in _failing(db, body)


@pytest.mark.parametrize("body", [
    "Learn more: https://www.cyberascent.com/course/sap-fico",
    "Learn more: [SAP FICO](/course/sap-fico/).",
    "Source: https://www.udemy.com/course/cyber-security/ and example.org/course/x",  # other sites' paths
    "See https://evil-cyberascent.com/course/x",  # not our host and not a relative link
])
def test_links_to_usable_courses_and_other_sites_pass(db, body):
    _load_all(db)
    assert _failing(db, body) == set()


@pytest.mark.parametrize("pattern", [r"(a+)+$", r"(\w+\s?)+$", r"(?:x|y\w*)*z", r"(a)\1", "x" * 401])
def test_unsafe_banned_claim_patterns_are_refused_on_load(db, pattern):
    raw = ("kind,text,pattern,note\nbanned,Bad claim," + pattern.replace('"', '""') + ",use instead\n").encode()
    with pytest.raises(LoadError, match="pattern refused"):
        load_claims(db, raw, "claims.csv", None)


def test_a_stored_unsafe_pattern_fails_closed(db):
    from app.models import Claim
    _load_all(db)
    db.add(Claim(kind="banned", text="Legacy", pattern=r"(a+)+$", source="legacy"))
    db.flush()
    checks = {c["rule"]: c for c in compliance.run_checks(db, "Title", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa!")}
    assert not checks["No banned claims"]["ok"] and "pattern is refused" in checks["No banned claims"]["note"]


def test_a_stored_invalid_pattern_fails_closed(db):
    from app.models import Claim
    _load_all(db)
    db.add(Claim(kind="banned", text="Broken", pattern="(unclosed", source="legacy"))
    db.flush()
    checks = {c["rule"]: c for c in compliance.run_checks(db, "Title", "Nothing to see here.")}
    assert not checks["No banned claims"]["ok"] and "not valid" in checks["No banned claims"]["note"]
