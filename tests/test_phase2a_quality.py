"""Content-quality fixes (8 Dec root cause): evidence discovery and passages, per-section allocation, the staged
multi-model pipeline (editorial pass guard, batched verify/repair, metadata role with fallback, checkpoint resume),
de-duplication, truncation handling, and Gate 2 regeneration. No network, no real model."""
import json

import pytest
from sqlalchemy import select

from app import gateway
from app.blog import evidence as ev
from app.blog import pipeline
from app.jobs import handlers
from app.models import AuditLog, Job
from app.research import topics as T
from tests.conftest import make_user
from tests.test_phase2a_blog import SOURCE_TEXT, course, make_topic, pages, responder  # noqa: F401


@pytest.fixture(autouse=True)
def _sections_mode(monkeypatch):
    """These tests drive the section-by-section path (kept for long guides); the single-request marketing path
    is tested in test_marketing_blog.py."""
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "blog_generation_mode", "sections")

LONG_PAGE = "\n".join(
    ["## Overview of the framework"] +
    [f"Paragraph {i} about deployment pipelines, logging, monitoring and unrelated operations detail number {i} "
     f"that pads the page with text the topic does not need at all." for i in range(30)] +
    ["## Key features",
     ("It's framework-agnostic. You can use any JavaScript web framework that you like including React, Angular and "
     "Vue.js, and the toolchain is based on npm, TypeScript and webpack for building web parts.")])


def test_relevant_passage_deep_in_a_long_page_is_kept():
    """The 8 Dec failure: a true fact sat beyond the 1,600-character cut and was removed as unsupported."""
    ps = ev.select_passages(LONG_PAGE, {"framework", "react", "web", "parts", "javascript"}, budget=1200)
    text = ev.render_passages(ps)
    assert "React, Angular and Vue.js" in text and "[Key features]" in text
    assert len(text) <= 1400


def test_related_links_stay_in_the_same_documentation_section():
    seed = "https://learn.example.com/en-us/sharepoint/dev/spfx/overview"
    links = [["https://learn.example.com/en-us/sharepoint/dev/spfx/web-parts/overview", "Overview of web parts"],
             ["https://learn.example.com/en-us/sharepoint/dev/sp-add-ins/rest", "REST services"],
             ["https://learn.example.com/en-us/azure/web-parts", "Azure web parts"],  # other section
             ["https://evil.example.com/en-us/sharepoint/dev/x", "SharePoint web parts"],  # other host
             ["https://learn.example.com/en-us/sharepoint/dev/spfx/search?q=web", "search web parts"]]  # query
    got = ev.related_links(seed, links, {"web", "parts", "sharepoint"}, exclude=set())
    assert [u for _, u in got] == ["https://learn.example.com/en-us/sharepoint/dev/spfx/web-parts/overview",
                                   "https://learn.example.com/en-us/sharepoint/dev/sp-add-ins/rest"]


def test_page_links_keep_same_host_https_only():
    html = ('<a href="/a/b">B</a><a href="http://h.example.com/c">plain</a><a href="https://x.example.com/d">x</a>'
            '<a href="https://u:p@h.example.com/e">cred</a><a href="b#frag">frag</a><a href="javascript:alert(1)">j</a>')
    assert ev.page_links(html, "https://h.example.com/a/index") == [
        ["https://h.example.com/a/b", "B"]]


def test_build_discovers_related_pages_and_honours_robots(db, course, monkeypatch):  # noqa: F811
    fetched = []

    def cached(db_, url, run, need_links=False):
        fetched.append(url)
        return f"Page {url[-12:]}", SOURCE_TEXT, "0" * 64
    monkeypatch.setattr(ev, "_cached_page", cached)
    monkeypatch.setattr(ev, "sources", lambda kind: {
        "doc": [{"course_id": "103", "url": "https://www.selenium.dev/documentation/webdriver/", "term": "WebDriver",
                 "note": "Selenium"}], "wiki": [], "soc": [{"course_id": "103", "term": "15-1253", "note": "QA"}]}[kind])
    monkeypatch.setattr(ev, "links_for", lambda db_, url: [
        ["https://www.selenium.dev/documentation/webdriver/drivers/", "WebDriver browser drivers"],
        ["https://www.selenium.dev/documentation/webdriver/blocked/", "WebDriver blocked page"],
        ["https://www.selenium.dev/blog/", "Selenium blog"]])
    monkeypatch.setattr(ev, "robots_allows", lambda url, **kw: "blocked" not in url)
    pack = ev.build(db, make_topic(db))
    urls = [s["url"] for s in pack["sources"]]
    assert "https://www.selenium.dev/documentation/webdriver/drivers/" in urls
    assert not any("blocked" in u for u in fetched)  # robots.txt refused it: never fetched
    assert all(s["kind"] != "official_statistic" for s in pack["sources"])  # explainer intent: no wage figures
    assert all(s["passages"] and s["excerpt"] for s in pack["sources"])


