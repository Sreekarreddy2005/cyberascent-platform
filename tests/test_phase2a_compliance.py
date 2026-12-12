"""Phase 2A compliance: generic restricted course names, attributed official salary figures, declared courses."""
import pytest

from app import compliance
from app.knowledge.loader import load_claims, load_courses

COURSES = (b"source_id,name,duration,mode,review_status,page_url,flags\n"
           b"1,Power BI,30 hours,Live online,REVIEW,https://www.cyberascent.com/course/power-bi,\n"
           b"201,Microsoft Fabric,,,INACTIVE,https://www.cyberascent.com/course/microsoft-fabric,generic_name\n"
           b"26,Cyber Security,,,HOLD,https://www.cyberascent.com/course/cyber-security,generic_name\n"
           b"107,Xamarin,,,HOLD,,generic_name\n"
           b"178,UNQORK,,,HOLD,,\n")


@pytest.fixture
def kb(db):
    load_courses(db, COURSES, "t.csv", None)
    load_claims(db, b"kind,text,pattern\nbanned,100% placement guarantee,100\\s*%\\s*(job|placement)\n", "t.csv",
                None)
    db.flush()
    return db


def course_check(db, body, meta=None):
    return next(c for c in compliance.run_checks(db, "Title", body, meta) if c["rule"].startswith("Only courses"))


@pytest.mark.parametrize("body", [
    "Power BI semantic models can now be stored in Microsoft Fabric workspaces.",
    "Security teams use SIEM tools; cyber security budgets in the U.S. grew. Power BI reports help.",
    "Apps once built with Xamarin are moving to .NET MAUI.",
])
def test_generic_restricted_name_may_be_mentioned_in_passing(kb, body):
    assert course_check(kb, body)["ok"], course_check(kb, body)


@pytest.mark.parametrize("body", [
    "Join our Microsoft Fabric training this month.",
    "Our Cyber Security course covers SOC work.",
    "Enroll in a Xamarin class today.",
    "CyberAscent teaches Microsoft Fabric.",
    "Read more at https://www.cyberascent.com/course/microsoft-fabric for details.",  # links always fail
])
def test_generic_restricted_name_may_not_be_promoted(kb, body):
    assert not course_check(kb, body)["ok"]


def test_non_generic_restricted_name_fails_even_in_passing(kb):
    assert not course_check(kb, "Low-code platforms such as UNQORK are used by insurers.")["ok"]


def test_declared_promoted_courses_must_be_cleared(kb):
    assert course_check(kb, "Power BI tips.", {"course_ids": [1]})["ok"]
    bad = course_check(kb, "Power BI tips.", {"course_ids": [1, 201]})
    assert not bad["ok"] and "promoted course 201 (inactive)" in bad["note"]
    assert not course_check(kb, "Power BI tips.", {"course_ids": [999]})["ok"]


@pytest.mark.parametrize("text", [
    "The median annual wage for software developers was $133,080 in May 2024 (U.S. Bureau of Labor Statistics).",
    "According to the BLS Occupational Employment and Wage Statistics, the median hourly wage was $63.98.",
    "O*NET lists a median wage of $99,270 per year for database administrators.",
])
def test_attributed_official_salary_figures_are_allowed(text):
    assert compliance.find_price(text) is None


@pytest.mark.parametrize("text", [
    "Developers earn $133,080 a year.",  # no official source
    "The BLS reports a median salary of $133,080, and you will earn that after this course.",  # a promise
    "Our graduates are guaranteed a $120,000 salary (BLS).",  # guarantee
    "The BLS median wage was $133,080. The course costs $499.",  # second sentence is a price
    "Fees: $499 (Bureau of Labor Statistics salary data inside).",  # a fee word is still a fee
    "Median salary per BLS is ₹40,00,000.",  # only US-dollar figures
    "The salary is $120k according to BLS, with placement support.",
])
def test_other_amounts_and_salary_promises_stay_blocked(text):
    assert compliance.find_price(text) is not None


def test_loader_never_uses_the_salary_exception(db):
    from app.knowledge.loader import LoadError
    with pytest.raises(LoadError):
        load_courses(db, b"name,duration,mode,audience\nX,1,2,Median BLS salary $100\n", "t.csv", None)


def test_us_abbreviation_does_not_split_the_sentence():
    spans = compliance.sentence_spans("Data from the U.S. Bureau of Labor Statistics shows a wage of $1. Next one.")
    assert len(spans) == 2
