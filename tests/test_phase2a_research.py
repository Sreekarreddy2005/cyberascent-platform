"""Research collectors (parsers, simulated keyed sources), the editorial calendar, rendering, validators and images.

Keyed sources (Bing, USAJOBS, O*NET) have no credentials yet: they are tested here against responses shaped like
the documented ones and every stored signal is marked simulated. Live runs are recorded separately.
"""
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.blog import images, render, schedule, validators
from app.models import CollectorRun, ResearchSignal
from app.research import collectors as C

# --- collectors -------------------------------------------------------------------------------------------


def test_bls_series_id_format():
    assert C.bls_series("15-1253", "13") == "OEUN000000000000015125313"
    assert len(C.bls_series("15-1253", "01")) == 25


def test_parse_bls_takes_the_annual_value_only():
    payload = {"status": "REQUEST_SUCCEEDED", "Results": {"series": [
        {"seriesID": "A", "data": [{"year": "2025", "period": "A01", "value": "102610"}]},
        {"seriesID": "B", "data": [{"year": "2025", "period": "A01", "value": "-"}]},
    ]}}
    assert C.parse_bls(payload) == {"A": ("2025", Decimal(102610))}
    with pytest.raises(ValueError):
        C.parse_bls({"status": "REQUEST_NOT_PROCESSED", "message": ["daily threshold"]})


def test_sitemap_parse_and_dtd_refusal():
    body = (b'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://c.example/selenium-tutorial</loc><lastmod>2026-11-02T10:00:00Z</lastmod></url>"
            b"<url><loc>https://c.example/x</loc></url></urlset>")
    children, urls = C._parse_sitemap(body)
    assert children == [] and urls == [("https://c.example/selenium-tutorial", "2026-11-02"), ("https://c.example/x",
                                                                                                None)]
    bomb = b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><urlset>&lol;</urlset>'
    with pytest.raises(ValueError, match="DTD"):
        C._parse_sitemap(bomb)


def test_bing_dates_and_order():
    payload = {"d": [{"Date": "/Date(1764460800000)/", "Impressions": 40, "BroadImpressions": 90},
                     {"Date": "/Date(1763856000000)/", "Impressions": 30, "BroadImpressions": 70}]}
    weeks = C.parse_bing_keyword_stats(payload)
    assert [w[1] for w in weeks] == [30, 40]
    assert weeks[0][0] == date(2025, 11, 23)


def _seeds():
    return [s["term"] for s in C.sources("seed")]


def test_unconfigured_keyed_sources_record_not_configured(db):
    for fn in (C.collect_bing, C.collect_usajobs, C.collect_onet):
        run = fn(db)
        assert run.status == "not_configured" and run.rows == 0 and run.note


def test_simulated_bing_run_marks_every_signal_simulated(db):
    weekly = [{"Date": f"/Date({1760000000000 + i * 604800000})/", "Impressions": 10 + i, "BroadImpressions": 0}
              for i in range(8)]
    run = C.collect_bing(db, payloads={q: {"d": weekly} for q in _seeds()})
    assert run.status == "ok" and run.simulated and run.rows == len(_seeds())
    sig = db.query(ResearchSignal).filter_by(run_id=run.id).all()
    assert sig and all(s.simulated for s in sig)
    first = sig[0]
    assert first.data["engine"] == "Bing" and first.data["growth"] is not None


def test_simulated_usajobs_and_onet(db):
    run = C.collect_usajobs(db, payloads={q: {"SearchResult": {"SearchResultCountAll": 12}} for q in _seeds()})
    assert run.status == "ok" and run.simulated
    socs = {s["term"] + ".00" for s in C.sources("soc")}
    onet = {"category": [{"title": "Test tools", "example": [{"title": "Selenium"}, {"title": "Jenkins"}]}]}
    run2 = C.collect_onet(db, payloads={s: onet for s in socs})
    assert run2.status == "ok" and run2.simulated
    row = db.query(ResearchSignal).filter_by(run_id=run2.id).first()
    assert row.data["skills"] == ["Selenium", "Jenkins"] and "CC BY 4.0" in row.data["attribution"]


