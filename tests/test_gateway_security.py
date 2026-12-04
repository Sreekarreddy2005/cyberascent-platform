from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app import gateway
from app.compliance import PRICE_RE
from app.db import session_scope
from app.knowledge.loader import LoadError, load_courses
from app.models import Alert, ModelUsage, SpendCap
from app.permissions import MATRIX, can
from app.security import hash_password, verify_password, verify_totp
from tests.conftest import make_user


class Priced(gateway.FakeProvider):
    pass


def test_gateway_meters_every_call(db):
    out = gateway.generate(db, "blog", "hello world", provider=gateway.FakeProvider())
    u = db.scalar(select(ModelUsage))
    assert u.module == "blog" and u.tokens_in > 0 and out.text.startswith("[fake")


def test_spend_cap_alerts_then_hard_stops(db, monkeypatch):
    monkeypatch.setattr(gateway, "_cost", lambda i, o: Decimal("40"))
    db.add(SpendCap(module="blog", monthly_cap_inr=Decimal("100"), alert_at_pct=50))
    db.flush()
    gateway.generate(db, "blog", "a", provider=gateway.FakeProvider())   # 40
    gateway.generate(db, "blog", "b", provider=gateway.FakeProvider())   # 80, alert at >=50 next check
    gateway.generate(db, "blog", "c", provider=gateway.FakeProvider())   # 120
    db.commit()
    with pytest.raises(gateway.SpendCapReached):
        gateway.generate(db, "blog", "d", provider=gateway.FakeProvider())
    db.rollback()
    with session_scope() as s:
        kinds = {a.dedupe_key.split(":")[0] for a in s.scalars(select(Alert))}
    assert {"warn", "cap"} <= kinds  # alerts survive the rolled-back call


def test_total_cap_applies_across_modules(db, monkeypatch):
    monkeypatch.setattr(gateway, "_cost", lambda i, o: Decimal("60"))
    db.add(SpendCap(module="_total", monthly_cap_inr=Decimal("100"), alert_at_pct=80))
    db.flush()
    gateway.generate(db, "blog", "a", provider=gateway.FakeProvider())
    gateway.generate(db, "social", "b", provider=gateway.FakeProvider())
    with pytest.raises(gateway.SpendCapReached):
        gateway.generate(db, "seo", "c", provider=gateway.FakeProvider())


@pytest.mark.parametrize("text_", ["Only ₹4,999", "Rs. 5000", "fees 20000/-", "INR 12k", "Flat 20% off",
                                   "easy EMI options", "pricing on request", "$199"])
def test_price_patterns_caught(text_):
    assert PRICE_RE.search(text_)


@pytest.mark.parametrize("text_", ["10+ years 5 projects", "60 hours of labs", "cloud cost optimisation",
                                   "Courses 2027 batch", "IAM fundamentals"])
def test_ordinary_text_not_flagged(text_):
    assert not PRICE_RE.search(text_)


def test_course_with_price_is_refused(db):
    with pytest.raises(LoadError):
        load_courses(db, b"name,duration,mode,outcomes\nSAP,60 hours,Online,Fee only Rs 20000\n", "x.csv", None)


def test_audit_log_and_approvals_are_append_only(db):
    from app import audit
    audit.record(db, "test.event", actor="system")
    db.commit()
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("UPDATE audit_log SET action = 'x'"))
        db.flush()
    db.rollback()
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("DELETE FROM audit_log"))
    db.rollback()


def test_passwords_and_totp(db):
    import pyotp
    h = hash_password("a-long-password-1")
    assert verify_password(h, "a-long-password-1") and not verify_password(h, "wrong")
    with pytest.raises(ValueError):
        hash_password("short")
    u = make_user(db, "admin")
    code = pyotp.TOTP(u.totp_secret).now()
    assert verify_totp(u, code)
    assert not verify_totp(u, code), "the same code must not work twice"


def test_permission_matrix_shape():
    assert MATRIX["approvals.decide"] == {"marketing_owner"}
    assert can("sales", "leads.contact") and not can("marketing_owner", "leads.contact")
    assert not can("executive", "approvals.view") and can("executive", "dashboard.view")
    assert MATRIX["users.manage"] == {"admin"}
