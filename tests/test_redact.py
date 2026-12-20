"""Credential redaction: API keys never reach exception text, recorded URLs, logs, job errors, collector notes, audit
details or dashboard messages. Dummy credentials only; the real keys in .env are replaced for every test."""
import io
import json
import logging

import httpx
import pytest
from sqlalchemy import select

from app import net
from app.config import get_settings
from app.redact import MARK, RedactingFilter, configured_secrets, redact, redact_obj

BING = "dummyBingKey0123456789abcdefABCDEF"
PSI = "AIzaDummyPageSpeedKey_0123456789-xyz"
ROOT_BING = "https://ssl.bing.com/webmaster/api.svc/json/GetKeywordStats"
ROOT_PSI = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"


@pytest.fixture(autouse=True)
def dummy_keys(monkeypatch):
    """Every credential setting is blanked, then the two under test get dummy values."""
    s = get_settings()
    for name in type(s).model_fields:
        if name.endswith(("_key", "_password", "_token", "_secret")):
            monkeypatch.setattr(s, name, "")
    monkeypatch.setattr(s, "bing_webmaster_api_key", BING)
    monkeypatch.setattr(s, "pagespeed_api_key", PSI)
    return s


def bing_url(q="actimize"):
    return f"{ROOT_BING}?apikey={BING}&q={q}&country=us&language=en-US"


def psi_url():
    return f"{ROOT_PSI}?url=https%3A%2F%2Fwww.cyberascent.com%2F&strategy=mobile&key={PSI}"


def assert_clean(text):
    assert BING not in text and PSI not in text, text
    assert BING[:12] not in text and PSI[:12] not in text, text  # no partial leak either


# --- the mechanism --------------------------------------------------------------------------------------------

def test_both_keys_are_known_secrets():
    assert {BING, PSI} <= set(configured_secrets())


@pytest.mark.parametrize("text", [
    bing_url(), psi_url(), bing_url()[:90],                                 # full and truncated URLs
    f"Redirect to {psi_url().replace('&', '%26').replace('?', '%3F').replace('=', '%3D')}",  # URL-encoded URL
    json.dumps({"apikey": BING, "q": "x"}), f"Authorization-Key: {BING}",  # JSON body, header dump
    f"Bing echoed the key back: {BING}.", f"quoted {httpx.URL(psi_url())}",
])
def test_redact_removes_every_form(text):
    out = redact(text)
    assert_clean(out)
    assert MARK in out


def test_redact_keeps_ordinary_text():
    plain = "monkey=banana; sort=key; https://www.cyberascent.com/course/actimize?utm_source=linkedin"
    assert redact(plain) == plain


def test_redact_obj_walks_structures():
    out = redact_obj({"why": f"failed {bing_url()}", "list": [psi_url(), 3], "n": None})
    assert_clean(json.dumps(out))
    assert out["list"][1] == 3 and out["n"] is None


# --- HTTP: exception text and returned URLs ---------------------------------------------------------------------

def _public(host, port):
    return ["203.0.113.10"]


def test_http_client_error_never_carries_the_key(monkeypatch):
    def boom(self, request, **kw):  # httpx puts the request URL in many of its messages
        raise httpx.ConnectError(f"All connection attempts failed for {request.url}")
    monkeypatch.setattr(httpx.Client, "send", boom)
    with pytest.raises(net.FetchError) as e:
        net.fetch(bing_url(), allow={"ssl.bing.com"}, resolver=_public)
    assert_clean(str(e.value))
    assert e.value.__cause__ is None and e.value.__suppress_context__  # no chained original in a traceback


def test_refused_url_message_is_redacted():
    with pytest.raises(net.FetchError) as e:
        net.fetch(psi_url().replace("https://", "http://"), allow={"www.googleapis.com"}, resolver=_public)
    assert_clean(str(e.value))


