"""Application settings and environment safety rules (DECISIONS D23).

The environment assertions are a hard guarantee: dev can never be wired to a real
Gmail connection, staging can never send outside an explicit allowlist, and prod
keeps sending disabled until the Phase-2 gate flips it deliberately.
"""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["dev", "staging", "prod"]
LlmMode = Literal["off", "free", "paid"]
ProviderKind = Literal["fake", "gmail"]
SheetsKind = Literal["fake", "google"]
LlmProviderName = Literal["gemini", "ollama", "openai", "anthropic"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTOMAIL_", env_file=".env", extra="ignore")

    env: Environment = "dev"
    auto_drain_jobs: bool = True
    database_url: str = "postgresql+asyncpg://automail:automail@localhost:5432/automail_dev"
    log_level: str = "INFO"
    llm_mode: LlmMode = "off"
    llm_daily_budget_usd: float = 2.0
    # LLM gateway (ADR-018): keys are all optional — `llm_mode='off'` is the default
    # and never reads them. `gemini` uses Google AI Studio's OpenAI-compatible
    # endpoint (free tier); `ollama` is fully offline.
    llm_provider: LlmProviderName = "gemini"
    gemini_api_key: str = ""
    gemini_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    ollama_url: str = "http://localhost:11434"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    sending_enabled: bool = False
    gmail_configured: bool = False
    provider_kind: ProviderKind = "fake"
    sheets_kind: SheetsKind = "fake"
    api_token: str = ""
    staging_allowlist: list[str] = []
    data_dir: str = "data"
    # Upload hardening (Phase 6 security pass, ARCH §22)
    max_upload_bytes: int = 5_242_880  # 5 MiB — a contact sheet, not a data lake
    max_import_rows: int = 5_000
    # Retention (DECISIONS O3/O4)
    retention_contact_days: int = 365  # O3: purge/redact non-engaged contacts
    retention_inbound_days: int = 90  # O4: redact raw inbound payloads
    backup_dir: str = "data/backups"
    backup_keep: int = 14

    @field_validator("staging_allowlist", mode="before")
    @classmethod
    def _split_allowlist(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    def assert_environment_rules(self) -> None:
        """Startup assertions — a violation means refuse to run, not warn."""
        if self.env == "dev" and self.gmail_configured:
            raise ValueError("dev environment must not have a real Gmail connection configured")
        if self.env == "dev" and self.provider_kind != "fake":
            raise ValueError("dev environment must use provider_kind='fake'")
        if self.env == "dev" and self.sheets_kind != "fake":
            raise ValueError("dev environment must use sheets_kind='fake'")
        if self.env != "dev" and not self.api_token:
            raise ValueError("staging/prod require AUTOMAIL_API_TOKEN")
        if self.env == "staging" and not self.staging_allowlist:
            raise ValueError(
                "staging requires AUTOMAIL_STAGING_ALLOWLIST (comma-separated test inboxes)"
            )
        if self.env == "prod" and self.sending_enabled and not self.gmail_configured:
            raise ValueError("prod sending requires a configured Gmail connection")


@lru_cache
def get_settings() -> Settings:
    return Settings()
