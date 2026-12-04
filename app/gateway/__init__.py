"""Model gateway: the only way any module talks to a language model.

* provider abstraction: `ollama` (local open-weight models, free) or `fake` (tests); add hosted providers later
* every call is metered per module (tokens, cost in INR, latency, success)
* monthly spend caps per module and in total: alert at a threshold, hard stop at the cap
"""
import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import engine
from app.models import Alert, ModelUsage, SpendCap
from app.security import utcnow

MODULES = ("blog", "social", "seo", "whatsapp", "analytics", "system")
TOTAL = "_total"


class SpendCapReached(Exception):
    pass


class ModelError(Exception):
    pass


@dataclass
class Completion:
    text: str
    tokens_in: int
    tokens_out: int
    model: str
    provider: str


class Provider:
    name = "base"

    def complete(self, system: str, prompt: str, max_tokens: int, temperature: float) -> Completion:
        raise NotImplementedError


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, url: str, model: str, timeout: int):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout

    def complete(self, system, prompt, max_tokens, temperature):
        try:
            r = httpx.post(f"{self.url}/api/chat", timeout=self.timeout, json={
                "model": self.model, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "options": {"num_predict": max_tokens, "temperature": temperature},
            })
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ModelError(f"Ollama call failed: {e}") from e
        d = r.json()
        return Completion(d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0),
                          self.model, self.name)


class FakeProvider(Provider):
    """Deterministic, offline. For tests and for running the portal without a model."""
    name = "fake"

    def complete(self, system, prompt, max_tokens, temperature):
        text = f"[fake model] {prompt[:200]}"
        return Completion(text, len(prompt.split()), len(text.split()), "fake-1", self.name)


def get_provider() -> Provider:
    s = get_settings()
    if s.model_provider == "ollama":
        return OllamaProvider(s.ollama_url, s.model_name, s.model_timeout_seconds)
    if s.model_provider == "fake":
        return FakeProvider()
    raise ValueError(f"Unknown model provider {s.model_provider}")


def _month_start() -> datetime:
    n = utcnow()
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_spend(db: Session, module: str | None = None) -> Decimal:
    q = select(func.coalesce(func.sum(ModelUsage.cost_inr), 0)).where(ModelUsage.at >= _month_start())
    if module and module != TOTAL:
        q = q.where(ModelUsage.module == module)
    return Decimal(db.scalar(q))


def _cost(tokens_in: int, tokens_out: int) -> Decimal:
    s = get_settings()
    return (Decimal(str(s.model_cost_in_per_1k)) * tokens_in + Decimal(str(s.model_cost_out_per_1k)) * tokens_out) \
        / Decimal(1000)


def _alert(db: Session, key: str, message: str) -> None:
    # Own connection and commit: the alert must survive even when the caller's transaction rolls back.
    with engine().begin() as conn:
        conn.execute(insert(Alert).values(kind="spend", dedupe_key=key, message=message)
                     .on_conflict_do_nothing(index_elements=["dedupe_key"]))


def check_caps(db: Session, module: str) -> None:
    """Raise SpendCapReached if the module or the total is at its cap; raise an alert at the threshold."""
    month = _month_start().strftime("%Y-%m")
    for scope in (module, TOTAL):
        cap = db.get(SpendCap, scope)
        if cap is None:
            continue
        spent = month_spend(db, scope)
        label = "all modules" if scope == TOTAL else f"the {scope} module"
        if spent >= cap.monthly_cap_inr:
            _alert(db, f"cap:{scope}:{month}", f"Spend cap reached for {label}: ₹{spent:.2f} of "
                                               f"₹{cap.monthly_cap_inr:.2f}. Model calls are stopped.")
            raise SpendCapReached(f"Monthly spend cap reached for {label}")
        if spent >= cap.monthly_cap_inr * cap.alert_at_pct / 100:
            _alert(db, f"warn:{scope}:{month}", f"{label.capitalize()} has used ₹{spent:.2f} of its "
                                                f"₹{cap.monthly_cap_inr:.2f} monthly cap ({cap.alert_at_pct}% alert).")


def generate(db: Session, module: str, prompt: str, *, system: str = "", max_tokens: int = 800,
             temperature: float = 0.4, provider: Provider | None = None) -> Completion:
    if module not in MODULES:
        raise ValueError(f"Unknown module {module}")
    check_caps(db, module)
    provider = provider or get_provider()
    started = time.monotonic()
    try:
        out = provider.complete(system, prompt, max_tokens, temperature)
    except ModelError as e:
        db.add(ModelUsage(module=module, provider=provider.name, model=getattr(provider, "model", "?"),
                          ok=False, error=str(e)[:1000], latency_ms=int((time.monotonic() - started) * 1000)))
        raise
    db.add(ModelUsage(module=module, provider=out.provider, model=out.model, tokens_in=out.tokens_in,
                      tokens_out=out.tokens_out, cost_inr=_cost(out.tokens_in, out.tokens_out),
                      latency_ms=int((time.monotonic() - started) * 1000), ok=True))
    db.flush()
    return out
