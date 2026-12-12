"""Evidence pack for one approved topic: the only facts an article may state.

Sources: curated vendor documentation for the course (knowledge/sources.csv), the release note behind a
time-sensitive topic, **related pages of the same vendor documentation found from those seed pages**, the Wikipedia
summary for background, and (for career or commercial topics only) official BLS figures for a related occupation.
Course facts come from the knowledge base (never `review_notes`).

Why discovery and passages (measured 8 Dec, topic 7): the first version gave the writer one 1,600-character excerpt
of one vendor page plus an 808-character Wikipedia summary, about 600 tokens of facts for an 800-word article. The
claim check then correctly removed sentences the excerpt could not support, including true ones the cut had dropped
("SPFx supports React, Angular and Vue.js"). Now:

* each seed page's links are ranked against the topic and up to RELATED_PAGES pages are fetched from the **same host
  and documentation section** (allow-list = that host; robots.txt honoured; the SSRF-safe fetcher as always);
* every page is split into headed passages; the most relevant ones, up to PAGE_CHARS per page, are kept;
* the writer later receives, per section, the passages most relevant to that section (`allocate`), so sections draw
  on different facts instead of all reusing one excerpt.

Fetched pages are cached for 30 days by URL with a content hash. Everything fetched is untrusted, quoted data.
"""
import hashlib
import re
from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CollectorRun, Course, ResearchSignal, Topic
from app.net import FetchError, fetch, robots_allows
from app.research.collectors import sources
from app.research.text import html_to_text, terms
from app.security import utcnow

PAGE_CHARS = 6000       # most relevant passages kept per page (was one 1,600-character excerpt)
PASSAGE_CHARS = 700     # target size of one passage
RELATED_PAGES = 4       # pages discovered from the seed pages' links, per topic
MAX_LINKS = 300         # links remembered per page
CACHE_DAYS = 30
VENDOR = "vendor"
WAGE_INTENTS = {"career", "commercial"}
GENERIC = {"architecture", "basics", "overview", "guide", "introduction", "components", "features", "explained",
           "tutorial", "fundamentals", "course", "online", "training", "how", "works", "use", "key", "best",
           "learn", "certification", "jobs", "career", "salary", "vs", "examples", "concepts"}  # BLS figures only where pay is the reader's question


def _clean(text: str) -> str:
    """Untrusted text, reduced to plain prose: no control characters, no URLs, no markup look-alikes."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)
    text = re.sub(r"https?://\S+", "", text)
    text = text.replace("<<", "«").replace(">>", "»")
    return re.sub(r"[ \t]+", " ", text).strip()


class _Links(HTMLParser):
    """(href, anchor text) pairs of a page, as written. Resolved and filtered by the caller."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.href, self.text, self.out = None, "", []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href, self.text = dict(attrs).get("href"), ""

    def handle_data(self, data):
        if self.href is not None:
            self.text += data

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.out.append((self.href, " ".join(self.text.split())[:160]))
            self.href = None


def page_links(html: str, base_url: str) -> list[list[str]]:
    """Same-host https links of a page, fragments removed, de-duplicated, at most MAX_LINKS."""
    p = _Links()
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001, S110 — malformed HTML yields fewer links, never an error
        pass
    host, seen, out = urlsplit(base_url).hostname, set(), []
    for href, text in p.out:
        u = urljoin(base_url, href).split("#")[0]
        s = urlsplit(u)
        if s.scheme != "https" or s.hostname != host or s.username or u in seen or u == base_url:
            continue
        seen.add(u)
        out.append([u, text])
        if len(out) >= MAX_LINKS:
            break
    return out


def _cached_page(db: Session, url: str, run: CollectorRun, need_links: bool = False) -> tuple[str, str, str] | None:
    """(title, text, sha256) of a page, from a fetch at most 30 days old, else fetched now. Links are stored with
    the page (data["links"]); a cached page saved without them is fetched again when links are needed."""
    hit = db.scalar(select(ResearchSignal).where(ResearchSignal.source == "evidence", ResearchSignal.url == url,
                                                 ResearchSignal.fetched_at > utcnow() - timedelta(days=CACHE_DAYS))
                    .order_by(ResearchSignal.id.desc()).limit(1))
    if hit is not None and not (need_links and "links" not in hit.data):
        return hit.title or "", hit.data.get("text", ""), hit.data.get("sha256", "")
    host = urlsplit(url).hostname
    try:
        r = fetch(url, allow={host}, accept=("text/html", "application/json"))
    except FetchError:
        return None
    if r.status != 200:
        return None
    links: list[list[str]] = []
    if r.content_type == "application/json":
        import json
        d = json.loads(r.body)
        title, text = d.get("title", ""), d.get("extract", "")
    else:
        html = r.text()
        title, text = html_to_text(html)
        links = page_links(html, url)
    sha = hashlib.sha256(r.body).hexdigest()
    db.add(ResearchSignal(run_id=run.id, source="evidence", kind="page", term=(title or url)[:200], title=title[:500],
                          url=url, data={"text": text[:60000], "sha256": sha, "links": links}))
    run.rows += 1
    db.flush()
    return title, text, sha


