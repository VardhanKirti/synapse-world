"""Metric definitions (see ARCHITECTURE.md, "Metric definitions")."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from fractions import Fraction

from .model import BASE_VALUE, RESOURCES, SCALE, Resource, WorldState


def resource_totals(state: WorldState) -> dict[Resource, int]:
    totals = {r: 0 for r in RESOURCES}
    stock = state.map.stock
    for i, t in enumerate(state.map.terrain):
        r = state.map.resource_at(i)
        if r is not None:
            totals[r] += stock[i]
    for s in state.settlements:
        for r in RESOURCES:
            totals[r] += s.storage[r]
    for c in state.citizens:
        for r in RESOURCES:
            totals[r] += c.inventory[r]
    return totals


def total_credits(state: WorldState) -> int:
    return sum(c.credits + c.savings for c in state.citizens) + sum(s.treasury for s in state.settlements)


def wealth(state: WorldState, citizen) -> int:  # noqa: ANN001
    """Wealth unit = credits + inventory valued at fixed BASE_VALUE."""
    return citizen.credits + citizen.savings + sum(citizen.inventory[r] * BASE_VALUE[r] for r in RESOURCES)


def gini(values: list[int]) -> Fraction | None:
    """Gini coefficient of non-negative values; None for empty/all-zero input."""
    if not values or sum(values) == 0:
        return None
    if min(values) < 0:
        raise ValueError("gini requires non-negative values")
    ordered = sorted(values)
    n = len(ordered)
    weighted = sum((i + 1) * v for i, v in enumerate(ordered))
    return Fraction(2 * weighted, n * sum(ordered)) - Fraction(n + 1, n)


@dataclass(frozen=True, slots=True)
class MetricSample:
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

    def to_dict(self) -> dict:
        return asdict(self)


def sample(state: WorldState) -> MetricSample:
    alive = [c for c in state.citizens if c.alive]
    totals = resource_totals(state)
    g = gini([wealth(state, c) for c in alive])
    pop = len(state.citizens)
    return MetricSample(
        tick=state.tick,
        alive=len(alive),
        population=pop,
        survival_pct=round(100 * len(alive) / pop, 2) if pop else 0.0,
        avg_health_pct=round(100 * sum(c.health for c in alive) / (len(alive) * SCALE), 2) if alive else 0.0,
        food_total=totals[Resource.FOOD],
        water_total=totals[Resource.WATER],
        wood_total=totals[Resource.WOOD],
        storage_food=sum(s.storage[Resource.FOOD] for s in state.settlements),
        storage_water=sum(s.storage[Resource.WATER] for s in state.settlements),
        gini=None if g is None else round(float(g), 4),
        avg_integrity_pct=round(
            100 * sum(s.integrity for s in state.settlements) / (len(state.settlements) * SCALE), 2
        ),
    )
