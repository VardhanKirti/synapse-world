"""User interventions as validated, ordered commands.

Commands are the *only* way anything outside the engine changes the world.
Every command is validated against the current state; invalid ones are
rejected with a reason and recorded as an event, never partially applied.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .events import EventSink
from .model import RESOURCE_TERRAIN, RESOURCES, Resource, Terrain, WorldState


class CommandRejected(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Command:
    seq: int
    kind: str
    params: dict[str, Any] = field(default_factory=dict)


def _int(params: dict, key: str, lo: int, hi: int) -> int:
    value = params.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise CommandRejected(f"{key} must be an integer")
    if not lo <= value <= hi:
        raise CommandRejected(f"{key} must be within [{lo}, {hi}]")
    return value


def _resource(params: dict) -> Resource:
    try:
        return Resource(params.get("resource"))
    except ValueError as exc:
        raise CommandRejected("resource must be one of food, water, wood") from exc


def _settlement(state: WorldState, params: dict) -> int:
    return _int(params, "settlement_id", 0, len(state.settlements) - 1)


def _only(params: dict, allowed: set[str]) -> None:
    unknown = set(params) - allowed
    if unknown:
        raise CommandRejected(f"unknown parameters: {sorted(unknown)}")


def _set_regeneration(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"resource", "amount"})
    r = _resource(p)
    amount = _int(p, "amount", 0, 50)
    before = state.env.regen[r]
    state.env.regen[r] = amount
    sink.emit("regeneration_changed", resource=r.value, before=before, after=amount)


def _set_trade_friction(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"pct"})
    pct = _int(p, "pct", 0, 100)
    before = state.env.trade_friction_pct
    state.env.trade_friction_pct = pct
    sink.emit("trade_friction_changed", before=before, after=pct)


def _spawn_deposit(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"resource", "x", "y", "radius", "amount"})
    r = _resource(p)
    tiles = state.map
    x = _int(p, "x", 0, tiles.width - 1)
    y = _int(p, "y", 0, tiles.height - 1)
    radius = _int(p, "radius", 0, 4)
    amount = _int(p, "amount", 1, 500)
    occupied = {c.pos for c in state.citizens}
    settlement_tiles = {s.pos for s in state.settlements}
    target_terrain = RESOURCE_TERRAIN[r]
    affected = []
    for yy in range(max(0, y - radius), min(tiles.height, y + radius + 1)):
        for xx in range(max(0, x - radius), min(tiles.width, x + radius + 1)):
            i = tiles.idx(xx, yy)
            t = Terrain(tiles.terrain[i])
            if t == target_terrain and tiles.capacity[i] > 0:
                affected.append(i)
            elif (
                r is not Resource.WATER  # water would change walkability under citizens
                and t in (Terrain.GRASS, Terrain.FERTILE, Terrain.FOREST)
                and i not in settlement_tiles
                and i not in occupied
            ):
                old = tiles.resource_at(i)
                if old is not None and tiles.stock[i]:
                    state.consumed[old] += tiles.stock[i]  # converted terrain loses its stock
                tiles.terrain[i] = int(target_terrain)
                tiles.stock[i] = 0
                tiles.capacity[i] = 0
                affected.append(i)
    if not affected:
        raise CommandRejected("no tiles in the area can hold this resource")
    tiles.version += 1  # invalidates cached routes (terrain cost may change)
    added = 0
    for i in affected:
        tiles.capacity[i] = max(tiles.capacity[i], amount)
        gain = tiles.capacity[i] - tiles.stock[i]
        tiles.stock[i] += gain
        added += gain
    state.produced[r] += added
    sink.emit("deposit_spawned", resource=r.value, x=x, y=y, radius=radius, tiles=len(affected), added=added)


def _adjust_storage(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"settlement_id", "resource", "delta"})
    sid = _settlement(state, p)
    r = _resource(p)
    delta = _int(p, "delta", -500, 500)
    s = state.settlements[sid]
    applied = max(delta, -s.storage[r])
    s.storage[r] += applied
    if applied >= 0:
        state.produced[r] += applied
    else:
        state.consumed[r] += -applied
    sink.emit("storage_adjusted", settlement_id=sid, resource=r.value, requested=delta, applied=applied)


POLICY_BOUNDS = {"ration_limit": (0, 10), "ration_threshold": (300, 1000), "stockpile_target": (0, 500)}


def _set_policy(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"settlement_id", "key", "value"})
    sid = _settlement(state, p)
    key = p.get("key")
    if key not in POLICY_BOUNDS:
        raise CommandRejected(f"key must be one of {sorted(POLICY_BOUNDS)}")
    lo, hi = POLICY_BOUNDS[key]
    value = _int(p, "value", lo, hi)
    s = state.settlements[sid]
    before = s.policy[key]
    s.policy[key] = value
    sink.emit("policy_changed", settlement_id=sid, key=key, before=before, after=value)


HANDLERS: dict[str, Callable[[WorldState, dict, EventSink], None]] = {
    "set_regeneration": _set_regeneration,
    "set_trade_friction": _set_trade_friction,
    "spawn_deposit": _spawn_deposit,
    "adjust_storage": _adjust_storage,
    "set_policy": _set_policy,
}


def apply_command(state: WorldState, kind: str, params: dict, sink: EventSink, origin: str, seq: int | None) -> bool:
    handler = HANDLERS.get(kind)
    try:
        if handler is None:
            raise CommandRejected(f"unknown command kind {kind!r}")
        if not isinstance(params, dict):
            raise CommandRejected("params must be an object")
        handler(state, params, sink)
    except CommandRejected as exc:
        sink.emit("command_rejected", kind=str(kind), origin=origin, command_seq=seq, reason=str(exc))
        return False
    sink.emit("command_applied", kind=kind, origin=origin, command_seq=seq)
    return True


__all__ = ["Command", "CommandRejected", "HANDLERS", "apply_command", "RESOURCES"]