def test_returned_url_is_redacted(monkeypatch):
    def ok(self, request, **kw):
        return httpx.Response(200, headers={"content-type": "application/json"}, content=b"{}", request=request)
    monkeypatch.setattr(httpx.Client, "send", ok)
    got = net.fetch(psi_url(), allow={"www.googleapis.com"}, resolver=_public)
    assert_clean(got.url)
    assert got.url.startswith(ROOT_PSI)


# --- records: collector notes, job errors and results, alerts, audit --------------------------------------------

def test_bing_collector_note_is_redacted(db, monkeypatch):
    from app.research import collectors

    def leaky(url, **kw):  # worst case: an error that quotes the full request URL
        raise net.FetchError(f"ssl.bing.com failed for {url}")
    monkeypatch.setattr(collectors, "fetch", leaky)
    run = collectors.collect_bing(db)
    assert run.status == "failed" and run.note
    assert_clean(run.note)


def test_collector_crash_note_is_redacted(db, monkeypatch):
    from app.research import collectors

    def crash(db_):
        raise RuntimeError(f"unexpected answer from {bing_url()}")
    monkeypatch.setitem(collectors.COLLECTORS, "bing", crash)
    [run] = collectors.run_collectors(db, ["bing"])
    assert_clean(run.note)


def test_job_errors_results_and_alerts_are_redacted(db):
    from datetime import timedelta

    from app.jobs import queue
    from app.models import Alert, Job
    from app.security import utcnow
    job = Job(kind="research.collect", business_key="redact-test", payload={}, status="running", attempts=1,
              max_attempts=3, errors=[])
    db.add(job)
    db.flush()
    queue.fail(db, job, RuntimeError(f"GET {bing_url()} failed"))
    assert_clean(json.dumps(job.errors))
    queue.complete(db, job, {"why": f"partial: {psi_url()}"})
    assert_clean(json.dumps(job.result))
    job.status = "running"
    queue.fail(db, job, queue.Deferred(f"paused after {psi_url()}", utcnow() + timedelta(hours=1)))
    alert = db.scalar(select(Alert).where(Alert.kind == "job_paused"))
    assert_clean(alert.message)


def test_audit_detail_is_redacted(db):
    from app import audit
    from app.models import AuditLog
    audit.record(db, "research.failed", actor="system:test", detail={"error": f"fetch {bing_url()}",
                                                                      "nested": {"url": psi_url()}})
    row = db.scalar(select(AuditLog).where(AuditLog.action == "research.failed"))
    assert_clean(json.dumps(row.detail))


# --- dashboard and logs ------------------------------------------------------------------------------------------

def test_dashboard_flash_message_is_redacted():
    from starlette.requests import Request

    from app.web.main import _back
    req = Request({"type": "http", "method": "POST", "path": "/x", "headers": [], "query_string": b"",
                   "server": ("testserver", 80), "scheme": "http", "root_path": ""})
    resp = _back(req, "/growth", f"Run failed: {bing_url()}", "error")
    cookie = resp.headers["set-cookie"]
    assert_clean(cookie)


def test_log_lines_and_tracebacks_are_redacted():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    log = logging.getLogger("test.redact")
    log.addHandler(handler)
    log.propagate = False
    try:
        log.warning("job %s failed: %s", 7, f"GET {bing_url()}")
        try:
            raise ValueError(f"bad response from {psi_url()}")
        except ValueError:
            log.exception("collector crashed")
    finally:
        log.removeHandler(handler)
    out = stream.getvalue()
    assert "job 7 failed" in out and "collector crashed" in out and "ValueError" in out
    assert_clean(out)


def test_worker_installs_log_redaction(monkeypatch):
    from app.redact import install_log_redaction
    root = logging.getLogger()
    h = logging.StreamHandler(io.StringIO())
    root.addHandler(h)
    try:
        install_log_redaction()
        install_log_redaction()  # idempotent
        assert sum(isinstance(f, RedactingFilter) for f in h.filters) == 1
    finally:
        root.removeHandler(h)
