"""Versioned scenario configuration and built-in presets."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

SCENARIO_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class ScheduledCommand:
    tick: int
    kind: str
    params: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ScenarioConfig:
    id: str
    name: str
    goal: str
    seed: int = 42
    population: int = 12
    width: int = 96
    height: int = 96
    regen_food: int = 8  # world-level units per regen period
    regen_water: int = 10
    regen_wood: int = 6
    regen_period: int = 20
    trade_friction_pct: int = 20
    resource_density: int = 100  # percent multiplier on tile capacities
    scheduled: tuple[ScheduledCommand, ...] = field(default_factory=tuple)
    schema_version: int = SCENARIO_SCHEMA_VERSION

    def with_overrides(self, **changes: Any) -> "ScenarioConfig":
        data = asdict(self)
        data.update(changes)
        data["scheduled"] = tuple(
            s if isinstance(s, ScheduledCommand) else ScheduledCommand(**s)
            for s in data["scheduled"]
        )
        return ScenarioConfig(**data)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["scheduled"] = [asdict(s) for s in self.scheduled]
        return data


PRESETS: dict[str, ScenarioConfig] = {
    "baseline": ScenarioConfig(
        id="baseline",
        name="Baseline",
        goal="Two settlements of twelve citizens living with ordinary resource regeneration.",
    ),
    "water_crisis": ScenarioConfig(
        id="water_crisis",
        name="Water crisis",
        goal="Water regeneration drops by 60% at tick 100. Watch how settlements ration and trade.",
        scheduled=(
            ScheduledCommand(100, "set_regeneration", {"resource": "water", "amount": 4}),
        ),
    ),
    "trade_boom": ScenarioConfig(
        id="trade_boom",
        name="Trade boom",
        goal="A rich food deposit appears and market friction falls. Watch traders move goods.",
        scheduled=(
            ScheduledCommand(50, "set_trade_friction", {"pct": 5}),
            ScheduledCommand(
                50,
                "spawn_deposit",
                {"resource": "food", "x": 32, "y": 26, "radius": 3, "amount": 20},
            ),
        ),
    ),
    # "trust_breakdown" needs the trust graph and negotiation protocol (phase 4).
}