def test_allocation_gives_each_section_its_own_passages():
    src = {"id": "S1", "excerpt": "x", "passages": [{"h": "Drivers", "t": "chromedriver drives Chrome. " * 20},
                                                     {"h": "Grid", "t": "Grid runs tests in parallel. " * 20}]}
    a = ev.allocate(src, {"grid", "parallel"}, 600)
    assert "Grid runs" in a["excerpt"] and "chromedriver" not in a["excerpt"]


def test_dedupe_removes_a_sentence_repeated_in_a_later_section():
    rep = "Selenium Grid runs WebDriver tests in parallel on several machines and browsers [S3]."
    _intro, secs, _faq, n = pipeline.dedupe("Intro text that is fine.", [("A", rep + " Other words here entirely."),
                                                                       ("B", rep + " Something new is said.")], [])
    assert n == 1 and rep in secs[0][1] and rep not in secs[1][1]


def test_cut_off_answer_loses_its_unfinished_sentence():
    assert pipeline._complete_sentences("One fact [S1]. Two facts [S2]. And then the model stopp") == \
        "One fact [S1]. Two facts [S2]."


class _W(pipeline.Writer):
    def __init__(self, answer):
        self.report, self.stats, self._answer, self.answer = {}, {}, answer, ""

    def call(self, task, prompt, schema=None, **kw):
        return gateway.Completion(self._answer, 1, 1, "m", "fake")

    def gen(self, task, prompt, system="", schema=None, **kw):
        text = self._answer
        return gateway.Completion(text, 1, 1, "m", "fake", data=json.loads(text) if schema else None)


SRC = [{"id": "S1", "publisher": "Selenium", "title": "Grid",
        "excerpt": "Grid runs WebDriver tests in parallel across 4 machines.", "passages": []}]
DRAFT = ("Grid spreads WebDriver tests across machines [S1]. It runs them in parallel [S1]. This saves wall-clock "
         "time on large suites. Teams use it to cover several browsers. Results come back to one place. " * 3)


def test_editorial_pass_is_kept_only_when_it_keeps_facts_and_citations():
    good = DRAFT.replace("It runs them in parallel [S1].", "Tests run in parallel [S1].")
    assert _W(good).edit("Grid", DRAFT, SRC, "1. Grid", "prev") == good.strip()
    no_cites = pipeline.CITE.sub("", DRAFT)
    assert _W(no_cites).edit("Grid", DRAFT, SRC, "1. Grid", "prev") == DRAFT  # citations dropped: draft stands
    new_number = DRAFT + " Grid supports 250 nodes [S1]."
    w = _W(new_number)
    assert w.edit("Grid", DRAFT, SRC, "1. Grid", "prev") == DRAFT and w.report["edits_rejected"] == 1


def test_metadata_role_output_is_validated_with_rule_fallback():
    intro = ("Selenium WebDriver drives a real browser from test code, the way a person would, through a driver "
             "for each browser. This guide explains how commands travel and how to run tests on many machines.")
    ok = json.dumps({"meta_title": "Selenium WebDriver: How It Drives Browsers",
                     "meta_description": "How Selenium WebDriver drives a real browser through a driver per browser, "
                                         "and how to run WebDriver tests on several machines."})
    t, d, src = pipeline.seo_meta(_W(ok), "Selenium WebDriver: How It Works", intro, "selenium webdriver")
    assert src == "model" and t.endswith("| CyberAscent") and len(t) <= 60 and 120 <= len(d) <= 155
    bad = json.dumps({"meta_title": "Best Course Ever", "meta_description": "Enroll for $499 today."})
    t, d, src = pipeline.seo_meta(_W(bad), "Selenium WebDriver: How It Works", intro, "selenium webdriver")
    assert src == "rules" and "$" not in d and 70 <= len(d) <= 155 and d.endswith("browser.")
    long = json.dumps({"meta_title": "Selenium WebDriver: How It Drives Browsers",
                       "meta_description": "Selenium WebDriver drives a real browser from test code through a driver "
                                           "for each browser, the way a person would. It also explains how commands "
                                           "travel and how to run tests on many machines."})
    t, d, src = pipeline.seo_meta(_W(long), "Selenium WebDriver: How It Works", intro, "selenium webdriver")
    assert src == "model" and d.startswith("Selenium WebDriver drives") and d.endswith(".") and len(d) <= 155


