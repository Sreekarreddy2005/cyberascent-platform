"""Read-only website crawl for the technical audit (HLD SEO-02).

* Same host only, robots.txt honoured for our user agent, one request every `delay` seconds, capped page count.
* Built on app.net.fetch (HTTPS, allow-list, public addresses only, size and time caps). Redirects are recorded hop
  by hop. Query-string URLs are not followed (they multiply without adding pages).
* A firewall challenge (403/429 or a challenge page) stops the crawl and is reported, never worked around.
* Page text is outside data: it is parsed, measured and hashed, never passed to a model as instructions.
"""
import hashlib
import json
import re
import time
from collections import Counter, deque
from collections.abc import Callable
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from sqlalchemy.orm import Session

from app import net
from app.config import get_settings
from app.models import SeoCrawl, SeoPage
from app.security import utcnow

SKIP_EXT = re.compile(r"\.(pdf|jpe?g|png|gif|webp|svg|ico|zip|rar|docx?|xlsx?|pptx?|mp4|mp3|css|js|xml|txt)$", re.IGNORECASE)
CHALLENGE = re.compile(r"imunify|captcha|challenge-platform|are you a robot|access denied", re.IGNORECASE)
AI_AGENTS = ("Googlebot", "Bingbot", "OAI-SearchBot", "GPTBot", "ChatGPT-User", "PerplexityBot", "Perplexity-User",
             "Claude-SearchBot", "ClaudeBot", "Claude-User", "Google-Extended", "CCBot", "Applebot-Extended")
MAX_LINKS = 400  # internal links stored per page


class Blocked(Exception):
    """The host refused or challenged the crawler."""


def site_root() -> str:
    return get_settings().seo_site_url.rstrip("/")


def page_type(url: str) -> str:
    path = urlsplit(url).path or "/"
    if path in ("/", ""):
        return "home"
    if path.startswith("/course/"):
        return "course"
    if path.startswith("/blog-details/"):
        return "blog_post"
    if path.startswith(("/blog.html", "/main/blog")):
        return "blog_list"
    if path.startswith("/pricing/"):
        return "pricing"
    if path.startswith("/services/"):
        return "service"
    return "other"


def normalise(url: str, base: str) -> str | None:
    """Absolute, fragment-free URL on the site's own host, or None if it is not a crawlable page."""
    if not url or url.startswith(("mailto:", "tel:", "javascript:", "whatsapp:", "data:", "#")):
        return None
    absu, _ = urldefrag(urljoin(base, url.strip()))
    parts = urlsplit(absu)
    root = urlsplit(site_root())
    if parts.scheme not in ("http", "https") or (parts.hostname or "").lower() != (root.hostname or "").lower():
        return None
    if parts.query or SKIP_EXT.search(parts.path or ""):
        return None
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    return f"{root.scheme}://{root.netloc}{path}"


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.desc, self.canonical, self.robots = None, None, None, None
        self.h1, self.h2 = [], 0
        self.headings: list[str] = []  # h2/h3 text, for answer-first (AEO) checks
        self.jsonld_raw: list[str] = []
        self.links: list[str] = []
        self.images = self.images_no_alt = 0
        self.meta_names: set[str] = set()
        self.link_rels: set[str] = set()
        self.scripts: set[str] = set()
        self._stack: list[str] = []
        self._buf: list[str] = []
        self._text: list[str] = []
        self._capture: str | None = None

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title" and self.title is None:
            self._capture, self._buf = "title", []
        elif tag == "h1":
            self._capture, self._buf = "h1", []
        elif tag in ("h2", "h3"):
            self.h2 += tag == "h2"
            self._capture, self._buf = "hx", []
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name:
                self.meta_names.add(name)
            if name == "description" and self.desc is None:
                self.desc = a.get("content", "").strip()
            if name == "robots":
                self.robots = a.get("content", "").strip().lower()
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if rel:
                self.link_rels.add(rel)
            if rel == "canonical" and self.canonical is None:
                self.canonical = a.get("href", "").strip()
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "img":
            self.images += 1
            if not a.get("alt", "").strip():
                self.images_no_alt += 1
        elif tag == "script":
            if a.get("type", "").lower() == "application/ld+json":
                self._capture, self._buf = "jsonld", []
            elif a.get("src"):
                s = urlsplit(a["src"])
                self.scripts.add((s.netloc or "self") + re.sub(r"\d+(\.\d+)+", "*", s.path or ""))
        if tag in ("script", "style", "noscript"):
            self._stack.append(tag)

    def handle_endtag(self, tag):
        if self._capture == "title" and tag == "title":
            self.title = " ".join("".join(self._buf).split())
            self._capture = None
        elif self._capture == "h1" and tag == "h1":
            self.h1.append(" ".join("".join(self._buf).split()))
            self._capture = None
        elif self._capture == "hx" and tag in ("h2", "h3"):
            if len(self.headings) < 40:
                self.headings.append(" ".join("".join(self._buf).split())[:160])
            self._capture = None
        elif self._capture == "jsonld" and tag == "script":
            self.jsonld_raw.append("".join(self._buf))
            self._capture = None
        if tag in ("script", "style", "noscript") and self._stack:
            self._stack.pop()

    def handle_data(self, data):
        if self._capture:
            self._buf.append(data)
        if not self._stack:
            self._text.append(data)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self._text).split())


