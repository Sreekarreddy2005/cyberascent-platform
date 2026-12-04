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
    model_timeout_seconds: int = 120
    # Cost per 1,000 tokens in INR, used for metering and caps. Local models cost 0.
    model_cost_in_per_1k: float = 0.0
    model_cost_out_per_1k: float = 0.0

    # Google (read-only service account)
    google_key_file: str = "secrets/google-service-account.json"
    gsc_site: str = "sc-domain:cyberascent.com"
    ga4_property: str = "535352480"

    # Jobs
    worker_poll_seconds: float = 2.0
    job_lease_seconds: int = 300

    timezone: str = "Asia/Kolkata"


@lru_cache
def get_settings() -> Settings:
    return Settings()