def test_failed_attempt_resumes_from_the_checkpoint(db, course, pages, tmp_path, monkeypatch):  # noqa: F811
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "media_dir", str(tmp_path))
    log, briefs = [], []
    base = responder(log)
    state = {"fail": True}

    def answer(system, prompt, schema):
        if schema and "sections" in schema.get("properties", {}):
            briefs.append(1)
        if schema and "verdict" in schema.get("properties", {}) and state["fail"]:
            raise gateway.ModelError("verifier crashed")
        return base(system, prompt, schema)
    topic = make_topic(db)
    with pytest.raises(gateway.ModelError):
        pipeline.generate(db, topic, gateway.FakeProvider(answer))
    assert (tmp_path / pipeline.external_ref(topic) / "checkpoint.json").exists()
    drafted = sum("Write the body" in p for p in log)
    state["fail"] = False
    item = pipeline.generate(db, topic, gateway.FakeProvider(answer))
    assert len(briefs) == 1 and sum("Write the body" in p for p in log) == drafted  # nothing written twice
    assert item.current_version.meta["run"]["resumed"] == ["brief", "drafts"]
    assert not (tmp_path / pipeline.external_ref(topic) / "checkpoint.json").exists()


def test_regenerate_makes_a_new_pending_version(db, course, pages, monkeypatch):  # noqa: F811
    log = []
    monkeypatch.setattr(pipeline, "generate", lambda db_, t, provider=None, fresh=False, **kw:
                        _real_generate(db_, t, gateway.FakeProvider(responder(log)), fresh=fresh))
    topic = make_topic(db, status="approved")
    out = handlers.blog_generate(db, Job(id=0, kind="blog.generate", business_key="a", payload={"topic_id": topic.id}))
    item_id = out["item_id"]
    owner, viewer = make_user(db, "marketing_owner"), make_user(db, "admin")
    with pytest.raises(T.TopicError, match="marketing owner"):
        T.regenerate(db, item_id, viewer)
    T.regenerate(db, item_id, owner)
    with pytest.raises(T.TopicError, match="already being prepared"):
        T.regenerate(db, item_id, owner)  # double click: one regeneration only
    job = db.scalar(select(Job).where(Job.business_key == f"generate:topic:{topic.id}:regen1"))
    assert job.payload == {"topic_id": topic.id, "regenerate": True}
    log.append("— second draft —")
    out2 = handlers.blog_generate(db, job)
    assert out2["outcome"] == "submitted" and out2["item_id"] == item_id
    assert topic.status == "drafted"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "content.regenerate_requested"))
    for _ in range(2):
        T.regenerate(db, item_id, owner)
        topic.status = "drafted"  # as the drafting job leaves it
    with pytest.raises(T.TopicError, match="3 times"):
        T.regenerate(db, item_id, owner)


_real_generate = pipeline.generate


def test_citation_variants_are_normalised():
    t = "A fact [[S1]]. Another [SOURCE S3]. Two [S1, S2]. Empty []. Twice [S2] [S2]. Bad [S9]."
    assert pipeline.fix_citations(t, {"S1", "S2", "S3"}) == \
        "A fact [S1]. Another [S3]. Two [S1][S2]. Empty. Twice [S2]. Bad."


def test_restated_sentence_is_caught_as_a_repeat():
    a = "HDFS targets batch processing because applications need streaming access to large data sets [S1]."
    b = "Because applications need streaming access to large data sets, HDFS targets batch processing [S1]."
    assert pipeline._repeats(b, [a]) and not pipeline._repeats(b, ["NameNode manages the namespace [S1]."])


def test_meta_description_fallback_never_ends_mid_clause():
    intro = ("The Hadoop HDFS architecture relies on NameNodes for namespace control and DataNodes for storage "
             "replication across hundreds of machines that may experience frequent failures [S1].")
    d = pipeline.meta_description(intro, "hadoop hdfs architecture")
    assert d.endswith(".") and len(d) <= 155 and not d.endswith("may.")


def test_off_topic_seed_pages_are_not_used(db, course, monkeypatch):  # noqa: F811
    fetched = []
    monkeypatch.setattr(ev, "_cached_page", lambda db_, url, run, need_links=False: fetched.append(url) or
                        ("P", SOURCE_TEXT, "0" * 64))
    monkeypatch.setattr(ev, "links_for", lambda db_, url: [])
    monkeypatch.setattr(ev, "sources", lambda kind: {
        "doc": [{"course_id": "103", "url": "https://x.example.org/webdriver", "term": "WebDriver overview",
                 "note": "Selenium"},
                {"course_id": "103", "url": "https://x.example.org/ide", "term": "Selenium IDE architecture",
                 "note": "Selenium"}], "wiki": [], "soc": []}[kind])
    t = make_topic(db)
    t.keyword = "webdriver browser drivers"
    ev.build(db, t)
    assert fetched == ["https://x.example.org/webdriver"]


