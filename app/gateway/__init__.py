"""Model gateway: the only way any module talks to a language model.

* route table: each task (blog.brief, blog.section, …) has limits and a role (planner, writer, verifier,
  structured); each role names a model in configuration (CA_MODEL_ROLES), so no business logic names a model
* local model lifecycle: one model resident at a time (switching unloads the previous one; consecutive calls keep
  it warm), a memory budget checked before loading, output truncation detected, one retry on a dropped connection
* providers: `ollama` (local open-weight models, free) and `fake` (tests). Hosted providers are designed for but
  not enabled: the paid benchmark and the production model choice wait until local evaluation is complete
* every call is metered in USD per module, per task and per piece of work (article), with latency and outcome
* ceilings, checked BEFORE a call against its worst-case cost, so a call can never take spend past a ceiling:
  - a monthly cap per module and in total (the blog module defaults to $5.00)
  - a per-article ceiling (default $0.50) over every call made for one article
  These are maximum limits, not targets.
"""
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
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
# Defaults when no cap row exists for a module. The approved blog ceiling (Phase 2A approval, 8 Dec 2026).
DEFAULT_CAPS_USD = {"blog": Decimal("5.00")}

# USD per million tokens (input, output). Verified 8 Dec 2026 against Anthropic's published model list.
# A hosted model that is not listed here cannot be called: it could not be metered.
PRICES_USD_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00")),
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00")),
}


log = logging.getLogger("gateway")


@dataclass(frozen=True)
class Route:
    model: str | None = None  # None: the model of the task's role (CA_MODEL_ROLES), else CA_MODEL_NAME
    max_tokens: int = 800
    temperature: float = 0.3
    role: str | None = None


# The tasks the blog agent runs, grouped into roles. Temperatures are low where the output is checked.
ROUTES: dict[str, Route] = {
    "default": Route(),
    "blog.brief": Route(max_tokens=1200, temperature=0.3, role="planner"),
    "blog.section": Route(max_tokens=700, temperature=0.5, role="writer"),
    "blog.edit": Route(max_tokens=800, temperature=0.3, role="writer"),
    "blog.repair": Route(max_tokens=300, temperature=0.2, role="writer"),
    "blog.claim_check": Route(max_tokens=60, temperature=0.0, role="verifier"),
    "blog.meta": Route(max_tokens=300, temperature=0.2, role="structured"),
    "blog.diagram": Route(max_tokens=300, temperature=0.2, role="structured"),
    # Single-request marketing path (9 Dec): the article with its metadata; batched checks and repairs.
    "blog.article": Route(max_tokens=2600, temperature=0.6, role="writer"),
    "blog.verify_batch": Route(max_tokens=400, temperature=0.0, role="verifier"),
    "blog.repair_batch": Route(max_tokens=1000, temperature=0.3, role="writer"),
}
ROLES = ("planner", "writer", "verifier", "structured")


class SpendCapReached(Exception):
    """A monthly ceiling would be passed. Work pauses until the next month or a higher cap."""


class ArticleBudgetReached(SpendCapReached):
    """This article's ceiling would be passed. Needs a person: the article is not finished automatically."""


class ModelError(Exception):
    pass


class PromptTooLong(ModelError):
    """Not retryable: the same input will always be too long."""


class ProviderDisabled(ModelError):
    """Not retryable: the configured model needs a provider that is not enabled in this environment."""


class ModelTooLarge(ProviderDisabled):
    """Not retryable: loading the model would exceed the configured memory budget."""


@dataclass
class Completion:
    text: str
    tokens_in: int
    tokens_out: int
    model: str
    provider: str
    data: dict | list | None = field(default=None)  # parsed JSON when a schema was requested
    truncated: bool = False  # the answer stopped at max_tokens
    load_ms: int = 0  # time spent loading the model for this call (0 when it was already resident)


class Provider:
    name = "base"
    model = "?"

    def complete(self, system: str, prompt: str, max_tokens: int, temperature: float,
                 schema: dict | None = None) -> Completion:
        raise NotImplementedError


def estimate_tokens(text: str) -> int:
    """Cautious (high) estimate for English: ~3.5 characters per token."""
    return int(len(text) / 3.5) + 1


