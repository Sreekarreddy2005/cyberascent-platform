"""Phase 2A security: encrypted 2FA seeds (migration, recovery, rotation), throttling by address, the
least-privilege database role, and the gateway's ceilings, routes and budget pause."""
import json
from datetime import UTC, timedelta
from decimal import Decimal

import httpx
import pyotp
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app import gateway, secretbox
from app.config import get_settings
from app.db import session_scope
from app.jobs import queue
from app.models import Alert, Job, ModelUsage, SpendCap, User
from app.security import (
    encrypt_legacy_secrets,
    get_totp_secret,
    ip_throttled,
    record_ip_failure,
    retire_totp_key,
    rotate_totp_key,
    set_totp_secret,
    utcnow,
    verify_totp,
)
from tests.conftest import make_user


@pytest.fixture(autouse=True)
def _sections_mode(monkeypatch):
    """These tests drive the section-by-section path (kept for long guides); the single-request marketing path
    is tested in test_marketing_blog.py."""
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "blog_generation_mode", "sections")

# --- 2FA seeds at rest ---------------------------------------------------------------------------------

def test_totp_seed_is_stored_encrypted_and_still_verifies(db):
    u = make_user(db, "admin")
    seed = get_totp_secret(u)
    assert u.totp_secret.startswith("v1:k") and seed not in u.totp_secret
    assert verify_totp(u, pyotp.TOTP(seed).now())


def test_seed_copied_to_another_user_does_not_decrypt(db):
    a, b = make_user(db, "admin"), make_user(db, "sales")
    b.totp_secret = a.totp_secret  # e.g. a tampered row
    with pytest.raises(secretbox.SecretBoxError):
        get_totp_secret(b)


def test_tampered_ciphertext_is_rejected(db):
    u = make_user(db, "admin")
    head, blob = u.totp_secret.rsplit(":", 1)
    u.totp_secret = head + ":" + ("A" if blob[0] != "A" else "B") + blob[1:]
    with pytest.raises(secretbox.SecretBoxError):
        get_totp_secret(u)


def test_legacy_plain_seeds_are_migrated(db):
    u = make_user(db, "admin")
    plain = pyotp.random_base32()
    u.totp_secret = plain  # as stored before Phase 2A
    db.flush()
    assert encrypt_legacy_secrets(db) == 1
    assert secretbox.is_encrypted(u.totp_secret) and get_totp_secret(u) == plain
    assert encrypt_legacy_secrets(db) == 0  # idempotent


def test_legacy_seed_still_signs_in_and_is_encrypted_on_use(db):
    u = make_user(db, "admin")
    plain = pyotp.random_base32()
    u.totp_secret = plain
    assert verify_totp(u, pyotp.TOTP(plain).now())
    assert secretbox.is_encrypted(u.totp_secret)


def test_key_rotation_reencrypts_everything_and_old_key_retires(db):
    users = [make_user(db, r) for r in ("admin", "sales", "executive")]
    seeds = [get_totp_secret(u) for u in users]
    old = secretbox.key_id(users[0].totp_secret)
    with pytest.raises(secretbox.SecretBoxError, match="active key"):
        secretbox.remove_key(old)  # the active key is never removed
    old_ciphertext = users[2].totp_secret
    kid, n = rotate_totp_key(db)
    assert n == 3 and kid != old
    assert all(secretbox.key_id(u.totp_secret) == kid for u in users)
    assert [get_totp_secret(u) for u in users] == seeds  # same authenticators keep working
    users[2].totp_secret = old_ciphertext  # a seed still on the old key (e.g. restored from a backup)
    with pytest.raises(secretbox.SecretBoxError, match="still protects"):
        retire_totp_key(db, old)
    assert get_totp_secret(users[2]) == seeds[2]  # old key still readable until retired
    set_totp_secret(users[2], seeds[2])
    retire_totp_key(db, old)
    assert old not in secretbox.load_keys()["keys"]
    assert verify_totp(users[0], pyotp.TOTP(seeds[0]).now())


def test_rotation_rolled_back_leaves_every_seed_readable(db):
    u = make_user(db, "admin")
    db.commit()
    seed = get_totp_secret(u)
    rotate_totp_key(db)  # new key written to the file, rows re-encrypted in this transaction ...
    db.rollback()  # ... which then fails
    with session_scope() as s:
        again = s.get(User, u.id)
        assert get_totp_secret(again) == seed  # the previous key is still there


