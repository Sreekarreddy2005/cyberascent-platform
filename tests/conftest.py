"""Tests run against a real PostgreSQL database (ca_platform_test) because the guarantees under test
(SKIP LOCKED, unique keys, append-only triggers) are database behaviour."""
import os
import tempfile

import pytest
from sqlalchemy import create_engine, text

BASE = "postgresql+psycopg://ca:ca@localhost:5433/"
TEST_URL = os.environ.get("CA_TEST_DATABASE_URL", BASE + "ca_platform_test")
os.environ["CA_DATABASE_URL"] = TEST_URL
os.environ["CA_MODEL_PROVIDER"] = "fake"
os.environ["CA_ENV"] = "test"
_KEYDIR = tempfile.mkdtemp(prefix="ca-test-keys-")
os.environ["CA_TOTP_KEY_FILE"] = os.path.join(_KEYDIR, "totp-keys.json")
os.environ["CA_MEDIA_DIR"] = os.path.join(_KEYDIR, "media")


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


TABLES = ("topics, research_signals, collector_runs, platform_settings, login_failures, "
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
