"""
All tunable values in one place, loaded from environment variables / .env
via pydantic-settings. Every default here is sane, so the app runs with no
.env at all (missing credentials retain local analysis; mock explicitly disables AI).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    # --- LLM provider ---
    llm_provider: Literal["gemini", "groq", "mock"] = "groq"
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    groq_fallback_enabled: bool = False
    gemini_fallback_enabled: bool = True
    gemini_max_output_tokens: int = Field(default=2048, ge=256, le=4096)
    gemini_request_timeout_seconds: float = Field(default=25, gt=0, le=60)
    # Free-tier model names change every few months on both providers. If you
    # get a "model not found" error, check https://ai.google.dev/gemini-api/docs/pricing
    # and https://console.groq.com/docs/models and update these.
    gemini_model: str = "gemini-3-flash-preview"
    groq_model: str = "openai/gpt-oss-20b"
    groq_max_completion_tokens: int = Field(default=2048, ge=256, le=8192)
    groq_reasoning_effort: Literal["low", "medium", "high"] = "low"

    # Retry with exponential backoff on transient LLM errors (app/llm_client.py)
    llm_max_retries: int = 1
    llm_retry_min_wait_seconds: float = 1.0
    llm_retry_max_wait_seconds: float = 20.0
    llm_rate_limit_max_wait_seconds: float = Field(default=75, gt=0, le=180)
    llm_request_timeout_seconds: float = Field(default=12, gt=0, le=120)
    max_llm_calls: int = Field(default=3, ge=1, le=100)

    critic_enabled: bool = True
    critic_provider: Literal["gemini", "groq", "mock"] | None = None
    critic_model: str | None = None
    max_critic_rounds: int = Field(default=1, ge=0, le=2)

    # Agent loop budgets (app/agent_engine.py)
    max_iterations: int = Field(default=3, ge=1, le=30)
    max_tool_calls: int = Field(default=2, ge=1, le=30)
    max_tool_errors: int = Field(default=3, ge=1, le=10)
    investigation_timeout_seconds: int = 60

    # Cap on rows the run_sql tool returns (app/tools.py)
    max_sql_result_rows: int = Field(default=100, ge=1, le=500)
    tool_timeout_seconds: float = Field(default=10, gt=0, le=30)
    max_tool_output_bytes: int = Field(default=24000, ge=256, le=100000)
    max_python_rows: int = Field(default=5000, ge=1, le=10000)
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1)
    max_datasets_per_upload: int = Field(default=4, ge=1, le=8)
    max_stored_datasets: int = Field(default=20, ge=1, le=100)
    max_history_records: int = Field(default=50, ge=1, le=200)
    allowed_origins: list[str] = Field(default_factory=list)
    # Optional shared demo password, entered by the user in the UI; never embedded in JS.
    app_access_token: str | None = None

    # Storage
    database_url: str = "sqlite:///./data/tracelens.db"
    upload_dir: Path = Path("data/uploads")
    plot_dir: Path = Path("data/plots")
    duckdb_path: str = "data/warehouse.duckdb"
    trace_dir: Path = Path("data/traces")
    sandbox_dir: Path = Path("data/sandbox")
    cache_dir: Path = Path("data/cache")
    cache_enabled: bool = True

    @field_validator("critic_provider", "critic_model", "gemini_api_key", "groq_api_key", "app_access_token", mode="before")
    @classmethod
    def empty_means_unset(cls, value):
        return value.strip() or None if isinstance(value, str) else value

    def ensure_directories(self) -> None:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.plot_dir.mkdir(parents=True, exist_ok=True)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.sandbox_dir.mkdir(parents=True, exist_ok=True)
        Path(self.duckdb_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
