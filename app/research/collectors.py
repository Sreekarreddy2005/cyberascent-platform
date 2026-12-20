"""Research collectors. Each run is recorded (collector_runs) and stores observations (research_signals).

Live, no key needed:  gsc (from the latest Search Console snapshot), stackexchange (anonymous quota), wikipedia
(pageviews), rss (vendor and advisory feeds), competitors (public XML sitemaps, robots.txt honoured), bls (API v1).
Need a free key, not configured yet: bing (keyword stats), usajobs, onet. Without the key the run is recorded as
`not_configured`; their parsers are tested against simulated responses shaped like the documented ones, and the
signals they would store carry `simulated = true` in those tests. Nothing simulated is ever used for real scoring.

All fetched content is untrusted data (app/net.py): allow-listed hosts, public addresses only, size and time caps.
"""
import csv
import json
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, urlsplit

import feedparser
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import CollectorRun, MetricRow, ResearchSignal, Snapshot
from app.net import FetchError, fetch, robots_allows
from app.redact import redact
from app.security import utcnow

SOURCES_FILE = Path("knowledge/sources.csv")
COLLECTORS: dict[str, Callable[[Session], CollectorRun]] = {}


def collector(name: str):
    def wrap(fn):
        COLLECTORS[name] = fn
        return fn
    return wrap


def load_sources(path: Path | None = None) -> list[dict]:
    p = path or SOURCES_FILE
    lines = [ln for ln in p.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(lines)]


def sources(kind: str) -> list[dict]:
    return [r for r in load_sources() if r["kind"] == kind]


class Run:
    """Context for one collector run: records the run, its signals and its outcome."""

    def __init__(self, db: Session, source: str, simulated: bool = False):
        self.db, self.simulated, self.problems = db, simulated, []
        self.run = CollectorRun(source=source, status="running", simulated=simulated)
        db.add(self.run)
        db.flush()

    def add(self, kind: str, term: str, *, title: str | None = None, url: str | None = None, value=None,
            observed_on: date | None = None, data: dict | None = None) -> None:
        self.db.add(ResearchSignal(run_id=self.run.id, source=self.run.source, kind=kind, term=term[:200],
                                   title=(title or "")[:500] or None, url=url, observed_on=observed_on,
                                   value=Decimal(str(value)) if value is not None else None, data=data or {},
                                   simulated=self.simulated))
        self.run.rows += 1

    def problem(self, msg: str) -> None:
        self.problems.append(redact(msg)[:300])

    def finish(self, status: str | None = None, note: str | None = None) -> CollectorRun:
        if status is None:
            status = "ok" if not self.problems else ("partial" if self.run.rows else "failed")
        self.run.status = status
        self.run.finished_at = utcnow()
        self.run.note = redact(note) if note else ("; ".join(self.problems[:5]) or None)
        self.db.flush()
        return self.run


def _json(url: str, host: str, **kw) -> dict:
    r = fetch(url, allow={host}, accept=("application/json",), **kw)
    if r.status != 200:
        raise FetchError(f"{host} answered HTTP {r.status}")
    return json.loads(r.body)


# --- Search Console (our own US demand) ------------------------------------------------------------------

@collector("gsc")
def collect_gsc(db: Session) -> CollectorRun:
    """US queries and pages from the latest Search Console capture (www.cyberascent.com only)."""
    run = Run(db, "gsc")
    snap = db.scalar(select(Snapshot).where(Snapshot.source == "gsc").order_by(Snapshot.id.desc()).limit(1))
    if snap is None:
        return run.finish("failed", "No Search Console capture yet; run `app.cli baseline gsc`")
    for grain, kind in (("query_us", "query"), ("page_us", "page")):
        for r in db.scalars(select(MetricRow).where(MetricRow.snapshot_id == snap.id, MetricRow.grain == grain)):
            v = r.values
            run.add(kind, r.key, value=v.get("impressions", 0), observed_on=snap.period_end,
                    data={"clicks": v.get("clicks"), "position": v.get("position"), "period": v.get("period"),
                          "snapshot": snap.id})
    return run.finish(note=f"snapshot {snap.id}, {snap.period_start}..{snap.period_end}")


# --- Stack Exchange (practitioner activity) --------------------------------------------------------------

def _se_count(tag: str, start: datetime, end: datetime) -> int:
    s = get_settings()
    url = (f"https://api.stackexchange.com/2.3/questions?site=stackoverflow&tagged={quote(tag)}&filter=total"
           f"&fromdate={int(start.timestamp())}&todate={int(end.timestamp())}"
           + (f"&key={quote(s.stackexchange_key)}" if s.stackexchange_key else ""))
    d = _json(url, "api.stackexchange.com")
    if d.get("backoff"):
        time.sleep(min(int(d["backoff"]), 30))
    return int(d.get("total", 0))