def _jsonld(raw: list[str]) -> list[dict]:
    out = []
    for block in raw:
        try:
            data = json.loads(block)
        except ValueError as e:
            out.append({"types": [], "error": f"Invalid JSON: {str(e)[:120]}"})
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else data if isinstance(data, list) else []
        for n in nodes:
            if not isinstance(n, dict):
                continue
            t = n.get("@type")
            types = t if isinstance(t, list) else [t] if t else []
            entry = {"types": types, "error": None}
            if "Course" in types:
                entry["name"] = str(n.get("name") or "")[:200]
                entry["description"] = str(n.get("description") or "")[:400]
                entry["has_provider"] = bool(n.get("provider"))
            out.append(entry)
    return out


def parse(html: str, url: str) -> dict:
    p = _Parser()
    try:
        p.feed(html)
    except Exception as e:  # noqa: BLE001 — malformed markup: keep what was parsed
        p.title = p.title or None
        err = str(e)[:200]
    else:
        err = None
    links = []
    for h in p.links:
        n = normalise(h, url)
        if n and n not in links:
            links.append(n)
    ext = sum(1 for h in p.links if h.startswith(("http://", "https://")) and normalise(h, url) is None
              and urlsplit(h).hostname and "cyberascent.com" not in (urlsplit(h).hostname or ""))
    text = p.text
    jl = _jsonld(p.jsonld_raw)
    return {
        "title": p.title, "meta_description": p.desc, "canonical": urljoin(url, p.canonical) if p.canonical else None,
        "robots_meta": p.robots, "h1": [h for h in p.h1 if h][:6], "h2_count": p.h2, "jsonld": jl,
        "links": links[:MAX_LINKS], "external_links": ext, "images": p.images, "images_no_alt": p.images_no_alt,
        "words": len(text.split()), "text_hash": hashlib.sha256(text.lower().encode()).hexdigest() if text else None,
        "fingerprint": {
            "jsonld_types": sorted({t for e in jl for t in e["types"] if t}),
            "meta": sorted(m for m in p.meta_names if not m.startswith("twitter:image")),
            "link_rels": sorted(p.link_rels),
            "scripts": sorted(p.scripts)[:40],
            "ga": sorted(set(re.findall(r"\b(G-[A-Z0-9]{6,}|UA-\d{4,}-\d+|GTM-[A-Z0-9]{4,})\b", html))),
            "has_canonical": bool(p.canonical), "has_description": bool(p.desc),
            "question_headings": sum(1 for h in p.headings if h.endswith("?")),
            "headings": p.headings[:20],
        },
        "parse_error": err,
    }


def default_fetcher(url: str) -> net.Fetched:
    root = urlsplit(site_root())
    host = (root.hostname or "").lower()
    http_hosts = {host} if root.scheme == "http" else set()
    return net.fetch(url, allow={host}, accept=("text/html", "application/xhtml", "text/plain", "application/xml",
                                                "text/xml"), follow_redirects=False, http_hosts=http_hosts,
                     user_agent=get_settings().seo_user_agent, max_bytes=3 * 1024 * 1024)


def sitemap_urls(fetcher: Callable[[str], net.Fetched], root: str) -> tuple[list[str], dict]:
    """URLs listed in /sitemap.xml (one level of sitemap index), with lastmod coverage."""
    info = {"found": False, "urls": 0, "lastmod": 0, "error": None, "children": 0}
    out: list[str] = []
    todo, seen = deque([root + "/sitemap.xml"]), set()
    while todo and len(seen) < 6:
        sm = todo.popleft()
        if sm in seen:
            continue
        seen.add(sm)
        try:
            got = fetcher(sm)
        except net.FetchError as e:
            info["error"] = str(e)[:200]
            continue
        if got.status != 200:
            info["error"] = f"{sm} returned {got.status}"
            continue
        info["found"] = True
        body = got.text()
        info["lastmod"] += len(re.findall(r"<lastmod>", body))
        locs = [x.strip() for x in re.findall(r"<loc>\s*(.*?)\s*</loc>", body, re.DOTALL)]
        if "<sitemapindex" in body:
            info["children"] += len(locs)
            todo.extend(locs[:5])
        else:
            out.extend(locs)
    info["urls"] = len(out)
    return out, info