def links_for(db: Session, url: str) -> list[list[str]]:
    row = db.scalar(select(ResearchSignal).where(ResearchSignal.source == "evidence", ResearchSignal.url == url)
                    .order_by(ResearchSignal.id.desc()).limit(1))
    return list((row.data or {}).get("links", [])) if row is not None else []


def _section_prefix(path: str) -> str:
    """The documentation section a seed page belongs to: its grandparent directory (at least two segments)."""
    parts = [p for p in path.split("/") if p]
    keep = max(2, len(parts) - 2) if len(parts) > 2 else len(parts) - 1
    return "/" + "/".join(parts[:max(keep, 1)])


def related_links(seed_url: str, links: list[list[str]], q: set[str], exclude: set[str]) -> list[tuple[int, str]]:
    """Links of a seed page in the same host and documentation section, scored by overlap with the topic terms."""
    seed = urlsplit(seed_url)
    prefix = _section_prefix(seed.path)
    out = []
    for u, text in links:
        s = urlsplit(u)
        if s.hostname != seed.hostname or not s.path.startswith(prefix) or u in exclude or s.query:
            continue
        words = text + " " + re.sub(r"[-_/.]+", " ", s.path)
        score = len(terms(words) & q)
        if score:
            out.append((score, u))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def chunk(text: str, size: int = PASSAGE_CHARS) -> list[dict]:
    """Headed passages of a page: {"h": nearest heading, "t": text of about `size` characters}."""
    out, head, buf = [], "", ""
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            continue
        if para.startswith("## "):
            if buf:
                out.append({"h": head, "t": buf})
                buf = ""
            head = para[3:].strip()[:120]
            continue
        if not buf and len(para) < 40:  # breadcrumbs, labels, stray buttons
            continue
        if buf and len(buf) + len(para) > size:
            out.append({"h": head, "t": buf})
            buf = ""
        buf = f"{buf} {para}".strip()
    if buf:
        out.append({"h": head, "t": buf})
    return [p for p in out if len(p["t"]) >= 60]


def _score(p: dict, q: set[str]) -> int:
    return len(terms(p["t"]) & q) + 2 * len(terms(p["h"]) & q)


def select_passages(text: str, q: set[str], budget: int = PAGE_CHARS) -> list[dict]:
    """The page's most relevant passages within the budget, in page order (the opening passage always competes)."""
    ps = chunk(text)
    ranked = sorted(range(len(ps)), key=lambda i: (-_score(ps[i], q), i))
    keep, used = [], 0
    for i in ranked:
        if _score(ps[i], q) == 0 and i != 0:
            continue
        n = len(ps[i]["t"]) + len(ps[i]["h"])
        if used + n > budget:
            continue
        keep.append(i)
        used += n
    return [{"h": _clean(ps[i]["h"]), "t": _clean(ps[i]["t"])} for i in sorted(keep)]


def render_passages(ps: list[dict]) -> str:
    out, last = [], None
    for p in ps:
        if p["h"] and p["h"] != last:
            out.append(f"[{p['h']}]")
            last = p["h"]
        out.append(p["t"])
    return "\n".join(out)


def allocate(src: dict, q: set[str], budget: int, avoid: set | None = None) -> dict:
    """A copy of a source holding only its passages most relevant to `q` (one section's points), within budget.
    Passages in `avoid` (already given to an earlier section) rank after unused ones of similar relevance."""
    ps = src.get("passages") or [{"h": "", "t": src["excerpt"]}]
    avoid = avoid or set()

    def rank(i):
        reused = (src.get("id"), ps[i]["t"][:80]) in avoid
        return (-(_score(ps[i], q) - (3 if reused else 0)), i)
    ranked = sorted(range(len(ps)), key=rank)
    keep, used = [], 0
    for i in ranked:
        n = len(ps[i]["t"])
        if keep and used + n > budget:
            continue
        keep.append(i)
        used += n
        if used >= budget:
            break
    chosen = [ps[i] for i in sorted(keep)]
    return {**src, "passages": chosen, "excerpt": render_passages(chosen)}


