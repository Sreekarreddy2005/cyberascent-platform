"""Operator command `set-password`: replaces the password, clears lockout, signs the user out, is audited."""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import cli
from app.db import session_scope
from app.models import AuditLog, User, UserSession
from app.security import create_session, utcnow, verify_password
from tests.conftest import make_user


def _prompts(monkeypatch, *answers):
    it = iter(answers)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(it))


def test_set_password_replaces_password_ends_sessions_and_audits(monkeypatch):
    with session_scope() as db:
        u = make_user(db, "marketing_owner", email="srinivas@t.test")
        u.failed_logins, u.locked_until = 4, utcnow() + timedelta(minutes=10)
        create_session(db, u, ip=None)
        uid = u.id
    _prompts(monkeypatch, "a-brand-new-password-9", "a-brand-new-password-9")
    cli.set_password("Srinivas@t.test")  # email is matched case-insensitively
    with session_scope() as db:
        u = db.get(User, uid)
        assert verify_password(u.password_hash, "a-brand-new-password-9")
        assert not verify_password(u.password_hash, "a-long-password-1")
        assert u.failed_logins == 0 and u.locked_until is None
        assert db.scalar(select(func.count(UserSession.id)).where(UserSession.user_id == uid)) == 0
        assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.action == "user.password_set")) == 1


@pytest.mark.parametrize("answers, message", [
    (("short", "short"), "at least 12"),
    (("a-brand-new-password-9", "something-else-entirely"), "Passwords differ"),
])
def test_set_password_rejects_bad_input(monkeypatch, answers, message):
    with session_scope() as db:
        make_user(db, "marketing_owner", email="srinivas@t.test")
    _prompts(monkeypatch, *answers)
    with pytest.raises(SystemExit, match=message):
        cli.set_password("srinivas@t.test")


def test_set_password_unknown_user(monkeypatch):
    _prompts(monkeypatch, "a-brand-new-password-9", "a-brand-new-password-9")
    with pytest.raises(SystemExit, match="No such user"):
        cli.set_password("nobody@t.test")
