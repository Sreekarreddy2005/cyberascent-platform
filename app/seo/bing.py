"""Bing Webmaster Tools site intelligence for www.cyberascent.com (read-only).

The API key acts for every site in the Bing account, and that account also holds a site that is not CyberAscent's.
So every call here is locked in code: only the read methods below, `siteUrl` is always `bing_site_url` (which must
be on cyberascent.com), any URL parameter must be on www.cyberascent.com, and `GetUserSites` (which lists every
site in the account) is never called. No write method (SubmitUrl, SubmitFeed, block/remove URLs, ...) is callable.

What the API offers and what is used (checked against the live API on 21 Dec 2026):
  GetQueryStats, GetPageStats         search queries / pages: impressions, clicks, average positions (all countries)
  GetRankAndTrafficStats              daily clicks and impressions for the site
  GetCrawlStats, GetCrawlIssues       crawl volume, status codes, blocked URLs, crawl problems
  GetFeeds                            submitted sitemaps and their status
  GetUrlInfo                          per-URL index information: discovered, last crawled, HTTP status, anchors
  GetLinkCounts                       inbound links per page (backlinks)
  GetUrlSubmissionQuota               read only (we never submit through Bing's own API; IndexNow covers that)
  GetKeywordStats                     keyword research (in app/research/collectors.py)
Not offered by the API: Copilot / AI-answer citation data and the dashboard's "AI performance" report, the
Site Scan audit, and SEO reports. Bing query data is not split by country (the dashboard can filter; the API
cannot), so it is labelled "all countries".
"""
import json
import re
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

from sqlalchemy.orm import Session

from app import net
from app.config import get_settings
from app.models import SeoReport
from app.redact import redact
from app.research.collectors import Run
from app.seo import audit

API = "https://ssl.bing.com/webmaster/api.svc/json/"
READ_METHODS = frozenset({"GetQueryStats", "GetPageStats", "GetRankAndTrafficStats", "GetCrawlStats",
                          "GetCrawlIssues", "GetFeeds", "GetUrlInfo", "GetLinkCounts", "GetUrlSubmissionQuota",
                          "GetPageQueryStats", "GetKeywordStats"})
SITE_HOSTS = {"www.cyberascent.com", "cyberascent.com"}


class BingRefused(Exception):
    pass


def site_url() -> str:
    url = get_settings().bing_site_url
    if (urlsplit(url).hostname or "").lower() not in SITE_HOSTS:
        raise BingRefused("bing_site_url must be a cyberascent.com address")
    return url


class BingHTTPError(net.FetchError):
    def __init__(self, msg: str, status: int):
        super().__init__(msg)
        self.status = status


def _sleep(seconds: float) -> None:  # replaceable in tests
    import time
    time.sleep(seconds)


def call(method: str, *, fetch=None, **params):
    """One read call for CyberAscent's site. Returns the `d` payload."""
    if method not in READ_METHODS:
        raise BingRefused(f"{method} is not an allowed read method")
    key = get_settings().bing_webmaster_api_key
    if not key:
        raise BingRefused("CA_BING_WEBMASTER_API_KEY is not set")
    if method != "GetKeywordStats":
        params["siteUrl"] = site_url()
    for k in ("url", "page"):
        v = params.get(k)
        if isinstance(v, str) and (urlsplit(v).hostname or "").lower() != "www.cyberascent.com":
            raise BingRefused(f"{k} must be on www.cyberascent.com")
    qs = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items())
    url = f"{API}{method}?{qs}&apikey={quote(key)}"
    if fetch is not None:
        data = fetch(method, params)  # tests: canned payload per method
    else:
        _sleep(get_settings().bing_delay)  # pacing: at most one call per bing_delay seconds (about 40 a week)
        got = net.fetch_retrying(url, allow={"ssl.bing.com"}, accept=("application/json",), sleep=_sleep)
        if got.status != 200:
            raise BingHTTPError(f"Bing {method}: HTTP {got.status}", got.status)
        data = json.loads(got.body)
    if isinstance(data, dict) and "ErrorCode" in data:
        raise net.FetchError(f"Bing {method}: ErrorCode {data['ErrorCode']} {redact(str(data.get('Message')))[:80]}")
    return data.get("d") if isinstance(data, dict) else data


def bing_date(v) -> str | None:
    m = re.search(r"-?\d+", str(v or ""))
    if not m or int(m.group(0)) <= 0:
        return None
    return datetime.fromtimestamp(int(m.group(0)) / 1000, tz=UTC).date().isoformat()