def test_product_claim_needs_a_vendor_source():
    """A capability sentence cited only to a non-vendor source fails in code, before any model is asked."""
    w = pipeline.Writer.__new__(pipeline.Writer)
    vendor = {"id": "S1", "kind": ev.VENDOR, "publisher": "Microsoft", "title": "Docs",
              "excerpt": "Power BI Embedded lets developers embed reports in their own applications."}
    other = {"id": "S2", "kind": "reference", "publisher": "Wikipedia", "title": "Power BI",
             "excerpt": "Power BI is a business analytics service. It supports row-level security for reports."}
    w.pack, w.by_id = {"sources": [vendor, other]}, {"S1": vendor, "S2": other}
    ok, why = w.verdict("Power BI supports row-level security for embedded reports [S2].", [vendor, other])
    assert not ok and "vendor" in why


def test_table_header_is_not_checked_and_failing_rows_go_whole():
    """9 Dec, item 8: the header row was 'unsupported', repaired into prose and the comparison table broke."""
    block = ("The following table compares the expression types.\n\n| Type | Scope |\n|---|---|\n"
             "| FIXED | Only the listed dimensions [S1] |\n| INCLUDE | Teleports the view [S1] |")
    units = pipeline.sentences(block)
    assert "| Type | Scope |" not in units and len(units) == 3
    w = pipeline.Writer.__new__(pipeline.Writer)
    w.report = {"removed": 0, "removed_sentences": []}
    assert w.verdict(units[0], [])[1] == "navigation"
    b = {"text": block}
    w._remove(b, "| INCLUDE | Teleports the view [S1] |")
    assert b["text"].rstrip().endswith("| FIXED | Only the listed dimensions [S1] |") and "| Type |" in b["text"]
    w._remove(b, "| FIXED | Only the listed dimensions [S1] |")
    assert "|" not in b["text"] and "following table" not in b["text"]


def test_meta_description_prefers_a_sentence_that_stands_alone():
    intro = ("These calculations are defined using curly braces and can scope results based on fixed, included, or "
             "excluded dimensions relative to the view [S1]. Tableau level of detail expressions compute aggregations "
             "at a granularity you choose, independent of the dimensions in the view [S1].")
    d = pipeline.meta_description(intro, "tableau level of detail expressions")
    assert d.startswith("Tableau level of detail") and " ." not in d


def test_repeated_citations_are_shown_once_per_run():
    text = ("FIXED ignores view filters [S1]. It uses listed dimensions [S1]. INCLUDE adds view dimensions [S2]. "
            "EXCLUDE removes them [S2].\n| FIXED | listed [S1] |\n| INCLUDE | view [S1] |")
    out = pipeline.collapse_citations(text)
    assert out.split("\n")[0] == ("FIXED ignores view filters. It uses listed dimensions [S1]. INCLUDE adds view "
                                  "dimensions. EXCLUDE removes them [S2].")
    assert out.count("[S1] |") == 2  # table rows keep theirs


def test_tidying_keeps_dotted_names():
    out = pipeline.fix_citations("An instance of the .NET Core service is injected [S2] . It reads .json files [S2] .")
    assert "the .NET Core" in out and "reads .json files [S2]." in out and "[S2] ." not in out


def test_diagram_labels_match_by_words_not_exact_phrase():
    raw = {"type": "layers", "title": "HDFS", "items": [
        {"label": "NameNode metadata", "detail": "x"}, {"label": "DataNode blocks", "detail": "y"},
        {"label": "Client reads", "detail": "z"}, {"label": "Quantum cache", "detail": "not in the text"}]}
    article = "The NameNode stores the metadata. Each DataNode keeps blocks. A client reads from DataNodes."
    spec = pipeline.diagram_spec(raw, article)
    assert spec and [i["label"] for i in spec["items"]] == ["NameNode metadata", "DataNode blocks", "Client reads"]


def test_comparison_without_columns_becomes_a_list_and_citation_debris_is_cleaned():
    raw = {"type": "comparison", "title": "Scopes", "items": [
        {"label": "FIXED", "a": "Uses only specified dimensions.", "b": "x"},
        {"label": "INCLUDE", "a": "Adds dimensions.", "b": "y"}, {"label": "EXCLUDE", "a": "Removes them.", "b": "z"}]}
    spec = pipeline.diagram_spec(raw, "FIXED, INCLUDE and EXCLUDE expressions.")
    assert spec["type"] == "layers" and spec["items"][0]["detail"] == "Uses only specified dimensions."
    assert "columns" not in spec
    assert pipeline.fix_citations("filters [S2], [S1].") == "filters [S2][S1]."
    assert pipeline.collapse_citations("It honours filters, [S1]. It is fixed [S1].") == \
        "It honours filters. It is fixed [S1]."
