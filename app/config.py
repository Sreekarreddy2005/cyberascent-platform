"""Settings, read from environment variables (or `.env`, which is never committed)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CA_", extra="ignore")

    env: str = "local"  # local | staging | production
    database_url: str = "postgresql+psycopg://ca:ca@localhost:5433/ca_platform"

    # Sessions
    session_hours: int = 12
    cookie_secure: bool = False  # True on staging/production (HTTPS)
    login_max_failures: int = 5
    login_lock_minutes: int = 15

    # Model gateway
    model_provider: str = "ollama"  # ollama | fake
    ollama_url: str = "http://localhost:11434"
    model_name: str = "qwen2.5:latest"
    model_timeout_seconds: int = 300  # per call; a 1,200-token brief on a throttled laptop takes ~150 s
    # Context window requested from Ollama. Without it Ollama uses a small default and silently drops the
    # start of longer prompts (measured 8 Dec 2026: a ~14k-token prompt was cut to ~2k tokens, no error).
    model_context_tokens: int = 8192
    # Per-task model choice, JSON: {"blog.section": "qwen3:8b"}. Wins over the role assignment below.
    model_routes: str = ""
    # Model per role (gateway.ROLE_OF_TASK maps tasks to roles), JSON. Configuration, never business logic:
    # production can point any role at another local, self-hosted or (once approved) hosted model.
    model_roles: str = ('{"planner": "qwen3.5:9b", "writer": "qwen3.5:9b", "verifier": "ministral-3:8b", '
                        '"structured": "ministral-3:8b"}')
    # Local model lifecycle (Ollama): one model resident at a time; kept warm between consecutive calls.
    model_keep_alive: str = "5m"
    model_memory_budget_gb: float = 9.0  # refuse to load a model whose estimated footprint is larger
    model_single_resident: bool = True
    # Editorial pass by the writer role after drafting (kept only when it keeps facts and citations).
    blog_edit_pass: bool = True
    # "single": one focused request per article with an editorial template (routine marketing posts, default).
    # "sections": the section-by-section path with a planner brief (long, complex guides).
    blog_generation_mode: str = "single"
    # Weekly planning: the worker queues the next week's plan on this ET weekday/hour (Thu 10:00 = topics ready
    # for the Friday batch review), and a light mid-week trend check (Tue 10:00). Off unless enabled.
    blog_autoplan: bool = False
    blog_plan_day: str = "Thu 10:00"
    blog_trend_check_day: str = "Tue 10:00"
    blog_review_day: str = "Wed 10:00"  # weekly review of published posts, lessons and revisions
    # Price override in USD per million tokens (input, output). 0 = use the gateway's verified price list;
    # local models are free.
    model_cost_in_per_mtok: float = 0.0
    model_cost_out_per_mtok: float = 0.0
    # Ceiling per article over all its model calls, USD. A maximum, not a target (approved 8 Dec 2026).
    article_cap_usd: float = 0.50

    # Google (read-only service account)
    google_key_file: str = "secrets/google-service-account.json"
    gsc_site: str = "sc-domain:cyberascent.com"
    ga4_property: str = "535352480"

    # Jobs
    worker_poll_seconds: float = 2.0
    job_lease_seconds: int = 300

    timezone: str = "Asia/Kolkata"  # portal display time (the team)

    # --- security ---
    totp_key_file: str = "secrets/totp-keys.json"  # AES-256-GCM keys for 2FA secrets at rest
    login_ip_max_failures: int = 20  # failed sign-in steps per address before it is throttled
    login_ip_window_minutes: int = 15

    # --- website publishing (CA-AIMA-SPEC-001). Local test bench by default; never the live site unless
    # env is production AND allow_live_publish is set, both after written approval. ---
    website_api_url: str = "http://127.0.0.1:8080"
    website_key_file: str = "secrets/website-api.json"
    # Where the reviewer's browser reaches the same site (preview links point here; local test bench by default).
    website_preview_base: str = "http://localhost:8080"
    allow_live_publish: bool = False
    live_host: str = "https://www.cyberascent.com/"

    # --- blog agent ---
    audience_timezone: str = "America/New_York"  # US market: slots are set in US Eastern time
    blog_slots: str = "Tue 09:00,Wed 09:00,Thu 09:00"
    blog_min_gap_hours: int = 48
    blog_posts_per_week: int = 1  # default; the portal setting overrides it
    # Missed window (worker down at the slot): publish late only within these limits, else hold for a new slot.
    evergreen_grace_hours: int = 12
    timely_grace_hours: int = 3
    media_dir: str = "data/media"

    # --- research sources (optional keys come from .env, never from code) ---
    research_user_agent: str = "content-research-client/0.1"
    research_contact_email: str = ""  # required by USAJOBS and requested by Wikimedia; set by the operator
    stackexchange_key: str = ""
    bls_api_key: str = ""
    bing_webmaster_api_key: str = ""
    usajobs_api_key: str = ""
    onet_api_key: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
