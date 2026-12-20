"""Outbound HTTP for research collectors. Everything fetched is untrusted data.

Guarantees (each tested in tests/test_net.py):
* HTTPS only (plain HTTP only for hosts the caller explicitly allows, e.g. the local test bench)
* the host must be on the caller's allow-list
* every address the host resolves to must be public; the connection then goes to that checked address (DNS
  rebinding cannot swap in a private one between the check and the connect), with TLS still verified against
  the real host name
* redirects are followed by hand, at most 3, and each hop is checked again
* response size and time are capped; only the expected content types are accepted
"""
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.config import get_settings
from app.redact import redact

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = httpx.Timeout(20.0, connect=8.0)
MAX_REDIRECTS = 3


class FetchError(Exception):
    pass


class NetworkError(FetchError):
    """Connection, TLS or timeout failure: worth one more try. Policy refusals stay plain FetchError."""


@dataclass
class Fetched:
    url: str
    status: int
    content_type: str
    body: bytes
    headers: dict | None = None  # lower-case names; filled for every response
    elapsed_ms: int = 0  # time to the response headers
    location: str | None = None  # the redirect target when follow_redirects=False

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def _public_addresses(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError(f"{host} does not resolve") from e
    addrs = sorted({i[4][0] for i in infos})
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise FetchError(f"{host} resolves to a non-public address ({a}); refused")
    if not addrs:
        raise FetchError(f"{host} has no address")
    return addrs


def host_allowed(host: str, allow: set[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in allow)


def fetch(url: str, *, allow: set[str], accept: tuple[str, ...] = ("text/", "application/json", "application/xml",
          "application/rss+xml", "application/atom+xml"), headers: dict | None = None, method: str = "GET",
          json_body: dict | None = None, max_bytes: int = MAX_BYTES, http_hosts: set[str] = frozenset(),
          resolver=_public_addresses, follow_redirects: bool = True, user_agent: str | None = None,
          timeout: httpx.Timeout = TIMEOUT) -> Fetched:
    """Fetch one URL under the guarantees above. `resolver` is replaceable for tests only.
    With follow_redirects=False a redirect is returned as is (status, `location`), for audits that record each hop."""
    import time
    ua = {"User-Agent": user_agent or get_settings().research_user_agent, "Accept-Encoding": "gzip"}
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme not in ("https", "http") or (parts.scheme == "http" and host not in http_hosts):
            raise FetchError(f"Only HTTPS is allowed: {redact(url)[:120]}")
        if not host or not host_allowed(host, allow):
            raise FetchError(f"{host or redact(url)[:60]} is not on this source's allow-list")
        if parts.username or parts.password:
            raise FetchError("Credentials in URLs are not allowed")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if host in http_hosts:
            target, ext = url, {}
        else:
            addr = resolver(host, port)[0]
            netloc = (f"[{addr}]" if ":" in addr else addr) + (f":{parts.port}" if parts.port else "")
            target = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
            ext = {"sni_hostname": host}
        h = {**ua, **(headers or {}), "Host": parts.netloc.split("@")[-1]}
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as c:
                req = c.build_request(method, target, headers=h, json=json_body, extensions=ext)
                t0 = time.monotonic()
                r = c.send(req, stream=True)
                elapsed = int((time.monotonic() - t0) * 1000)
                hdrs = {k.lower(): v for k, v in r.headers.items()}
                try:
                    if r.status_code in (301, 302, 303, 307, 308) and "location" in r.headers:
                        if not follow_redirects:
                            return Fetched(redact(url), r.status_code, "", b"", hdrs, elapsed,
                                           redact(urljoin(url, r.headers["location"])))
                        url = urljoin(url, r.headers["location"])
                        continue
                    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    if r.status_code == 200 and not ctype.startswith(accept):
                        raise FetchError(f"Unexpected content type {ctype or 'none'} from {host}")
                    declared = int(r.headers.get("content-length") or 0)
                    if declared > max_bytes:
                        raise FetchError(f"Response from {host} is too large ({declared} bytes)")
                    buf = bytearray()
                    for chunk in r.iter_bytes():
                        buf += chunk
                        if len(buf) > max_bytes:
                            raise FetchError(f"Response from {host} exceeded {max_bytes} bytes")
                    return Fetched(redact(url), r.status_code, ctype, bytes(buf), hdrs, elapsed)
                finally:
                    r.close()
        except httpx.HTTPError as e:
            # The client's message can carry the request URL, and some APIs take the key in the query string:
            # redact it, and drop the chained exception so a traceback cannot show the original text.
            raise NetworkError(f"{host}: {type(e).__name__}: {redact(e)}") from None
    raise FetchError(f"Too many redirects from {redact(url)[:120]}")


TRANSIENT = (429, 500, 502, 503, 504)


def fetch_retrying(url: str, *, attempts: int = 3, sleep=None, base_delay: float = 2.0, **kw) -> Fetched:
    """`fetch` with bounded retries for temporary failures only: network errors and HTTP 429/5xx (waits 2 s, 8 s;
    a Retry-After up to 60 s is honoured). Any other answer is returned at once; the last error is raised."""
    import time
    sleep = sleep or time.sleep
    for i in range(attempts):
        try:
            got = fetch(url, **kw)
        except NetworkError:
            if i == attempts - 1:
                raise
            sleep(base_delay * (4 ** i))
            continue
        if got.status not in TRANSIENT or i == attempts - 1:
            return got
        ra = (got.headers or {}).get("retry-after", "")
        sleep(min(60.0, float(ra)) if ra.isdigit() else base_delay * (4 ** i))
    raise FetchError("unreachable")  # pragma: no cover


_ROBOTS: dict[str, RobotFileParser] = {}


def robots_allows(url: str, *, allow: set[str], agent: str | None = None) -> bool:
    """Honour robots.txt for crawl-like fetches (competitor sitemaps). An unreachable robots.txt allows."""
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    rp = _ROBOTS.get(root)
    if rp is None:
        rp = RobotFileParser()
        try:
            got = fetch(root + "/robots.txt", allow=allow, accept=("text/",), max_bytes=512 * 1024)
            rp.parse(got.text().splitlines() if got.status == 200 else [])
        except FetchError:
            rp.parse([])
        _ROBOTS[root] = rp
    return rp.can_fetch(agent or get_settings().research_user_agent, url)