class Residency:
    """Which local model is in memory. One at a time: before a different model is used, every other resident
    model is unloaded (keep_alive 0) and the new one is checked against the memory budget. Consecutive calls to the
    same model skip all of this (it stays warm for `model_keep_alive`). Process-wide; the worker runs one job at a
    time, and the lock keeps threads from interleaving a switch."""

    def __init__(self):
        self.current: tuple[str, str] | None = None
        self.lock = threading.Lock()
        self.switches = 0
        self.peak_bytes = 0

    def _ps(self, url: str) -> list[dict]:
        return httpx.get(f"{url}/api/ps", timeout=10).json().get("models", [])

    def _unload(self, url: str, model: str) -> None:
        httpx.post(f"{url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=30)

    def footprint_gb(self, url: str, model: str, ctx: int) -> float | None:
        """Weights on disk plus a KV-cache allowance (q8 cache, ~0.07 GB per 1k tokens for 7-9B models)."""
        try:
            tags = httpx.get(f"{url}/api/tags", timeout=10).json().get("models", [])
        except httpx.HTTPError:
            return None
        size = next((m["size"] for m in tags if m["name"] == model), None)
        return None if size is None else size / 1e9 * 1.05 + ctx / 1000 * 0.07

    def ensure(self, url: str, model: str, ctx: int) -> None:
        s = get_settings()
        with self.lock:
            if self.current == (url, model):
                return
            try:
                if s.model_single_resident:
                    others = [m["name"] for m in self._ps(url) if m["name"] != model]
                    for m in others:
                        log.info("unloading %s before loading %s", m, model)
                        self._unload(url, m)
                    deadline = time.monotonic() + 20
                    while others and time.monotonic() < deadline:
                        others = [m["name"] for m in self._ps(url) if m["name"] != model]
                        if others:
                            time.sleep(0.5)
                need = self.footprint_gb(url, model, ctx)
            except httpx.HTTPError as e:
                raise ModelError(f"Ollama is not reachable: {e}") from e
            if need is not None and need > s.model_memory_budget_gb:
                raise ModelTooLarge(f"{model} needs about {need:.1f} GB with a {ctx}-token context; the memory budget "
                                    f"is {s.model_memory_budget_gb:.1f} GB (CA_MODEL_MEMORY_BUDGET_GB)")
            self.current = (url, model)
            self.switches += 1

    def observe(self, url: str) -> None:
        try:
            self.peak_bytes = max([self.peak_bytes] + [m.get("size", 0) for m in self._ps(url)])
        except httpx.HTTPError:
            pass

    def release(self, url: str | None = None) -> None:
        """Unload every resident model (end of a job): the memory goes back to the rest of the machine."""
        url = (url or get_settings().ollama_url).rstrip("/")
        with self.lock:
            try:
                for m in self._ps(url):
                    self._unload(url, m["name"])
            except httpx.HTTPError:
                pass
            self.current = None


RESIDENCY = Residency()


def release_models() -> None:
    if get_settings().model_provider == "ollama":
        RESIDENCY.release()


def _thinking_family(model: str) -> bool:
    # Hybrid-reasoning models: asked to answer directly (reasoning tokens would multiply latency). Models outside
    # these families reject the `think` field, so it is sent only to them.
    return model.startswith(("qwen3", "gemma4"))


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, url: str, model: str, timeout: int, context_tokens: int = 8192):
        self.url, self.model, self.timeout, self.ctx = url.rstrip("/"), model, timeout, context_tokens

    def complete(self, system, prompt, max_tokens, temperature, schema=None):
        # Refuse rather than let Ollama silently drop the start of the prompt (the sources, in a blog brief).
        estimate = estimate_tokens(system + prompt) + max_tokens
        if estimate > self.ctx:
            raise PromptTooLong(f"Prompt (~{estimate} tokens with the answer) exceeds the {self.ctx}-token context "
                                f"window; shorten the input instead of letting the model drop part of it")
        body = {"model": self.model, "stream": False, "keep_alive": get_settings().model_keep_alive,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "options": {"num_predict": max_tokens, "temperature": temperature, "num_ctx": self.ctx}}
        if schema is not None:
            body["format"] = schema
        if _thinking_family(self.model):
            body["think"] = False
        RESIDENCY.ensure(self.url, self.model, self.ctx)
        for attempt in (1, 2):
            try:
                r = httpx.post(f"{self.url}/api/chat", timeout=self.timeout, json=body)
                r.raise_for_status()
                break
            except httpx.TransportError as e:  # dropped connection or timeout: one retry, then the job's retry
                if attempt == 2:
                    raise ModelError(f"Ollama call failed: {e}") from e
                time.sleep(3)
            except httpx.HTTPError as e:
                raise ModelError(f"Ollama call failed: {e}") from e
        d = r.json()
        load_ms = int(d.get("load_duration", 0) / 1e6)
        if load_ms > 1000:
            RESIDENCY.observe(self.url)
        return Completion(d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0),
                          self.model, self.name, truncated=d.get("done_reason") == "length", load_ms=load_ms)