def robots_policy(fetcher: Callable[[str], net.Fetched], root: str) -> tuple[RobotFileParser, dict]:
    rp = RobotFileParser()
    info = {"status": None, "lines": [], "agents": {}}
    try:
        got = fetcher(root + "/robots.txt")
        info["status"] = got.status
        lines = got.text().splitlines() if got.status == 200 else []
    except net.FetchError as e:
        info["status"] = 0
        info["error"] = str(e)[:200]
        lines = []
    info["lines"] = [ln[:200] for ln in lines[:60]]
    rp.parse(lines)
    for agent in AI_AGENTS:
        info["agents"][agent] = rp.can_fetch(agent, root + "/")
    return rp, info


def crawl(db: Session, *, max_pages: int = 400, delay: float = 2.0,
          fetcher: Callable[[str], net.Fetched] | None = None, sleep: Callable[[float], None] = time.sleep,
          commit_every: int = 20, commit: Callable[[], None] | None = None,
          extra_urls: list[str] | None = None) -> SeoCrawl:
    """Crawl the site once. `extra_urls` seeds pages known from Search Console or GA4 (old course URLs that are
    still found by people). `fetcher`, `sleep` and `commit` are replaceable for tests."""
    fetch = fetcher or default_fetcher
    root = site_root()
    ua = get_settings().seo_user_agent
    run = SeoCrawl(site=root, status="running", summary={})
    db.add(run)
    db.flush()
    requests = 0

    def get(url: str) -> net.Fetched:
        nonlocal requests
        if requests:
            sleep(delay)
        requests += 1
        return fetch(url)

    rp, robots = robots_policy(get, root)
    in_map, sitemap = sitemap_urls(get, root)
    sitemap_set = {u.rstrip("/") or u for u in in_map}
    queue: deque[tuple[str, int]] = deque([(root + "/", 0)])
    for u in list(in_map) + list(extra_urls or []):
        n = normalise(u, root + "/")
        if n:
            queue.append((n, 1))
    seen: set[str] = set()
    blocked_reason = None
    stored = 0
    skipped_robots = 0
    while queue and stored < max_pages:
        url, depth = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        if not rp.can_fetch(ua, url):
            skipped_robots += 1
            continue
        row = SeoPage(crawl_id=run.id, url=url, status=0, depth=depth,
                      in_sitemap=(url.rstrip("/") or url) in sitemap_set or url in sitemap_set)
        try:
            got = get(url)
            hops = []
            while got.status in (301, 302, 303, 307, 308) and got.location and len(hops) < 5:
                hops.append([got.status, got.location])
                nxt = normalise(got.location, url) or got.location
                if urlsplit(nxt).hostname != urlsplit(root).hostname:
                    break
                got = get(nxt)
            row.redirects = hops
            row.status = got.status
            row.final_url = got.url if hops else None
            row.ttfb_ms = got.elapsed_ms
            row.bytes = len(got.body)
            row.content_type = got.content_type or None
            row.x_robots = ((got.headers or {}).get("x-robots-tag") or None)
            body = got.text() if got.body else ""
            if got.status in (403, 429) or (got.status >= 400 and CHALLENGE.search(body[:4000])):
                blocked_reason = f"{url} answered {got.status}"
                row.error = "Blocked or challenged by the host firewall"
                db.add(row)
                stored += 1
                break
            if got.status == 200 and "html" in (got.content_type or ""):
                parsed = parse(body, got.url)
                for k in ("title", "meta_description", "canonical", "robots_meta", "h1", "h2_count", "jsonld",
                          "links", "external_links", "images", "images_no_alt", "words", "text_hash"):
                    setattr(row, k, parsed[k])
                row.fingerprint = {**parsed["fingerprint"], "page_type": page_type(url),
                                   "powered_by": (got.headers or {}).get("x-powered-by")}
                row.error = parsed["parse_error"]
                for link in parsed["links"]:
                    if link not in seen:
                        queue.append((link, depth + 1))
        except net.FetchError as e:
            row.error = str(e)[:300]
        db.add(row)
        stored += 1
        if commit and stored % commit_every == 0:
            run.pages, run.requests = stored, requests
            db.flush()
            commit()
    run.pages, run.requests = stored, requests
    run.finished_at = utcnow()
    run.status = "failed" if blocked_reason and stored <= 1 else "done"
    run.note = (f"Stopped: {blocked_reason}. The host firewall refused the audit crawler; whitelist it or run the "
                f"audit from an allowed address.") if blocked_reason else None
    pending = sum(1 for u, _ in queue if u not in seen)
    run.summary = {"robots": robots, "sitemap": sitemap, "max_pages": max_pages, "not_crawled": pending,
                   "delay": delay,
                   "skipped_by_robots": skipped_robots, "user_agent": ua, "blocked": blocked_reason,
                   "page_types": dict(Counter(page_type(u) for u in seen))}
    db.flush()
    return run