def test_missing_key_file_fails_closed(db, monkeypatch, tmp_path):
    u = make_user(db, "admin")
    monkeypatch.setattr(get_settings(), "totp_key_file", str(tmp_path / "absent.json"))
    with pytest.raises(secretbox.SecretBoxError, match="missing"):
        get_totp_secret(u)
    with pytest.raises(secretbox.SecretBoxError):
        set_totp_secret(u, "JBSWY3DPEHPK3PXP")


def test_key_file_is_private(tmp_path, monkeypatch):
    p = tmp_path / "k.json"
    assert secretbox.init_keys(p) and not secretbox.init_keys(p)
    assert oct(p.stat().st_mode)[-3:] == "600"


# --- throttling by address -----------------------------------------------------------------------------

def test_address_is_throttled_after_repeated_failures(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_ip_max_failures", 3)
    for _ in range(3):
        assert not ip_throttled(db, "203.0.113.9")
        record_ip_failure(db, "203.0.113.9")
    assert ip_throttled(db, "203.0.113.9")
    assert not ip_throttled(db, "203.0.113.10")  # other addresses unaffected


def test_password_spraying_across_accounts_is_throttled(monkeypatch):
    """Many accounts, one address: account lockout alone never triggers; the address throttle does."""
    import re

    from fastapi.testclient import TestClient

    from app.web.main import app
    monkeypatch.setattr(get_settings(), "login_ip_max_failures", 4)
    c = TestClient(app, follow_redirects=False)
    outcomes = []
    for i in range(6):
        tok = re.search(r'name="pre_csrf" value="([^"]+)"', c.get("/login").text).group(1)
        r = c.post("/login", data={"email": f"user{i}@t.test", "password": "guess-guess-1", "pre_csrf": tok})
        outcomes.append(r.headers["location"].split("error=")[-1])
    assert outcomes[:4] == ["invalid"] * 4 and outcomes[4:] == ["throttled"] * 2


# --- least-privilege role ------------------------------------------------------------------------------

@pytest.mark.parametrize("stmt", [
    "UPDATE audit_log SET action = 'x'",
    "DELETE FROM audit_log",
    "UPDATE approvals SET decision = 'approved'",
    "DELETE FROM approvals",
    "TRUNCATE jobs",
    "DROP TABLE jobs",
    "ALTER TABLE users ADD COLUMN x int",
    "CREATE TABLE evil (id int)",
    "UPDATE alembic_version SET version_num = 'x'",
])
def test_app_role_cannot_rewrite_history_or_schema(stmt):
    from app.db import engine
    with engine().connect() as c, pytest.raises(ProgrammingError, match="permission denied|must be owner"):
        c.execute(text("SET ROLE ca_app"))
        c.execute(text(stmt))


def test_app_role_can_do_normal_work():
    from app.db import engine
    with engine().connect() as c:
        c.execute(text("SET ROLE ca_app"))
        c.execute(text("INSERT INTO audit_log (actor_type, actor_label, action, detail) "
                       "VALUES ('system', 't', 'test.event', '{}')"))
        c.execute(text("INSERT INTO jobs (kind, business_key, payload, status, attempts, max_attempts, errors) "
                       "VALUES ('system.echo', 'k1', '{}', 'queued', 0, 1, '[]')"))
        c.execute(text("UPDATE jobs SET status = 'running' WHERE business_key = 'k1'"))
        c.execute(text("DELETE FROM jobs WHERE business_key = 'k1'"))
        c.execute(text("SELECT count(*) FROM topics"))  # tables from later migrations are covered
        c.rollback()


# --- gateway: prices, ceilings, routes, pause ----------------------------------------------------------

def test_prices_are_per_million_tokens_and_local_is_free():
    assert gateway.cost("claude-haiku-5-5", 1_000_000, 1_000_000) == Decimal("0.60")
    assert gateway.cost("claude-sonnet-5-5", 10_000, 2_000) == Decimal("0.04")
    assert gateway.cost("qwen2.5:latest", 10**6, 10**6) == 0


def test_unpriced_or_hosted_models_are_not_called(monkeypatch):
    monkeypatch.setattr(get_settings(), "model_provider", "ollama")
    with pytest.raises(gateway.ProviderDisabled):
        gateway.get_provider("claude-haiku-5-5")  # hosted providers wait for the production decision
    with pytest.raises(gateway.ProviderDisabled):
        gateway.price("claude-unknown-1")


def test_blog_has_a_five_dollar_monthly_ceiling_by_default(db):
    assert gateway.cap_for(db, "blog") == (Decimal("5.00"), 80)
    db.add(SpendCap(module="blog", monthly_cap_usd=Decimal("2.50"), alert_at_pct=50))
    db.flush()
    assert gateway.cap_for(db, "blog") == (Decimal("2.50"), 50)  # configurable


def test_worst_case_is_checked_before_the_call(db, monkeypatch):
    """A call whose worst case would cross the ceiling is refused up front, so spend never exceeds it."""
    monkeypatch.setattr(get_settings(), "model_cost_out_per_mtok", 10.0)  # $10 per million output tokens
    db.add(ModelUsage(module="blog", provider="x", model="m", cost_usd=Decimal("4.995")))
    db.flush()
    calls = []
    p = gateway.FakeProvider(responder=lambda *a: calls.append(1) or "ok")
    with pytest.raises(gateway.SpendCapReached):
        gateway.generate(db, "blog", "hi", task="blog.section", provider=p)  # 700 tokens * $10/M = $0.007
    assert calls == []


def test_article_ceiling_is_per_article(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "model_cost_out_per_mtok", 10.0)
    db.add(ModelUsage(module="blog", provider="x", model="m", cost_usd=Decimal("0.495"), work_ref="post-a"))
    db.flush()
    p = gateway.FakeProvider()
    with pytest.raises(gateway.ArticleBudgetReached):
        gateway.generate(db, "blog", "hi", task="blog.section", work_ref="post-a", provider=p)
    gateway.generate(db, "blog", "hi", task="blog.section", work_ref="post-b", provider=p)  # other article fine
    u = db.scalar(select(ModelUsage).where(ModelUsage.work_ref == "post-b"))
    assert u.task == "blog.section" and u.cost_usd > 0


def test_route_overrides_choose_the_model_per_task(monkeypatch):
    monkeypatch.setattr(get_settings(), "model_routes", json.dumps({"blog.section": "qwen3:8b"}))
    assert gateway.model_for("blog.section") == "qwen3:8b"
    assert gateway.model_for("blog.brief") == gateway.roles()["planner"]
    monkeypatch.setattr(get_settings(), "model_roles", json.dumps({"verifier": "other:1b"}))
    assert gateway.model_for("blog.claim_check") == "other:1b"
    assert gateway.model_for("blog.brief") == get_settings().model_name  # no role entry: environment default


def test_schema_output_is_parsed_and_bad_json_fails(db):
    ok = gateway.generate(db, "blog", "x", schema={"type": "object"},
                          provider=gateway.FakeProvider(responder=lambda *a: '{"a": 1}'))
    assert ok.data == {"a": 1}
    with pytest.raises(gateway.ModelError, match="valid JSON"):
        gateway.generate(db, "blog", "x", schema={"type": "object"},
                         provider=gateway.FakeProvider(responder=lambda *a: "not json"))


def test_ollama_sends_the_schema_and_disables_thinking_for_qwen3(monkeypatch):
    sent = []

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "{}"}, "prompt_eval_count": 1, "eval_count": 1}
    monkeypatch.setattr(gateway.httpx, "post", lambda *a, **kw: sent.append(kw["json"]) or R())
    monkeypatch.setattr(gateway.RESIDENCY, "ensure", lambda *a: None)
    gateway.OllamaProvider("http://x", "qwen3:8b", 5).complete("", "p", 10, 0, {"type": "object"})
    gateway.OllamaProvider("http://x", "qwen2.5:latest", 5).complete("", "p", 10, 0, None)
    assert sent[0]["format"] == {"type": "object"} and sent[0]["think"] is False
    assert "format" not in sent[1] and "think" not in sent[1]