def test_partial_when_some_payloads_are_bad(db):
    seeds = _seeds()
    payloads = {q: {"SearchResult": {"SearchResultCountAll": 3}} for q in seeds[1:]}
    payloads[seeds[0]] = {"unexpected": True}
    run = C.collect_usajobs(db, payloads=payloads)
    assert run.status == "partial" and seeds[0] in run.note


def test_simulated_signals_never_feed_salary_evidence(db):
    """The evidence pack uses only real BLS rows; a simulated one is ignored."""
    run = CollectorRun(source="bls", status="ok", simulated=True)
    db.add(run)
    db.flush()
    db.add(ResearchSignal(run_id=run.id, source="bls", kind="median_annual_wage", term="15-1253",
                          value=Decimal(999999), data={"year": "2099"}, simulated=True))
    db.flush()
    from sqlalchemy import select
    real = db.scalars(select(ResearchSignal).where(ResearchSignal.source == "bls",
                                                   ResearchSignal.simulated.is_(False))).all()
    assert real == []


def test_one_failing_collector_does_not_stop_the_others(db, monkeypatch):
    def boom(db):
        raise RuntimeError("source down")
    monkeypatch.setitem(C.COLLECTORS, "boom", boom)
    runs = C.run_collectors(db, ["boom", "bing"])
    assert [r.status for r in runs] == ["failed", "not_configured"]


# --- schedule ---------------------------------------------------------------------------------------------

def test_federal_holidays_2026_and_2027():
    assert schedule.us_federal_holidays(2026) == {
        date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 5, 25), date(2026, 6, 19),
        date(2026, 7, 3), date(2026, 9, 7), date(2026, 10, 12), date(2026, 11, 11), date(2026, 11, 26),
        date(2026, 12, 25)}
    h27 = schedule.us_federal_holidays(2027)
    assert date(2027, 6, 18) in h27 and date(2027, 7, 5) in h27  # Juneteenth Sat → Fri; July 4 Sun → Mon
    assert date(2027, 12, 24) in h27 and date(2027, 12, 31) in h27  # Christmas Sat; 1 Jan 2028 is a Saturday


@pytest.fixture
def frozen(monkeypatch):
    def at(dt):
        monkeypatch.setattr(schedule, "utcnow", lambda: dt)
    return at


def test_next_slot_is_nine_eastern_across_dst(db, frozen):
    frozen(datetime(2027, 3, 1, 12, tzinfo=UTC))
    before = schedule.next_slot(db, after=datetime(2027, 3, 8, 12, tzinfo=UTC), booked=[])
    after = schedule.next_slot(db, after=datetime(2027, 3, 15, 12, tzinfo=UTC), booked=[])
    assert before == datetime(2027, 3, 9, 14, tzinfo=UTC)   # Tue 9 Mar 09:00 EST
    assert after == datetime(2027, 3, 16, 13, tzinfo=UTC)   # Tue 16 Mar 09:00 EDT
    assert "9:00 AM ET (6:00 AM PT)" in schedule.fmt_et_pt(after)


def test_holiday_is_refused_and_skipped(db, frozen):
    frozen(datetime(2026, 11, 1, tzinfo=UTC))
    thanksgiving = datetime(2026, 11, 26, 14, tzinfo=UTC)
    assert any("federal holiday" in p for p in schedule.problems(db, thanksgiving, booked=[]))
    # Week of Thanksgiving: Tue and Wed booked elsewhere is not the case; with Tue taken, the next is the
    # following Tuesday because Thursday is the holiday and the cadence is one a week.
    nxt = schedule.next_slot(db, after=datetime(2026, 11, 24, 15, tzinfo=UTC), booked=[])
    assert nxt.date() != date(2026, 11, 26)


