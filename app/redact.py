"""Credential redaction for everything the platform writes down: exception text, logged and recorded URLs, job
errors, collector notes, alerts, audit details and dashboard messages.

Two layers, so a key is caught even where one layer alone would miss it:
1. **By parameter name:** the value of any query-string-like `name=value` whose name is a credential name
   (`key`, `apikey`, `api_key`, `access_token`, …) becomes `[REDACTED]`. This covers APIs that take the key in the
   URL (Bing Webmaster `apikey=`, PageSpeed Insights `key=`), including URLs that were truncated or URL-encoded.
2. **By value:** every configured secret (the `*_key`, `*_password`, `*_token`, `*_secret` settings) is replaced
   wherever it appears, raw or URL-encoded, so a key echoed back in an error body or a header dump is caught too.

New credentials need no change here if their setting name ends in one of SECRET_SUFFIXES.
"""
import logging
import re
from collections.abc import Iterable
from urllib.parse import quote, quote_plus

MARK = "[REDACTED]"
SECRET_PARAMS = ("apikey", "api_key", "api-key", "key", "access_token", "accesstoken", "token", "auth", "client_secret",
                 "secret", "password", "passwd", "registrationkey", "subscription-key", "x-api-key", "authorization-key", "sig", "signature")
SECRET_SUFFIXES = ("_key", "_password", "_token", "_secret")
MIN_SECRET_LEN = 8  # shorter values would redact ordinary words; real API keys are far longer

_NAMES = "|".join(re.escape(p) for p in SECRET_PARAMS)
# name=value in a query string, also when the whole URL is itself URL-encoded (…%26key%3D…). The value runs to the
# next separator: &, whitespace, quotes, brackets, #, or an encoded &, space, # or =.
_PARAM_RE = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_-])|(?<=%26)|(?<=%3F))(" + _NAMES + r")(=|%3D)"
    r"((?:[^&\s'\"<>()\[\]{},;#%]|%(?!26|20|23|3D)[0-9A-F]{2})+)")
# "name": "value" or name: value, as in JSON bodies and header dumps.
_FIELD_RE = re.compile(r"(?i)([\"']?)(?<![A-Za-z0-9_-])(" + _NAMES + r")\1(\s*:\s*)([\"']?)([^\s\"',;}]+)\4")


def configured_secrets() -> list[str]:
    """Values of every credential setting that is set. Read on each call, so a changed .env is honoured."""
    from app.config import get_settings
    s = get_settings()
    out = []
    for name, value in s.model_dump().items():
        if name.endswith(SECRET_SUFFIXES) and isinstance(value, str) and len(value) >= MIN_SECRET_LEN:
            out.append(value)
    return out


def redact(text, secrets: Iterable[str] | None = None) -> str:
    """`text` with every credential replaced by [REDACTED]. Accepts anything; non-strings are converted."""
    if text is None:
        return ""
    s = text if isinstance(text, str) else str(text)
    for v in sorted(set(configured_secrets() if secrets is None else secrets), key=len, reverse=True):
        if len(v) < MIN_SECRET_LEN:
            continue
        for form in {v, quote(v, safe=""), quote_plus(v)}:
            s = s.replace(form, MARK)
    s = _PARAM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{MARK}", s)
    return _FIELD_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(1)}{m.group(3)}{m.group(4)}{MARK}{m.group(4)}", s)


def redact_obj(obj, secrets: Iterable[str] | None = None):
    """Redact every string inside a JSON-like structure (dicts, lists, tuples). Keys are kept."""
    secrets = list(configured_secrets() if secrets is None else secrets)
    if isinstance(obj, str):
        return redact(obj, secrets)
    if isinstance(obj, dict):
        return {k: redact_obj(v, secrets) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(redact_obj(v, secrets) for v in obj)
    return obj


class RedactingFilter(logging.Filter):
    """Log filter that redacts the formatted message and any exception text before a handler writes it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001 — a bad format string must not stop logging
            msg = str(record.msg)
        record.msg, record.args = redact(msg), None
        if record.exc_info:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def install_log_redaction(logger: logging.Logger | None = None) -> None:
    """Attach the filter to every handler of the root logger (records from child loggers pass through the
    handlers, not the root logger's own filters). Idempotent."""
    root = logger or logging.getLogger()
    for h in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in h.filters):
            h.addFilter(RedactingFilter())