def test_monthly_ceiling_pauses_the_job_until_next_month(db):
    from app.gateway.jobs import model_failure
    job = queue.enqueue(db, "model.generate", "pause-1", {})
    job.attempts = 1
    err = model_failure(gateway.SpendCapReached("Monthly ceiling reached for the blog module"))
    assert isinstance(err, queue.Deferred)
    queue.fail(db, job, err)
    assert job.status == "queued" and job.attempts == 0 and job.run_after == gateway.next_month_start()
    assert db.scalar(select(Alert).where(Alert.kind == "job_paused"))
    assert isinstance(model_failure(gateway.ArticleBudgetReached("x")), queue.PermanentError)


def test_next_month_start_rolls_over_december(monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(gateway, "utcnow", lambda: datetime(2026, 12, 8, 10, tzinfo=UTC))
    assert gateway.next_month_start() == datetime(2027, 1, 1, tzinfo=UTC)
    _ = (Job, timedelta, utcnow)


def test_metering_survives_a_rolled_back_job(db):
    gateway.generate(db, "blog", "hello", provider=gateway.FakeProvider(), work_ref="post-x")
    db.rollback()  # the job failed after the call
    with session_scope() as s:
        assert s.scalar(select(ModelUsage).where(ModelUsage.work_ref == "post-x")) is not None


def test_generation_jobs_get_a_long_lease(db):
    job = queue.enqueue(db, "blog.generate", "gen-lease", {})
    db.flush()
    claimed = queue.claim(db, "w1", kinds=["blog.generate"])
    assert claimed.id == job.id and claimed.lease_expires_at - utcnow() > timedelta(minutes=50)


class FakeOllama:
    """/api/ps, /api/tags and keep_alive=0 unloads, as Ollama answers them."""

    def __init__(self, sizes):
        self.sizes, self.loaded, self.unloads, self.chats = sizes, set(), [], []

    def get(self, url, **kw):
        body = ({"models": [{"name": m, "size": self.sizes[m]} for m in self.loaded]} if url.endswith("/api/ps")
                else {"models": [{"name": m, "size": z} for m, z in self.sizes.items()]})
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    def post(self, url, json=None, **kw):
        if url.endswith("/api/generate") and json.get("keep_alive") == 0:
            self.unloads.append(json["model"])
            self.loaded.discard(json["model"])
            return httpx.Response(200, json={}, request=httpx.Request("POST", url))
        self.chats.append(json)
        load = 0 if json["model"] in self.loaded else 4_000_000_000
        self.loaded.add(json["model"])
        return httpx.Response(200, json={"message": {"content": "x"}, "prompt_eval_count": 1, "eval_count": 9,
                                         "load_duration": load, "done_reason": "length"},
                              request=httpx.Request("POST", url))


def test_one_local_model_resident_at_a_time(monkeypatch):
    fake = FakeOllama({"a:1": 5_000_000_000, "b:1": 6_000_000_000, "huge:1": 14_000_000_000})
    monkeypatch.setattr(gateway.httpx, "get", fake.get)
    monkeypatch.setattr(gateway.httpx, "post", fake.post)
    monkeypatch.setattr(gateway, "RESIDENCY", gateway.Residency())
    fake.loaded.add("other-project:1")
    fake.sizes["other-project:1"] = 4_000_000_000
    pa, pb = (gateway.OllamaProvider("http://o", m, 5) for m in ("a:1", "b:1"))
    out = pa.complete("", "p", 10, 0)
    assert fake.unloads == ["other-project:1"] and fake.loaded == {"a:1"}
    assert out.load_ms == 4000 and out.truncated  # done_reason "length" = cut at max_tokens
    assert pa.complete("", "p", 10, 0).load_ms == 0 and fake.unloads == ["other-project:1"]  # kept warm
    pb.complete("", "p", 10, 0)
    assert fake.loaded == {"b:1"} and fake.unloads[-1] == "a:1"  # switching unloads the previous model
    assert fake.chats[0]["keep_alive"] == get_settings().model_keep_alive
    with pytest.raises(gateway.ModelTooLarge, match="memory budget"):
        gateway.OllamaProvider("http://o", "huge:1", 5).complete("", "p", 10, 0)
    gateway.RESIDENCY.release("http://o")
    assert fake.loaded == set()


def test_model_too_large_is_permanent_and_dropped_connection_retried_once(monkeypatch):
    from app.gateway.jobs import model_failure
    assert isinstance(model_failure(gateway.ModelTooLarge("x")), queue.PermanentError)
    calls = []

    def flaky(url, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("reset")
        return httpx.Response(200, json={"message": {"content": "ok"}}, request=httpx.Request("POST", url))
    monkeypatch.setattr(gateway.httpx, "post", flaky)
    monkeypatch.setattr(gateway.RESIDENCY, "ensure", lambda *a: None)
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    assert gateway.OllamaProvider("http://o", "a:1", 5).complete("", "p", 10, 0).text == "ok" and len(calls) == 2
