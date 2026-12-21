"""Application settings, loaded from the environment (see .env.example)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mutation_api_token: str = ""
    require_mutation_auth: bool = False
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
    claude_usd_per_million_tokens_ceiling: float = 0.0

    # Model IDs are configurable rather than hardcoded (guide §09 "verify
    # availability at startup" / "do not hardcode a model that may be
    # retired") — override via env if a provider retires one of these.
    groq_primary_model: str = "openai/gpt-oss-20b"
    groq_secondary_model: str = "openai/gpt-oss-120b"
    gemini_model: str = "gemini-3.1-flash-lite"  # 2.5-flash(-lite) now returns 404 "no longer available to new users"
    claude_model: str = "claude-haiku-5-5"

    # Civilian conversations (ai/dialogue.py). One batched call covers several pairs, so the slot spacing and
    # daily cap below bound real spend independently of the decision budget in ai/budget.py.
    chat_enabled: bool = True
    chat_slot_seconds: float = 30.0
    chat_daily_cap: int = 24
    provider_daily_call_caps: dict[str, int] = {}
    provider_daily_token_caps: dict[str, int] = {}
    chat_max_pairs: int = 4
    chat_fallback: bool = True  # local, clearly-flagged fallback lines when no provider has budget

    # Model-chosen decisions (ai/decisions.py): help or ignore a hurt person, resist or commit a crime. Short slot
    # spacing because a dilemma expires after decision_ttl_ticks (2 ticks/s) and the engine then falls back to its rules.
    decision_enabled: bool = True
    decision_slot_seconds: float = 8.0
    decision_daily_cap: int = 48
    decision_max_batch: int = 6
    decision_ttl_ticks: int = 30
    # Free tiers are small: Groq measured 100 requests/day per model on this account (exhausted -> HTTP 429 until
    # the 24 h window rolls), so the free-form layers lean on Gemini and keep only a few Groq calls per category.
    free_form_cap_groq: int = 20
    free_form_cap_gemini: int = 200


settings = Settings()
