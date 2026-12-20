"""Application settings, loaded from the environment (see .env.example)."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://synapse:synapse@localhost:5432/synapse"
    tick_interval_seconds: float = 0.5  # 2 ticks/sec, per the guide
    snapshot_every_ticks: int = 100
    cors_origins: list[str] = ["http://localhost:5173"]


settings = Settings()