@collector("stackexchange")
def collect_stackexchange(db: Session) -> CollectorRun:
    """Questions per tag in the last 28 days vs the 28 before: practitioner momentum. CC BY-SA: titles are
    signals only; answers are never copied."""
    run = Run(db, "stackexchange")
    now = utcnow()
    for src in sources("se_tag"):
        tag = src["term"]
        try:
            recent = _se_count(tag, now - timedelta(days=28), now)
            prior = _se_count(tag, now - timedelta(days=56), now - timedelta(days=28))
        except (FetchError, ValueError) as e:
            run.problem(f"{tag}: {e}")
            continue
        run.add("tag_activity", tag, value=recent, observed_on=now.date(), url=f"https://stackoverflow.com/questions/tagged/{quote(tag)}",
                data={"prior": prior, "course_id": int(src["course_id"]), "growth": _growth(recent, prior)})
    return run.finish()


def _growth(recent: float, prior: float) -> float | None:
    return None if prior <= 0 else round((recent - prior) / prior, 3)


# --- Wikipedia pageviews (broad interest; global, labelled as such) ---------------------------------------

@collector("wikipedia")
def collect_wikipedia(db: Session) -> CollectorRun:
    run = Run(db, "wikipedia")
    today = utcnow().date()
    end = today.replace(day=1) - timedelta(days=1)  # last complete month
    start = (end.replace(day=1) - timedelta(days=62)).replace(day=1)
    for i, src in enumerate(sources("wiki")):
        if i:
            time.sleep(1.5)  # Wikimedia rate-limits clients that do not send a contact address
        art = src["term"]
        url = (f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
               f"{quote(art, safe='')}/monthly/{start:%Y%m%d}00/{end:%Y%m%d}00")
        try:
            items = _json(url, "wikimedia.org").get("items", [])
        except (FetchError, ValueError) as e:
            run.problem(f"{art}: {e}")
            continue
        views = [int(it["views"]) for it in items]
        if not views:
            continue
        run.add("pageviews", art.replace("_", " "), value=views[-1], observed_on=end,
                url=f"https://en.wikipedia.org/wiki/{quote(art)}",
                data={"monthly": views, "course_id": int(src["course_id"]),
                      "growth": _growth(views[-1], views[0]), "scope": "global"})
    return run.finish()


# --- Vendor and advisory feeds ----------------------------------------------------------------------------

@collector("rss")
def collect_rss(db: Session) -> CollectorRun:
    run = Run(db, "rss")
    cutoff = utcnow() - timedelta(days=30)
    for src in sources("rss"):
        host = urlsplit(src["url"]).hostname
        try:
            r = fetch(src["url"], allow={host})
            if r.status != 200:
                raise FetchError(f"HTTP {r.status}")
        except FetchError as e:
            run.problem(f"{src['term']}: {e}")
            continue
        feed = feedparser.parse(r.body)  # bytes in, never a URL: feedparser does no fetching of its own
        for e in feed.entries[:200]:
            when = e.get("published_parsed") or e.get("updated_parsed")
            if not when:
                continue
            d = datetime(*when[:6], tzinfo=cutoff.tzinfo)
            if d < cutoff:
                continue
            link = e.get("link", "")
            if not link.startswith("https://"):
                continue
            title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", e.get("title", ""))).strip()
            run.add("news", title[:200], title=title, url=link, observed_on=d.date(),
                    data={"feed": src["term"], "note": src["note"]})
    return run.finish()


# --- Competitor sitemaps ---------------------------------------------------------------------------------