class FakeProvider(Provider):
    """Deterministic, offline. For tests and for running the portal without a model.
    `responder(system, prompt, schema)` may supply the answer text (tests script whole pipelines with it)."""
    name = "fake"

    def __init__(self, responder=None, model: str = "fake-1"):
        self.responder, self.model = responder, model

    def complete(self, system, prompt, max_tokens, temperature, schema=None):
        if self.responder is not None:
            text = self.responder(system, prompt, schema)
        else:
            text = "{}" if schema is not None else f"[fake model] {prompt[:200]}"
        return Completion(text, len(prompt.split()), len(text.split()), self.model, self.name)


def roles() -> dict[str, str]:
    s = get_settings()
    return json.loads(s.model_roles) if s.model_roles else {}


def model_for(task: str) -> str:
    """Per-task override (CA_MODEL_ROUTES) → the route's own model → its role's model (CA_MODEL_ROLES) →
    the environment default (CA_MODEL_NAME)."""
    s = get_settings()
    overrides = json.loads(s.model_routes) if s.model_routes else {}
    if task in overrides:
        return overrides[task]
    route = ROUTES.get(task, ROUTES["default"])
    return route.model or roles().get(route.role or "", "") or s.model_name


def is_hosted(model: str) -> bool:
    return model.startswith("claude-")


def get_provider(model: str | None = None) -> Provider:
    s = get_settings()
    model = model or s.model_name
    if s.model_provider == "fake":
        return FakeProvider()
    if is_hosted(model):
        raise ProviderDisabled(f"{model} is a hosted model. Hosted providers are not enabled: the paid benchmark "
                               f"and the production model choice wait until local evaluation is complete")
    if s.model_provider == "ollama":
        return OllamaProvider(s.ollama_url, model, s.model_timeout_seconds, s.model_context_tokens)
    raise ValueError(f"Unknown model provider {s.model_provider}")


def price(model: str) -> tuple[Decimal, Decimal]:
    """USD per million tokens. Local models are free; an unpriced hosted model cannot be called."""
    s = get_settings()
    if s.model_cost_in_per_mtok or s.model_cost_out_per_mtok:  # explicit override (tests, new models)
        return Decimal(str(s.model_cost_in_per_mtok)), Decimal(str(s.model_cost_out_per_mtok))
    if is_hosted(model):
        if model not in PRICES_USD_PER_MTOK:
            raise ProviderDisabled(f"No verified price for {model}; it cannot be metered, so it is not called")
        return PRICES_USD_PER_MTOK[model]
    return Decimal(0), Decimal(0)


def cost(model: str, tokens_in: int, tokens_out: int) -> Decimal:
    p_in, p_out = price(model)
    return (p_in * tokens_in + p_out * tokens_out) / Decimal(1_000_000)


def _month_start() -> datetime:
    n = utcnow()
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month_start() -> datetime:
    m = _month_start()
    return m.replace(year=m.year + 1, month=1) if m.month == 12 else m.replace(month=m.month + 1)


def month_spend(db: Session, module: str | None = None) -> Decimal:
    q = select(func.coalesce(func.sum(ModelUsage.cost_usd), 0)).where(ModelUsage.at >= _month_start())
    if module and module != TOTAL:
        q = q.where(ModelUsage.module == module)
    return Decimal(db.scalar(q))


def work_spend(db: Session, work_ref: str) -> Decimal:
    return Decimal(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd), 0))
                             .where(ModelUsage.work_ref == work_ref)))


def cap_for(db: Session, scope: str) -> tuple[Decimal, int] | None:
    row = db.get(SpendCap, scope)
    if row is not None:
        return Decimal(row.monthly_cap_usd), row.alert_at_pct
    if scope in DEFAULT_CAPS_USD:
        return DEFAULT_CAPS_USD[scope], 80
    return None


def _alert(db: Session, key: str, message: str, kind: str = "spend") -> None:
    # Own connection and commit: the alert must survive even when the caller's transaction rolls back.
    with engine().begin() as conn:
        conn.execute(insert(Alert).values(kind=kind, dedupe_key=key, message=message)
                     .on_conflict_do_nothing(index_elements=["dedupe_key"]))