def _query_rows(rows) -> list[dict]:
    agg: dict[str, dict] = {}
    for r in rows or []:
        q = r.get("Query") or r.get("Page") or ""
        a = agg.setdefault(q, {"key": q, "impressions": 0, "clicks": 0, "pos_sum": 0.0, "weeks": 0})
        a["impressions"] += int(r.get("Impressions") or 0)
        a["clicks"] += int(r.get("Clicks") or 0)
        try:  # a missing position is unknown, never 0 (which would read as "first place")
            pos = float(r.get("AvgImpressionPosition"))
        except (TypeError, ValueError):
            pos = 0.0
        if pos > 0:
            a["pos_sum"] += pos
            a["weeks"] += 1
    out = [{"key": a["key"], "impressions": a["impressions"], "clicks": a["clicks"],
            "position": round(a["pos_sum"] / a["weeks"], 1) if a["weeks"] else None} for a in agg.values()]
    return sorted(out, key=lambda x: -x["impressions"])


def collect(db: Session, *, urls: list[str] | None = None, fetch=None) -> dict:
    """Weekly: site queries, pages, traffic, crawl, sitemaps and index information for priority URLs."""
    run = Run(db, "bing_site", simulated=fetch is not None)
    if not get_settings().bing_webmaster_api_key and fetch is None:
        run.finish("not_configured", "Set CA_BING_WEBMASTER_API_KEY (docs/integrations.md)")
        return {"status": "not_configured"}
    report: dict = {"site": site_url(), "country": "all countries (the API cannot filter by country)"}

    def safe(name, fn):
        try:
            report[name] = fn()
        except (net.FetchError, BingRefused, ValueError, KeyError, TypeError) as e:
            report[name] = None
            run.problem(f"{name}: {e}")

    safe("queries", lambda: _query_rows(call("GetQueryStats", fetch=fetch))[:100])
    safe("pages", lambda: _query_rows(call("GetPageStats", fetch=fetch))[:100])
    safe("traffic", lambda: [{"date": bing_date(r.get("Date")), "clicks": r.get("Clicks"),
                              "impressions": r.get("Impressions")}
                             for r in (call("GetRankAndTrafficStats", fetch=fetch) or [])][-120:])
    safe("crawl", lambda: [{"date": bing_date(r.get("Date")), **{k: r.get(k) for k in (
        "CrawledPages", "InIndex", "InLinks", "CrawlErrors", "Code2xx", "Code301", "Code302", "Code4xx", "Code5xx",
        "BlockedByRobotsTxt", "ContainsMalware", "AllOtherCodes")}}
        for r in (call("GetCrawlStats", fetch=fetch) or [])][-60:])
    safe("crawl_issues", lambda: [{"url": r.get("Url"), "issues": r.get("Issues"), "http": r.get("HttpCode")}
                                  for r in (call("GetCrawlIssues", fetch=fetch) or [])][:200])
    safe("sitemaps", lambda: [{"url": f.get("Url"), "status": f.get("Status"), "urls": f.get("UrlCount"),
                               "submitted": bing_date(f.get("Submitted")), "crawled": bing_date(f.get("LastCrawled"))}
                              for f in (call("GetFeeds", fetch=fetch) or [])])
    safe("links", lambda: {"total_pages": (call("GetLinkCounts", fetch=fetch, page=0) or {}).get("TotalPages")})
    url_info = {}
    for u in (urls or [])[:30]:
        try:
            x = call("GetUrlInfo", fetch=fetch, url=u) or {}
        except BingHTTPError as e:
            if e.status == 400:  # Bing answers 400 for a URL it has never seen: that is the answer, not a failure
                url_info[u] = {"known": False, "discovered": None, "crawled": None}
            else:
                run.problem(f"url_info: {e}")
            continue
        except (net.FetchError, BingRefused) as e:
            run.problem(f"url_info: {e}")
            continue
        url_info[u] = {"discovered": bing_date(x.get("DiscoveryDate")), "crawled": bing_date(x.get("LastCrawledDate")),
                       "http": x.get("HttpStatus"), "anchors": x.get("AnchorCount")}
    report["url_info"] = url_info
    report["unsupported"] = ["AI / Copilot citation data", "Site Scan", "SEO reports", "country filter"]
    for k in ("queries", "pages", "sitemaps", "crawl"):
        run.run.rows += len(report.get(k) or [])
    run.run.rows += len(url_info)  # an empty query list is real (no Bing traffic yet), not a failed run
    db.add(SeoReport(kind="bing_site", data=report))
    unknown = [u for u, i in url_info.items() if not i.get("crawled")]
    audit.record_external(db, "bing_not_crawled", [
        {"url": u, "detail": ("Bing does not know this URL yet." if url_info[u].get("known") is False else
                              "Bing has no crawl date for this URL."), "evidence": {"bing": url_info[u]}}
        for u in unknown], "bing")
    done = run.finish()
    return {"status": done.status, "queries": len(report.get("queries") or []),
            "pages": len(report.get("pages") or []), "urls_checked": len(url_info), "not_crawled": len(unknown),
            "sitemaps": report.get("sitemaps")}
