"""Application configuration, loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    log_level: str = "INFO"

    # Required: fail fast at startup when missing.
    database_url: str = Field(..., description="SQLAlchemy database URL")
    secret_key: str = Field(..., min_length=16)

    session_cookie_name: str = "ala_session"
    session_ttl_days: int = 30
    cookie_secure: bool = False
    cookie_samesite: str = "lax"

    frontend_base_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173"
    # Regex for origins whose host changes per deploy (Vercel preview/production URLs).
    cors_origin_regex: str = ""
    # Optional: serve the built SPA from this directory (single-origin demo/self-host).
    serve_frontend_dir: str = ""

    password_reset_ttl_minutes: int = 30

    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_plan_model: str = "deepseek-chat"
    llm_reco_model: str = "deepseek-chat"
    llm_chat_model: str = "deepseek-chat"
    llm_timeout_seconds: float = 30.0
    # How many previous messages are replayed to the model as conversation context.
    chat_history_limit: int = 20
    # Hard cap on stored chat messages per user; oldest are trimmed beyond this.
    chat_message_cap: int = 200

    email_provider: str = "console"  # console | resend | brevo
    resend_api_key: str = ""
    brevo_api_key: str = ""
    email_from: str = "no-reply@example.com"

    rate_limit_default: str = "120/minute"
    rate_limit_auth: str = "10/minute"
    rate_limit_chat: str = "20/minute"

    enable_scheduler: bool = False
    # Daily time (UTC, "HH:MM") for the nightly recommendation pre-generation job.
    nightly_at_utc: str = "16:10"
    # How often the reminder job checks for users whose reminder time has passed.
    reminder_poll_seconds: int = 300

    sentry_dsn: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def cors_origin_regex_or_none(self) -> str | None:
        """Optional regex for origins that change per deploy (e.g. Vercel preview URLs)."""
        return self.cors_origin_regex or None

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