def build(db: Session, topic: Topic, related_pages: int = RELATED_PAGES) -> dict:
    """Returns {"sources": [...], "course": {...}}. Each source: id (S1…), kind, url, title, publisher, accessed,
    sha256, passages [{h, t}], excerpt (the passages as text: the basis for every check)."""
    run = CollectorRun(source="evidence", status="running")
    db.add(run)
    db.flush()
    cid = topic.course_ids[0]
    course = db.scalar(select(Course).where(Course.source_id == cid))
    if course is None or course.review_status != "REVIEW":
        raise ValueError("The topic's course is not cleared for marketing")
    q = terms(f"{topic.keyword} {topic.title} {topic.keyword}")
    out, n, seen = [], 0, set()

    def add(kind, url, title, publisher, text, sha):
        nonlocal n
        ps = select_passages(text, q)
        excerpt = render_passages(ps)
        if len(excerpt) < 120:
            return
        n += 1
        seen.add(url)
        out.append({"id": f"S{n}", "kind": kind, "url": url, "title": _clean(title)[:160] or publisher,
                    "publisher": publisher, "accessed": utcnow().date().isoformat(), "sha256": sha,
                    "passages": ps, "excerpt": excerpt})

    seeds = []
    news = (topic.evidence or {}).get("news_url")
    if news:
        seeds.append((news, None, urlsplit(news).hostname))
    docs = [d for d in sources("doc") if int(d["course_id"]) == cid]
    # A course's curated pages can cover other subjects (Hadoop: HDFS and YARN). Keep the seeds whose label shares a
    # distinctive term with the keyword; if none does, keep them all.
    distinct = terms(topic.keyword) - GENERIC
    on_topic = [d for d in docs if terms(d["term"]) & distinct]
    seeds += [(d["url"], d["term"], d["note"]) for d in (on_topic or docs)]
    for url, term, publisher in seeds:
        host = urlsplit(url).hostname
        if not robots_allows(url, allow={host}):
            continue
        page = _cached_page(db, url, run, need_links=True)
        if page:
            add(VENDOR, url, term or page[0], publisher, page[1], page[2])

    # Related pages of the same documentation, ranked across all seeds by overlap with the topic.
    candidates: dict[str, tuple[int, str]] = {}
    for url, _, publisher in seeds:
        for score, u in related_links(url, links_for(db, url), q, seen):
            if score > candidates.get(u, (0, ""))[0]:
                candidates[u] = (score, publisher)
    for u, (_, publisher) in sorted(candidates.items(), key=lambda x: (-x[1][0], x[0]))[:related_pages]:
        if not robots_allows(u, allow={urlsplit(u).hostname}):
            continue
        page = _cached_page(db, u, run, need_links=False)
        if page:
            add(VENDOR, u, page[0], publisher, page[1], page[2])

    for w in sources("wiki"):
        if int(w["course_id"]) == cid:
            api = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(w['term'], safe='')}"
            page = _cached_page(db, api, run)
            if page:
                add("background", f"https://en.wikipedia.org/wiki/{quote(w['term'])}", page[0], "Wikipedia",
                    page[1], page[2])
    intent = (topic.evidence or {}).get("intent")
    soc = next((r for r in sources("soc") if int(r["course_id"]) == cid), None) if intent in WAGE_INTENTS else None
    if soc:
        facts = {s.kind: s for s in db.scalars(
            select(ResearchSignal).where(ResearchSignal.source == "bls", ResearchSignal.term == soc["term"],
                                         ResearchSignal.simulated.is_(False)).order_by(ResearchSignal.id.desc()))}
        if "median_annual_wage" in facts:
            w, e = facts["median_annual_wage"], facts.get("employment")
            year = w.data.get("year")
            text = (f"U.S. Bureau of Labor Statistics, Occupational Employment and Wage Statistics (OEWS), May {year}, "
                    f"national estimates for {soc['note']} (SOC {soc['term']}): the median annual wage was "
                    f"${int(w.value):,}" + (f" and employment was {int(e.value):,}." if e else "."))
            n += 1
            out.append({"id": f"S{n}", "kind": "official_statistic", "url": "https://www.bls.gov/oes/",
                        "title": f"OEWS May {year}: {soc['note']}", "publisher": "U.S. Bureau of Labor Statistics",
                        "accessed": utcnow().date().isoformat(), "sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "passages": [{"h": "", "t": text}], "excerpt": text, "occupation": soc["note"]})
    run.status, run.finished_at = ("ok" if out else "failed"), utcnow()
    db.flush()
    facts = {"id": course.source_id, "name": course.name, "page_url": course.page_url,
             "outcomes": _clean((course.outcomes or "")[:600]) or None, "mode": course.mode,
             "duration": course.duration}
    return {"sources": out, "course": facts}