def check_caps(db: Session, module: str, *, model: str | None = None, worst_case: Decimal = Decimal(0),
               work_ref: str | None = None) -> None:
    """Raise if this call, at its worst-case cost, could take spend past a ceiling; alert at the threshold."""
    month = _month_start().strftime("%Y-%m")
    paid = worst_case > 0 or any(price(model or get_settings().model_name))
    if paid and cap_for(db, module) is None:
        # A priced model with no cap would spend without limit: refuse until an admin sets the module's cap.
        _alert(db, f"nocap:{module}:{month}", f"The {module} module has no spend cap and the configured model "
                                              f"is paid. Model calls are refused until an admin sets a cap.")
        raise SpendCapReached(f"No spend cap set for the {module} module; paid model calls are refused")
    for scope in (module, TOTAL):
        c = cap_for(db, scope)
        if c is None:
            continue
        cap, alert_pct = c
        spent = month_spend(db, scope)
        label = "all modules" if scope == TOTAL else f"the {scope} module"
        if spent + worst_case > cap or spent >= cap:
            _alert(db, f"cap:{scope}:{month}", f"Monthly ceiling reached for {label}: ${spent:.4f} of "
                                               f"${cap:.2f}. Model calls are paused until next month.")
            raise SpendCapReached(f"Monthly ceiling reached for {label}")
        if spent >= cap * alert_pct / 100:
            _alert(db, f"warn:{scope}:{month}", f"{label.capitalize()} has used ${spent:.4f} of its "
                                                f"${cap:.2f} monthly ceiling ({alert_pct}% alert).")
    if work_ref and module == "blog":
        ceiling = Decimal(str(get_settings().article_cap_usd))
        spent = work_spend(db, work_ref)
        if spent + worst_case > ceiling:
            _alert(db, f"article:{work_ref}", f"Article {work_ref} reached its ${ceiling:.2f} ceiling "
                                              f"(${spent:.4f} spent). It needs a person to finish or drop it.")
            raise ArticleBudgetReached(f"Article ceiling of ${ceiling:.2f} reached for {work_ref}")


def generate(db: Session, module: str, prompt: str, *, system: str = "", task: str = "default",
             max_tokens: int | None = None, temperature: float | None = None, schema: dict | None = None,
             work_ref: str | None = None, provider: Provider | None = None,
             before_call: "Callable[[], None] | None" = None) -> Completion:
    """`before_call` runs after the spend checks and right before the model is asked: a long job passes its
    session's commit so that no database transaction stays open while the model works."""
    if module not in MODULES:
        raise ValueError(f"Unknown module {module}")
    route = ROUTES.get(task, ROUTES["default"])
    max_tokens = max_tokens or route.max_tokens
    temperature = route.temperature if temperature is None else temperature
    model = provider.model if provider is not None else model_for(task)
    p_in, p_out = price(model)
    worst = (p_in * estimate_tokens(system + prompt) + p_out * max_tokens) / Decimal(1_000_000)
    check_caps(db, module, model=model, worst_case=worst, work_ref=work_ref)
    provider = provider or get_provider(model)
    if before_call is not None:
        before_call()
    started = time.monotonic()
    try:
        out = provider.complete(system, prompt, max_tokens, temperature, schema)
        if schema is not None:
            try:
                out.data = json.loads(out.text)
            except ValueError as e:
                raise ModelError(f"Model did not return valid JSON: {out.text[:120]!r}") from e
    except ModelError as e:
        _meter(module=module, provider=provider.name, model=getattr(provider, "model", model), task=task,
               work_ref=work_ref, ok=False, error=str(e)[:1000], latency_ms=int((time.monotonic() - started) * 1000))
        raise
    _meter(module=module, provider=out.provider, model=out.model, task=task, work_ref=work_ref,
           tokens_in=out.tokens_in, tokens_out=out.tokens_out, cost_usd=cost(out.model, out.tokens_in, out.tokens_out),
           latency_ms=int((time.monotonic() - started) * 1000), ok=True)
    return out


def _meter(**row) -> None:
    """Record a call on its own connection: a call that happened is metered even if the caller's work later rolls
    back (otherwise a failed job would hide real spend from the caps)."""
    with engine().begin() as conn:
        conn.execute(insert(ModelUsage).values(**row))
