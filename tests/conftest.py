"""Tests run against a real PostgreSQL database (ca_platform_test) because the guarantees under test
(SKIP LOCKED, unique keys, append-only triggers) are database behaviour."""
import os
import tempfile

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import Settings

# The owner role's address and password come from .env (CA_DATABASE_URL), never from code.
_OWNER = make_url(os.environ.get("CA_TEST_ADMIN_URL") or Settings().database_url)
BASE = _OWNER.set(database="ca_platform").render_as_string(hide_password=False).rsplit("/", 1)[0] + "/"
TEST_URL = os.environ.get("CA_TEST_DATABASE_URL", BASE + "ca_platform_test")
os.environ["CA_DATABASE_URL"] = TEST_URL
os.environ["CA_MODEL_PROVIDER"] = "fake"
os.environ["CA_ENV"] = "test"
_KEYDIR = tempfile.mkdtemp(prefix="ca-test-keys-")
os.environ["CA_TOTP_KEY_FILE"] = os.path.join(_KEYDIR, "totp-keys.json")
os.environ["CA_MEDIA_DIR"] = os.path.join(_KEYDIR, "media")
# No test reaches the local website test bench through the SEO executor; execution tests inject a fake site.
os.environ["CA_WEBSITE_SEO_KEY_FILE"] = os.path.join(_KEYDIR, "no-website-seo-key.json")

# Settings also read the developer's .env. Every API credential is blanked here (environment beats .env), so no
# test can call a real API with a real key or see its value; a test that needs a key sets a dummy one.
for _field in Settings.model_fields:
    if _field.endswith(("_key", "_password", "_token", "_secret")):
        os.environ["CA_" + _field.upper()] = ""


@pytest.fixture(scope="session", autouse=True)
def database():
    admin = create_engine(BASE + "ca_platform", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS ca_platform_test WITH (FORCE)"))
        c.execute(text("CREATE DATABASE ca_platform_test"))
    admin.dispose()
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config("alembic.ini"), "head")
    from app import secretbox
    secretbox.init_keys()
    yield


TABLES = ("indexnow_submissions, pagespeed_results, seo_reports, seo_changes, seo_recommendations, seo_findings, seo_pages, seo_crawls, geo_runs, geo_questions, "
          "topics, research_signals, collector_runs, platform_settings, login_failures, "
          "approvals, content_versions, content_items, jobs, model_usage, spend_caps, alerts, kb_courses, "
          "kb_claims, kb_brand, blog_lessons, metric_rows, baseline_snapshots, user_sessions, audit_log, users")


@pytest.fixture(autouse=True)
def clean():
    from app.db import engine
    with engine().begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db():
    from app.db import SessionLocal
    s = SessionLocal()
    yield s
    s.rollback()
    s.close()


def make_user(db, role, email=None):
    from app.models import User
    from app.security import hash_password, new_totp_secret, set_totp_secret
    u = User(email=email or f"{role}@t.test", name=role, role=role, password_hash=hash_password("a-long-password-1"),
             totp_enabled=True)
    db.add(u)
    db.flush()
    set_totp_secret(u, new_totp_secret())
    db.flush()
    return u


def load_kb(db):
    from app.knowledge.loader import load_claims, load_courses
    load_courses(db, b"name,duration,mode\nSAP FICO,60 hours,Live online\n", "t.csv", None)
    load_claims(db, b"kind,text,pattern\nbanned,100% placement guarantee,100\\s*%\\s*(job|placement)\n"
                    b"banned,No.1 institute,no\\.?\\s*1\n", "t.csv", None)


@pytest.fixture(autouse=True)
def _no_real_ollama(monkeypatch):
    """Tests never query or unload models on the developer's real Ollama (a generation may be running there).
    Residency tests install their own `Residency` with a fake Ollama."""
    from app import gateway

    class _Off(gateway.Residency):
        def ensure(self, url, model, ctx):
            return None

        def release(self, url=None):
            return None

        def observe(self, url):
            return None
    monkeypatch.setattr(gateway, "RESIDENCY", _Off())