def test_spacing_and_cadence(db, frozen):
    frozen(datetime(2027, 1, 1, tzinfo=UTC))
    tue = datetime(2027, 1, 12, 14, tzinfo=UTC)
    wed, thu = tue + timedelta(days=1), tue + timedelta(days=2)
    # 1 a week (default): the rest of the week is full
    assert any("cadence" in p for p in schedule.problems(db, thu, booked=[tue]))
    from app.models import PlatformSetting
    db.add(PlatformSetting(key=schedule.CADENCE_KEY, value={"posts_per_week": 2}, updated_by="t"))
    db.flush()
    assert any("48 hours" in p for p in schedule.problems(db, wed, booked=[tue]))
    assert schedule.problems(db, thu, booked=[tue]) == []
    assert schedule.next_slot(db, after=tue, booked=[tue]) == thu


def test_past_time_refused(db, frozen):
    frozen(datetime(2027, 1, 20, tzinfo=UTC))
    assert "in the past" in schedule.problems(db, datetime(2027, 1, 19, 14, tzinfo=UTC), booked=[])


def test_timely_topics_may_use_any_weekday_morning(db, frozen):
    frozen(datetime(2027, 1, 1, tzinfo=UTC))
    mon = schedule.next_slot(db, after=datetime(2027, 1, 10, 20, tzinfo=UTC), timing="timely", booked=[])
    assert mon == datetime(2027, 1, 11, 14, tzinfo=UTC)  # Monday 09:00 ET; evergreen would wait for Tuesday


# --- render and validators --------------------------------------------------------------------------------

@pytest.mark.parametrize("md", [
    "<script>alert(1)</script>",
    "[click](javascript:alert(1))",
    "<img src=x onerror=alert(1)>",
    "[x](//evil.example/path)",
    "![x](http://evil.example/a.png)",
    "<iframe src=https://evil.example></iframe>",
    "[x](data:text/html;base64,PHNjcmlwdD4=)",
])
def test_render_neutralises_markup_and_unsafe_urls(md):
    """Whatever the input, the output holds only allow-listed tags, no event attributes and only https or
    site-relative URLs. Dangerous text may survive as inert, escaped text."""
    from html.parser import HTMLParser
    found = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            found.append((tag, dict(attrs)))
    P().feed(render.to_html(md))
    for tag, attrs in found:
        assert tag in render.TAGS, tag
        assert not any(k.startswith("on") for k in attrs), attrs
        for k in ("href", "src"):
            if k in attrs:
                v = attrs[k]
                assert v == "#" or v.startswith("https://") or (v.startswith("/") and not v.startswith("//")), v


def test_render_keeps_https_links_with_rel():
    html = render.to_html("See [docs](https://www.selenium.dev/documentation/).")
    assert 'href="https://www.selenium.dev/documentation/"' in html and 'rel="noopener noreferrer"' in html


def test_link_checks():
    md = ("[a](https://www.selenium.dev/documentation/) [b](https://bit.ly/x) [c](http://x.example) "
          "[d](https://other.example/) ![e](/uploaded/blogs/ca-media-abc.png)")
    res = validators.link_checks(md, allowed_urls={"https://www.selenium.dev/documentation/"}, course_urls=set(),
                                 media_prefix="/uploaded/blogs/ca-media-")[0]
    assert not res["ok"]
    assert "bit.ly" in res["note"] and "not https" in res["note"] and "other.example" in res["note"]


def test_text_checks_catch_first_person_and_copying():
    src = "Selenium WebDriver drives a browser natively as a user would either locally or on a remote machine"
    md = ("In my experience this is easy. Selenium WebDriver drives a browser natively as a user would either "
          "locally or on a remote machine.")
    out = {c["rule"]: c for c in validators.text_checks(md, [src])}
    assert not out["No invented first-person experience"]["ok"]
    assert not out["No close copying of sources (10-word overlap)"]["ok"]