def _parse_sitemap(body: bytes) -> tuple[list[str], list[tuple[str, str | None]]]:
    """(child sitemaps, [(url, lastmod)]). Documents with a DTD or entities are refused (no entity expansion)."""
    head = body[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in body.lower():
        raise ValueError("sitemap with a DTD or entities refused")
    root = ET.fromstring(body)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    children = [e.text.strip() for e in root.findall("s:sitemap/s:loc", ns) if e.text]
    urls = []
    for u in root.findall("s:url", ns):
        loc, mod = u.find("s:loc", ns), u.find("s:lastmod", ns)
        if loc is not None and loc.text:
            urls.append((loc.text.strip(), mod.text.strip()[:10] if mod is not None and mod.text else None))
    return children, urls


@collector("competitors")
def collect_competitors(db: Session, max_children: int = 6) -> CollectorRun:
    """Which of our seed topics competitors publish on, and how fresh their pages are. Low rate, robots.txt
    honoured, sitemap only (no page bodies)."""
    from app.research.text import terms
    run = Run(db, "competitors")
    seeds = [(int(s["course_id"]), terms(s["term"])) for s in sources("seed")]
    for comp in sources("competitor"):
        host = urlsplit(comp["url"]).hostname
        allow = {host}
        queue, seen, fetched = [comp["url"]], set(), 0
        while queue and fetched <= max_children:
            url = queue.pop(0)
            if url in seen or urlsplit(url).hostname != host:
                continue
            seen.add(url)
            try:
                if not robots_allows(url, allow=allow):
                    run.problem(f"{comp['term']}: robots.txt disallows {url}")
                    continue
                r = fetch(url, allow=allow, accept=("text/xml", "application/xml"))
                fetched += 1
                if r.status != 200:
                    raise FetchError(f"HTTP {r.status}")
                children, urls = _parse_sitemap(r.body)
            except (FetchError, ValueError, ET.ParseError) as e:
                run.problem(f"{comp['term']}: {e}")
                continue
            # Prefer post/blog/tutorial sitemaps; skip images and tags.
            queue += sorted((c for c in children if not re.search(r"image|tag|author|categor", c, re.IGNORECASE)),
                            key=lambda c: 0 if re.search(r"post|blog|tutorial|article", c, re.IGNORECASE) else 1)
            for page, mod in urls:
                slug_terms = terms(re.sub(r"[-_/]", " ", urlsplit(page).path))
                for cid, st in seeds:
                    if st and st <= slug_terms:
                        run.add("competitor_page", " ".join(sorted(st)), url=page,
                                observed_on=date.fromisoformat(mod) if mod and re.match(r"\d{4}-\d\d-\d\d", mod) else None,
                                data={"competitor": comp["term"], "course_id": cid})
            time.sleep(1.0)
    return run.finish()


# --- BLS (official US wage and employment figures) -------------------------------------------------------

BLS_URL = "https://api.bls.gov/publicAPI/{v}/timeseries/data/"
OEWS_SOURCE = "https://www.bls.gov/oes/"


def bls_series(soc: str, datatype: str) -> str:
    """National OEWS series: OEU N 0000000 000000 <6-digit SOC> <datatype> (01 employment, 13 annual median)."""
    return f"OEUN0000000000000{soc.replace('-', '')}{datatype}"


def parse_bls(payload: dict) -> dict[str, tuple[str, Decimal]]:
    """{series id: (year, value)} for the latest annual value of each series."""
    out = {}
    if payload.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError(f"BLS: {payload.get('status')}: {payload.get('message')}")
    for s in payload.get("Results", {}).get("series", []):
        for d in s.get("data", []):
            if d.get("period") == "A01" and re.fullmatch(r"\d+(\.\d+)?", d.get("value", "")):
                out[s["seriesID"]] = (d["year"], Decimal(d["value"]))
                break
    return out


@collector("bls")
def collect_bls(db: Session) -> CollectorRun:
    run = Run(db, "bls")
    s = get_settings()
    socs = {r["term"]: r["note"] for r in sources("soc")}
    ids = [bls_series(soc, dt) for soc in socs for dt in ("13", "01")]
    body = {"seriesid": ids, **({"registrationkey": s.bls_api_key} if s.bls_api_key else {})}
    try:
        r = fetch(BLS_URL.format(v="v2" if s.bls_api_key else "v1"), allow={"api.bls.gov"}, method="POST",
                  json_body=body, accept=("application/json",))
        values = parse_bls(json.loads(r.body))
    except (FetchError, ValueError) as e:
        return run.finish("failed", str(e))
    for soc, title in socs.items():
        for dt, kind in (("13", "median_annual_wage"), ("01", "employment")):
            sid = bls_series(soc, dt)
            if sid in values:
                year, v = values[sid]
                run.add(kind, soc, title=title, value=v, url=OEWS_SOURCE,
                        data={"series": sid, "year": year, "area": "United States", "survey": "OEWS May " + year})
    return run.finish()


# --- Keyed sources (free registration; not configured yet) ------------------------------------------------

def parse_bing_keyword_stats(payload: dict) -> list[tuple[date, int, int]]:
    """Bing Webmaster GetKeywordStats → [(week, impressions, broad impressions)]. Dates come as /Date(ms)/."""
    out = []
    for row in payload.get("d", []):
        m = re.search(r"\d+", row.get("Date", ""))
        if m:
            out.append((datetime.fromtimestamp(int(m.group(0)) / 1000, tz=UTC).date(), int(row.get("Impressions", 0)),
                        int(row.get("BroadImpressions", 0))))
    return sorted(out)


@collector("bing")
def collect_bing(db: Session, payloads: dict | None = None) -> CollectorRun:
    """US weekly keyword impressions on Bing (not Google volume, and labelled so). `payloads` is for tests."""
    key = get_settings().bing_webmaster_api_key
    run = Run(db, "bing", simulated=payloads is not None)
    if not key and payloads is None:
        return run.finish("not_configured", "Set CA_BING_WEBMASTER_API_KEY (see docs/integrations.md)")
    for src in sources("seed"):
        q = src["term"]
        try:
            payload = payloads[q] if payloads is not None else _json(
                f"https://ssl.bing.com/webmaster/api.svc/json/GetKeywordStats?apikey={quote(key)}&q={quote(q)}"
                f"&country=us&language=en-US", "ssl.bing.com")
            weeks = parse_bing_keyword_stats(payload)
        except (FetchError, ValueError, KeyError) as e:
            run.problem(f"{q}: {e}")
            continue
        if weeks:
            recent = sum(w[1] for w in weeks[-4:])
            prior = sum(w[1] for w in weeks[-8:-4])
            run.add("keyword_us", q, value=recent, observed_on=weeks[-1][0],
                    data={"weekly": [w[1] for w in weeks[-12:]], "growth": _growth(recent, prior),
                          "course_id": int(src["course_id"]), "engine": "Bing", "country": "us"})
    return run.finish()


def parse_usajobs(payload: dict) -> int:
    return int(payload["SearchResult"]["SearchResultCountAll"])


@collector("usajobs")
def collect_usajobs(db: Session, payloads: dict | None = None) -> CollectorRun:
    s = get_settings()
    run = Run(db, "usajobs", simulated=payloads is not None)
    if (not s.usajobs_api_key or not s.research_contact_email) and payloads is None:
        return run.finish("not_configured", "Set CA_USAJOBS_API_KEY and CA_RESEARCH_CONTACT_EMAIL "
                                            "(USAJOBS requires the registered email as User-Agent)")
    for src in sources("seed"):
        q = src["term"]
        try:
            payload = payloads[q] if payloads is not None else _json(
                f"https://data.usajobs.gov/api/search?Keyword={quote(q)}&ResultsPerPage=1", "data.usajobs.gov",
                headers={"User-Agent": s.research_contact_email, "Authorization-Key": s.usajobs_api_key})
            n = parse_usajobs(payload)
        except (FetchError, ValueError, KeyError) as e:
            run.problem(f"{q}: {e}")
            continue
        run.add("federal_postings", q, value=n, observed_on=utcnow().date(),
                data={"course_id": int(src["course_id"]), "scope": "US federal jobs"})
    return run.finish()


def parse_onet_skills(payload: dict) -> list[str]:
    """O*NET technology skills → example product names (hot technologies first)."""
    names = []
    for cat in payload.get("category", []):
        for ex in cat.get("example", []):
            names.append(ex.get("title") or ex.get("name", ""))
    return [n for n in names if n]


@collector("onet")
def collect_onet(db: Session, payloads: dict | None = None) -> CollectorRun:
    s = get_settings()
    run = Run(db, "onet", simulated=payloads is not None)
    if not s.onet_api_key and payloads is None:
        return run.finish("not_configured", "Set CA_ONET_API_KEY (O*NET Web Services registration)")
    for src in sources("soc"):
        soc = src["term"] + ".00"
        try:
            payload = payloads[soc] if payloads is not None else _json(
                f"https://api-v2.onetcenter.org/online/occupations/{soc}/summary/technology_skills",
                "api-v2.onetcenter.org", headers={"X-API-Key": s.onet_api_key})
            skills = parse_onet_skills(payload)
        except (FetchError, ValueError, KeyError) as e:
            run.problem(f"{soc}: {e}")
            continue
        run.add("technology_skills", src["term"], title=src["note"], value=len(skills),
                url=f"https://www.onetonline.org/link/summary/{soc}",
                data={"skills": skills[:40], "attribution": "O*NET 30 Database, U.S. Department of Labor, "
                                                            "Employment and Training Administration (CC BY 4.0)"})
    return run.finish()


def run_collectors(db: Session, names: list[str] | None = None) -> list[CollectorRun]:
    out = []
    for name in names or list(COLLECTORS):
        try:
            with db.begin_nested():
                out.append(COLLECTORS[name](db))
        except Exception as e:  # noqa: BLE001 — one broken source must not stop the others; it is recorded
            r = CollectorRun(source=name, status="failed", note=redact(f"{type(e).__name__}: {e}")[:500],
                             finished_at=utcnow())
            db.add(r)
            db.flush()
            out.append(r)
    return out
