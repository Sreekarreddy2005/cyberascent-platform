"""SSRF-safe fetcher (app/net.py): every guarantee in its docstring, with no real network."""
import socket

import httpx
import pytest

from app import net
from app.net import FetchError, fetch

PUBLIC = "93.184.216.34"


@pytest.fixture
def wire(monkeypatch):
    """Route the fetcher's HTTP client to a handler; record every request it sends."""
    seen, routes = [], {}
    real = httpx.Client

    def handler(request: httpx.Request):
        seen.append(request)
        host = request.headers["host"]
        fn = routes.get((host, request.url.path)) or routes.get(host)
        return fn(request) if fn else httpx.Response(404)

    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return seen, routes


def dns(table):
    """A resolver with the same checks as the real one, over a fixed table (host → addresses)."""
    def fake_getaddrinfo(host, port, type=0):
        if host not in table:
            raise socket.gaierror("no such host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in table[host]]
    return fake_getaddrinfo


def test_https_only(wire):
    with pytest.raises(FetchError, match="Only HTTPS"):
        fetch("http://docs.example.com/x", allow={"docs.example.com"})
    with pytest.raises(FetchError, match="Only HTTPS"):
        fetch("file:///etc/passwd", allow={"docs.example.com"})


def test_host_must_be_on_the_allow_list(wire):
    with pytest.raises(FetchError, match="allow-list"):
        fetch("https://evil.example.org/", allow={"docs.example.com"})
    # suffix tricks do not pass
    with pytest.raises(FetchError, match="allow-list"):
        fetch("https://docs.example.com.evil.org/", allow={"docs.example.com"})


def test_credentials_in_url_refused(wire):
    with pytest.raises(FetchError, match="Credentials"):
        fetch("https://user:pw@docs.example.com/", allow={"docs.example.com"}, resolver=lambda h, p: [PUBLIC])


@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254",
                                  "0.0.0.0", "100.64.0.1"])
def test_private_addresses_refused(monkeypatch, addr):
    monkeypatch.setattr(socket, "getaddrinfo", dns({"docs.example.com": [addr]}))
    with pytest.raises(FetchError, match="non-public"):
        net._public_addresses("docs.example.com", 443)


def test_one_private_address_among_public_ones_is_refused(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", dns({"docs.example.com": [PUBLIC, "10.1.2.3"]}))
    with pytest.raises(FetchError, match="non-public"):
        net._public_addresses("docs.example.com", 443)


def test_connection_is_pinned_to_the_checked_address(wire):
    """DNS rebinding: the request goes to the address that was checked, with SNI and Host set to the name."""
    seen, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=b"ok")
    got = fetch("https://docs.example.com/page", allow={"docs.example.com"}, resolver=lambda h, p: [PUBLIC])
    assert got.body == b"ok"
    req = seen[0]
    assert req.url.host == PUBLIC
    assert req.headers["host"] == "docs.example.com"
    assert req.extensions["sni_hostname"] == "docs.example.com"


def test_redirect_to_a_host_off_the_allow_list_is_refused(wire):
    _, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(302, headers={"location": "https://evil.example.org/"})
    with pytest.raises(FetchError, match="allow-list"):
        fetch("https://docs.example.com/", allow={"docs.example.com"}, resolver=lambda h, p: [PUBLIC])


def test_redirect_to_a_private_address_is_refused(wire, monkeypatch):
    _, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(302, headers={"location": "https://int.example.com/x"})
    monkeypatch.setattr(socket, "getaddrinfo", dns({"docs.example.com": [PUBLIC], "int.example.com": ["10.0.0.7"]}))
    with pytest.raises(FetchError, match="non-public"):
        fetch("https://docs.example.com/", allow={"example.com"})


def test_redirect_to_http_is_refused(wire):
    _, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(301, headers={"location": "http://docs.example.com/x"})
    with pytest.raises(FetchError, match="Only HTTPS"):
        fetch("https://docs.example.com/", allow={"docs.example.com"}, resolver=lambda h, p: [PUBLIC])


def test_redirect_loop_stops(wire):
    _, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(302, headers={"location": "/again"})
    with pytest.raises(FetchError, match="Too many redirects"):
        fetch("https://docs.example.com/", allow={"docs.example.com"}, resolver=lambda h, p: [PUBLIC])


def test_declared_oversize_refused(wire):
    _, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(
        200, headers={"content-type": "text/html", "content-length": "999999"}, content=b"x")
    with pytest.raises(FetchError, match="too large"):
        fetch("https://docs.example.com/", allow={"docs.example.com"}, max_bytes=1000, resolver=lambda h, p: [PUBLIC])


def test_streamed_oversize_refused(wire):
    _, routes = wire
    def chunks():
        for _ in range(10):
            yield b"x" * 500
    routes["docs.example.com"] = lambda r: httpx.Response(200, headers={"content-type": "text/html"},
                                                          content=chunks())
    with pytest.raises(FetchError, match="exceeded"):
        fetch("https://docs.example.com/", allow={"docs.example.com"}, max_bytes=1000, resolver=lambda h, p: [PUBLIC])


def test_unexpected_content_type_refused(wire):
    _, routes = wire
    routes["docs.example.com"] = lambda r: httpx.Response(200, headers={"content-type": "application/octet-stream"},
                                                          content=b"MZ")
    with pytest.raises(FetchError, match="content type"):
        fetch("https://docs.example.com/", allow={"docs.example.com"}, resolver=lambda h, p: [PUBLIC])


def test_plain_http_only_for_explicit_hosts(wire):
    _, routes = wire
    routes["127.0.0.1:8080"] = lambda r: httpx.Response(200, headers={"content-type": "text/plain"}, content=b"bench")
    got = fetch("http://127.0.0.1:8080/x", allow={"127.0.0.1"}, http_hosts={"127.0.0.1"})
    assert got.body == b"bench"


def test_robots_disallow_is_honoured(wire, monkeypatch):
    _, routes = wire
    net._ROBOTS.clear()
    monkeypatch.setattr(socket, "getaddrinfo", dns({"comp.example.com": [PUBLIC]}))
    routes[("comp.example.com", "/robots.txt")] = lambda r: httpx.Response(
        200, headers={"content-type": "text/plain"}, content=b"User-agent: *\nDisallow: /private/\n")
    assert not net.robots_allows("https://comp.example.com/private/sitemap.xml", allow={"comp.example.com"})
    assert net.robots_allows("https://comp.example.com/sitemap.xml", allow={"comp.example.com"})
    net._ROBOTS.clear()