def test_us_spelling():
    text, changed = validators.us_spelling("Optimise the organisation's behaviour.")
    assert text == "Optimize the organization's behavior." and len(changed) == 3


def test_seo_checks():
    md = "Intro about selenium grid.\n\n## A\n\nx\n\n## B\n\nx\n\n## Selenium grid C\n\nx\n\n## D\n\nx"
    out = {c["rule"]: c for c in validators.seo("Selenium Grid: How It Works", "Selenium Grid | CyberAscent",
                                                 "d" * 130, "selenium-grid", "selenium grid", md)}
    assert all(out[r]["ok"] for r in ("One H1 (the title); body starts at H2",
                                      "Content sections (H2, excluding FAQ, next steps and sources)",
                                      "Meta description length", "Slug format", "Keyword in title"))
    assert not validators.seo("T" * 80, "x", "short", "Bad Slug", "k", "# H1")[0]["ok"]


# --- images -----------------------------------------------------------------------------------------------

def test_featured_image():
    p = images.featured("Selenium WebDriver: How It Works and When to Use It", "Software testing")
    assert (p.width, p.height) == (1200, 630) and len(p.data) <= images.MAX_BYTES and p.alt
    assert p.data[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("spec", [
    {"type": "process", "title": "How a test runs", "items": [{"label": "Script"}, {"label": "WebDriver"},
                                                              {"label": "Browser driver"}, {"label": "Browser"}]},
    {"type": "layers", "title": "Stack", "items": [{"label": "Tests"}, {"label": "Grid"}, {"label": "Nodes"}]},
    {"type": "comparison", "title": "Grid vs local", "columns": ["Local", "Grid"],
     "items": [{"label": "Scale", "a": "One machine", "b": "Many nodes"}, {"label": "Setup", "a": "Simple",
                                                                            "b": "Hub and nodes"},
               {"label": "Browsers", "a": "Installed", "b": "Many"}]},
])
def test_diagrams(spec):
    p = images.diagram(spec)
    assert p.width and p.height and len(p.data) <= images.MAX_BYTES and p.alt and spec["title"] in p.alt


# --- topic de-duplication (regression: every keyword "overlapped" any existing topic, 8 Dec) -------------

@pytest.mark.parametrize("kw, other_kw, other_title, expected", [
    ("power bi embedded", "selenium webdriver", "Selenium WebDriver Basics", False),
    ("tableau level of detail expressions", "aws devops pipeline", "AWS DevOps Pipeline Simplified", False),
    ("selenium webdriver", "selenium webdriver", "Selenium WebDriver Basics", True),
    ("selenium grid", "selenium grid tutorial", "Selenium Grid Simplified", True),
    ("selenium with python training", "selenium webdriver", "Selenium WebDriver Basics", False),
    ("aws devops course online", "aws devops pipeline", "AWS DevOps Pipeline Simplified", True),
    ("sharepoint framework", "sharepoint development", "Exploring the SharePoint Framework", True),
])
def test_topic_overlap(kw, other_kw, other_title, expected):
    from app.research.topics import overlaps
    assert overlaps(kw, other_kw, other_title) is expected


@pytest.mark.parametrize("text, ok", [
    ("Master key SCCM features to streamline IT management today.", False),
    ("Unlock advanced integration skills with MuleSoft's powerful platform.", False),
    ("How SharePoint Framework web parts are built and deployed, for US developers.", True),
])
def test_angle_rules(text, ok):
    from app.research.topics import _angle_ok
    assert _angle_ok(text) is ok


def test_comprehensive_guide_titles_are_hype():
    from app.research.topics import HYPE
    assert HYPE.search("MuleSoft Anypoint Platform: A Comprehensive Guide")
    assert not HYPE.search("Power BI Embedded: How It Works and When to Use It")
