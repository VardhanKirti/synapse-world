"""Application settings, loaded from the environment (see .env.example)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://synapse:synapse@localhost:5432/synapse"
    tick_interval_seconds: float = 0.5  # 2 ticks/sec, per the guide
    snapshot_every_ticks: int = 100
    cors_origins: list[str] = ["http://localhost:5173"]

    # Automatic data retention (retention.py), run every time a snapshot is
    # taken. Tick-scoped, not wall-clock — see retention.py's module
    # docstring for why this never risks crash-recovery correctness.
    snapshot_retention_count: int = 3  # keep this many most-recent snapshots
    event_retention_ticks: int = 500  # routine events (gather/move/ate/...)
    notable_event_retention_ticks: int = 5000  # deaths/trades/directives/...
    memory_retention_ticks: int = 3000  # episodic only; semantic never pruned
    memory_importance_floor: int = 400  # below this *and* past the window above

    # AI gateway (Phase 3). Each provider stays disabled until its key is set;
    # Claude additionally stays disabled until a monthly cap above zero is set
    # (guide §09 "Claude ... Disabled by default until a dollar budget is
    # explicitly configured").
    groq_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    claude_monthly_usd_cap: float = 0.0

    # Model IDs are configurable rather than hardcoded (guide §09 "verify
    # availability at startup" / "do not hardcode a model that may be
    # retired") — override via env if a provider retires one of these.
    groq_primary_model: str = "openai/gpt-oss-20b"
    groq_secondary_model: str = "openai/gpt-oss-120b"
    gemini_model: str = "gemini-2.5-flash-lite"
    claude_model: str = "claude-haiku-5-5"


settings = Settings()
