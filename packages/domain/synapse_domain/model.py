"""World state model.

All quantities are integers so that a run is bit-for-bit reproducible
(no floating point accumulation differences between machines).
Needs, health, energy and settlement integrity use a 0..1000 scale.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from .rng import Rng

SCALE = 1000


class Terrain(IntEnum):
    WATER = 0
    GRASS = 1
    FOREST = 2
    ROCK = 3
    FERTILE = 4


WALKABLE = frozenset({Terrain.GRASS, Terrain.FOREST, Terrain.FERTILE})
MOVE_COST = {Terrain.GRASS: 1, Terrain.FERTILE: 1, Terrain.FOREST: 2}


class Resource(StrEnum):
    FOOD = "food"
    WATER = "water"
    WOOD = "wood"


RESOURCES: tuple[Resource, ...] = (Resource.FOOD, Resource.WATER, Resource.WOOD)
RESOURCE_TERRAIN = {
    Resource.FOOD: Terrain.FERTILE,
    Resource.WATER: Terrain.WATER,
    Resource.WOOD: Terrain.FOREST,
}
TERRAIN_RESOURCE = {t: r for r, t in RESOURCE_TERRAIN.items()}
# Fixed valuation used for wealth / inequality metrics (not market prices).
BASE_VALUE = {Resource.FOOD: 5, Resource.WATER: 3, Resource.WOOD: 4}


class Role(StrEnum):
    GATHERER = "gatherer"
    BUILDER = "builder"
    TRADER = "trader"
    SCOUT = "scout"
    MEDIATOR = "mediator"
    STEWARD = "steward"


class Action(StrEnum):
    EAT = "eat"
    DRINK = "drink"
    REST = "rest"
    GATHER = "gather"
    SELL = "sell"
    BUY = "buy"
    WITHDRAW = "withdraw"
    REPAIR = "repair"
    EXPLORE = "explore"


@dataclass(slots=True)
class TileMap:
    width: int
    height: int
    terrain: list[int]
    stock: list[int]
    capacity: list[int]
    version: int = 0

    def idx(self, x: int, y: int) -> int:
        return y * self.width + x

    def xy(self, idx: int) -> tuple[int, int]:
        return idx % self.width, idx // self.width

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def walkable(self, idx: int) -> bool:
        return self.terrain[idx] in WALKABLE

    def resource_at(self, idx: int) -> Resource | None:
        return TERRAIN_RESOURCE.get(Terrain(self.terrain[idx]))

    def neighbours(self, idx: int) -> list[int]:
        """4-neighbourhood in fixed N, E, S, W order (determinism)."""
        x, y = idx % self.width, idx // self.width
        out = []
        if y > 0:
            out.append(idx - self.width)
        if x < self.width - 1:
            out.append(idx + 1)
        if y < self.height - 1:
            out.append(idx + self.width)
        if x > 0:
            out.append(idx - 1)
        return out

    def access_tiles(self, idx: int) -> list[int]:
        """Tiles a citizen can stand on to harvest ``idx``."""
        if self.walkable(idx):
            return [idx]
        return [n for n in self.neighbours(idx) if self.walkable(n)]


@dataclass(slots=True)
class Traits:
    """Personality modifies utility weights, never physical rules (0..100)."""

    diligence: int
    caution: int
    sociability: int
    thrift: int


@dataclass(slots=True)
class Plan:
    action: Action
    purpose: str
    score: int
    destination: int  # tile the citizen must stand on
    path: list[int] = field(default_factory=list)
    resource: Resource | None = None
    resource_tile: int | None = None
    settlement_id: int | None = None
    quantity: int = 0
    work_left: int = 0
    progress: int = 0
    then: "Plan | None" = None


@dataclass(slots=True)
class DecisionRecord:
    """Explanation of the most recent decision (inspector). ``reason`` is
    only populated when ``source == "ai"`` — the provider's own
    ``reason_summary``, carried through as explanation, not proof of actual
    reasoning (guide §07 "Acceptance")."""

    tick: int
    source: str  # "rule", "ai", "random" ...; "cached"/"replayed" later
    action: str
    purpose: str
    score: int
    alternatives: list[tuple[str, int]]
    reason: str = ""


@dataclass(slots=True)
class Directive:
    """A validated AI proposal queued for one citizen (consumed next decision).

    Treated as untrusted input until applied: the planner rechecks whether
    the requested action is still legal before acting on it, and the
    directive is consumed (cleared) whether or not it could be realized.
    """

    action: Action
    resource: Resource | None
    target_id: int | None
    quantity: int
    reason_summary: str
    evidence_ids: list[str]
    expires_tick: int


@dataclass(slots=True)
class Offer:
    """A pending citizen-to-citizen barter proposal (guide §06 "Negotiation
    protocol"). Stored only on the current recipient (``to_id``); accepting,
    rejecting or countering it is a one-shot, atomic transition — never a
    partial trade."""

    from_id: int
    to_id: int
    give: Resource
    give_qty: int
    want: Resource
    want_qty: int
    counter_count: int
    expires_tick: int


@dataclass(slots=True)
class Citizen:
    id: int
    name: str
    role: Role
    traits: Traits
    home: int
    pos: int
    health: int = SCALE
    hunger: int = 0
    thirst: int = 0
    energy: int = SCALE
    credits: int = 0
    alive: bool = True
    inventory: dict[Resource, int] = field(
        default_factory=lambda: {r: 0 for r in RESOURCES}
    )
    plan: Plan | None = None
    decision: DecisionRecord | None = None
    failures: int = 0  # consecutive failed plans (novelty trigger later)
    directive: Directive | None = None
    pending_offer: Offer | None = None

    def carried(self) -> int:
        return sum(self.inventory[r] for r in RESOURCES)


@dataclass(slots=True)
class Settlement:
    id: int
    name: str
    pos: int
    storage: dict[Resource, int]
    prices: dict[Resource, int]
    treasury: int
    integrity: int = SCALE
    policy: dict[str, int] = field(default_factory=dict)
    known: set[int] = field(default_factory=set)  # discovered resource tiles


@dataclass(slots=True)
class Environment:
    regen: dict[Resource, int]  # units added per resource tile each period
    regen_period: int = 20
    hunger_rate: int = 3
    thirst_rate: int = 5
    trade_friction_pct: int = 20
    inventory_capacity: int = 20


@dataclass(slots=True)
class WorldState:
    seed: int
    scenario_id: str
    tick: int
    version: int
    map: TileMap
    citizens: list[Citizen]
    settlements: list[Settlement]
    env: Environment
    rng: Rng
    next_seq: int = 1
    # Conservation ledger: produced = regenerated or injected; consumed = eaten,
    # drunk, used for repairs, spoiled or removed by interventions.
    produced: dict[Resource, int] = field(default_factory=lambda: {r: 0 for r in RESOURCES})
    consumed: dict[Resource, int] = field(default_factory=lambda: {r: 0 for r in RESOURCES})
    initial_totals: dict[Resource, int] = field(default_factory=lambda: {r: 0 for r in RESOURCES})
    initial_credits: int = 0
    scheduled: list[dict] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=dict)

    def settlement(self, sid: int) -> Settlement:
        return self.settlements[sid]

    def bump(self, key: str, by: int = 1) -> None:
        self.counters[key] = self.counters.get(key, 0) + by
