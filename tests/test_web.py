"""End-to-end through the HTTP layer: sign-in with 2FA, CSRF, and every page × every role against the matrix."""
import re

import pyotp
import pytest
from fastapi.testclient import TestClient

from app.db import session_scope
from app.models import ROLES
from app.permissions import can
from tests.conftest import make_user

PAGES = {"/overview": "dashboard.view", "/search": "search.view", "/approvals": "approvals.view",
         "/topics": "approvals.view", "/calendar": "approvals.view", "/learning": "approvals.view",
         "/knowledge": "knowledge.view", "/usage": "usage.view", "/jobs": "jobs.view", "/audit": "audit.view",
         "/users": "users.manage", "/growth": "seo.view", "/health": "seo.view", "/visibility": "search.view",
         "/visibility/panel": "seo.view", "/demand": "search.view", "/funnel": "dashboard.view",
         "/content": "search.view", "/nurture": "dashboard.view"}


def signed_in(role):
    from app.web.main import app
    with session_scope() as db:
        u = make_user(db, role)
        from app.security import get_totp_secret
        secret = get_totp_secret(u)
    c = TestClient(app, follow_redirects=False)
    tok = re.search(r'name="pre_csrf" value="([^"]+)"', c.get("/login").text).group(1)
    r = c.post("/login", data={"email": f"{role}@t.test", "password": "a-long-password-1", "pre_csrf": tok})
    assert r.headers["location"] == "/login/2fa"
    csrf = re.search(r'name="csrf" value="([^"]+)"', c.get("/login/2fa").text).group(1)
    r = c.post("/login/2fa", data={"code": pyotp.TOTP(secret).now(), "csrf": csrf})
    assert r.headers["location"] == "/"
    return c, csrf


@pytest.mark.parametrize("role", ROLES)
def test_every_page_matches_the_matrix(role):
    c, _ = signed_in(role)
    for path, perm in PAGES.items():
        assert c.get(path).status_code == (200 if can(role, perm) else 403), (role, path)


def test_unauthenticated_redirects_to_login():
    from app.web.main import app
    c = TestClient(app, follow_redirects=False)
    assert c.get("/approvals").headers["location"] == "/login"


def test_password_only_session_cannot_see_pages():
    from app.web.main import app
    with session_scope() as db:
        make_user(db, "admin")
    c = TestClient(app, follow_redirects=False)
    tok = re.search(r'name="pre_csrf" value="([^"]+)"', c.get("/login").text).group(1)
    c.post("/login", data={"email": "admin@t.test", "password": "a-long-password-1", "pre_csrf": tok})
    assert c.get("/overview").headers["location"] == "/login/2fa"


def test_post_without_csrf_is_refused():
    c, _ = signed_in("admin")
    r = c.post("/jobs/baseline", data={"csrf": "wrong"})
    assert r.status_code == 403


def test_lockout_after_repeated_failures():
    from app.web.main import app
    with session_scope() as db:
        make_user(db, "admin")
    c = TestClient(app, follow_redirects=False)
    for _ in range(5):
        tok = re.search(r'name="pre_csrf" value="([^"]+)"', c.get("/login").text).group(1)
        r = c.post("/login", data={"email": "admin@t.test", "password": "wrong-password-xx", "pre_csrf": tok})
    assert "locked" in r.headers["location"]
    tok = re.search(r'name="pre_csrf" value="([^"]+)"', c.get("/login").text).group(1)
    r = c.post("/login", data={"email": "admin@t.test", "password": "a-long-password-1", "pre_csrf": tok})
    assert "locked" in r.headers["location"]


def test_security_headers():
    from app.web.main import app
    r = TestClient(app).get("/login")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_production_forces_secure_cookies_and_hsts(monkeypatch):
    from app.config import get_settings
    from app.web.main import app
    monkeypatch.setenv("CA_ENV", "production")
    monkeypatch.setenv("CA_COOKIE_SECURE", "false")
    get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None
    r = TestClient(app, follow_redirects=False, base_url="https://testserver").get("/login")
    assert "secure" in r.headers.get("set-cookie", "").lower()
    assert r.headers.get("strict-transport-security") == "max-age=31536000"
