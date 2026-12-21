"""Pydantic request/response models for the public API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class CreateWorldRequest(BaseModel):
    scenario_id: str = "baseline"
    seed: int | None = None
    population: int | None = Field(default=None, ge=1, le=500)
    ai_mode: Literal["rule", "hybrid"] = "hybrid"
    memory_enabled: bool = True


class WorldSummary(BaseModel):
    id: uuid.UUID
    scenario_id: str
    seed: int
    status: str
    tick: int
    version: int
    created_at: datetime
    speed: int = 1
    ai_mode: str = "hybrid"
    memory_enabled: bool = True


class SubmitCommandRequest(BaseModel):
    kind: str
    params: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str


class CommandAccepted(BaseModel):
    command_id: uuid.UUID
    status: str  # "queued", or "duplicate" if idempotency_key was already seen


class EventOut(BaseModel):
    seq: int
    tick: int
    kind: str
    payload: dict[str, Any]


class CitizenOut(BaseModel):
    id: int
    tick: int
    state: dict[str, Any]


class MetricsOut(BaseModel):
    tick: int
    alive: int
    population: int
    survival_pct: float
    avg_health_pct: float
    food_total: int
    water_total: int
    wood_total: int
    storage_food: int
    storage_water: int
    gini: float | None
    avg_integrity_pct: float


class BudgetProviderStatus(BaseModel):
    provider: str
    attempts_today: int
    daily_cap: int
    reserved_tokens_today: int = 0
    daily_token_cap: int = 0
    enabled: bool


class BudgetOut(BaseModel):
    """Placeholder until Phase 3 wires real provider accounting.

    Shape is fixed now so the UI's budget indicator (guide §13) can be built
    against a stable contract before the AI gateway exists.
    """

    providers: list[BudgetProviderStatus]
