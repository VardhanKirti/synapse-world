"""User interventions as validated, ordered commands.

Commands are the *only* way anything outside the engine changes the world.
Every command is validated against the current state; invalid ones are
rejected with a reason and recorded as an event, never partially applied.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .events import EventSink
from .model import RESOURCE_TERRAIN, RESOURCES, Action, Directive, Offer, Resource, Terrain, WorldState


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
    return _resource_at(params, "resource")


def _resource_at(params: dict, key: str) -> Resource:
    try:
        return Resource(params.get(key))
    except ValueError as exc:
        raise CommandRejected(f"{key} must be one of food, water, wood") from exc


def _citizen_id(state: WorldState, params: dict, key: str) -> int:
    return _int(params, key, 0, len(state.citizens) - 1)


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


POLICY_BOUNDS = {
    "tax_pct": (0, 30),
    "relief_pct": (0, 25),"ration_limit": (0, 10), "ration_threshold": (300, 1000), "stockpile_target": (0, 500)}


def _set_policy(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"settlement_id", "key", "value"})
    sid = _settlement(state, p)
    key = p.get("key")
    if key not in POLICY_BOUNDS:
        raise CommandRejected(f"key must be one of {sorted(POLICY_BOUNDS)}")
    lo, hi = POLICY_BOUNDS[key]
    value = _int(p, "value", lo, hi)
    s = state.settlements[sid]
    before = s.policy.get(key, 0)
    s.policy[key] = value
    sink.emit("policy_changed", settlement_id=sid, key=key, before=before, after=value)


def _ai_directive(state: WorldState, p: dict, sink: EventSink) -> None:
    """Queue a validated AI proposal for one citizen's next decision.

    This is the only path by which AI-provider output can affect the world:
    it is validated exactly like any other command, and the planner
    rechecks legality again before acting on it (see policy.Planner).
    """
    _only(p, {
        "citizen_id", "action", "resource", "target_id", "quantity",
        "reason_summary", "evidence_ids", "expires_in",
    })
    cid = _int(p, "citizen_id", 0, len(state.citizens) - 1)
    c = state.citizens[cid]
    if not c.alive:
        raise CommandRejected("citizen is not alive")
    try:
        action = Action(p.get("action"))
    except ValueError as exc:
        raise CommandRejected("action must be one of the citizen action enum values") from exc
    resource = _resource(p) if p.get("resource") is not None else None
    target_id = _int(p, "target_id", 0, max(0, len(state.map.terrain) - 1)) if p.get("target_id") is not None else None
    quantity = _int(p, "quantity", 0, 20) if "quantity" in p else 0
    reason_summary = p.get("reason_summary", "")
    if not isinstance(reason_summary, str) or len(reason_summary) > 160:
        raise CommandRejected("reason_summary must be a string of at most 160 characters")
    evidence_ids = p.get("evidence_ids", [])
    if not isinstance(evidence_ids, list) or not all(isinstance(e, str) for e in evidence_ids):
        raise CommandRejected("evidence_ids must be a list of strings")
    expires_in = _int(p, "expires_in", 1, 20) if "expires_in" in p else 5
    c.directive = Directive(
        action=action, resource=resource, target_id=target_id, quantity=quantity,
        reason_summary=reason_summary, evidence_ids=list(evidence_ids),
        expires_tick=state.tick + expires_in,
    )
    sink.emit("directive_issued", citizen_id=cid, action=action.value, reason_summary=reason_summary)


MAX_COUNTEROFFERS = 2  # guide §06 "Limit to two counteroffers"


def _propose_trade(state: WorldState, p: dict, sink: EventSink) -> None:
    """Citizen-to-citizen barter offer (guide §06 "Negotiation protocol").
    Only ever one pending offer per recipient at a time — simple, and it's
    what keeps acceptance/rejection/counter unambiguous."""
    _only(p, {"from_id", "to_id", "give_resource", "give_qty", "want_resource", "want_qty", "expires_in"})
    from_id = _citizen_id(state, p, "from_id")
    to_id = _citizen_id(state, p, "to_id")
    if from_id == to_id:
        raise CommandRejected("a citizen cannot trade with themselves")
    proposer, recipient = state.citizens[from_id], state.citizens[to_id]
    if not proposer.alive or not recipient.alive:
        raise CommandRejected("both citizens must be alive")
    if recipient.pending_offer is not None:
        raise CommandRejected("recipient already has a pending offer")
    give = _resource_at(p, "give_resource")
    give_qty = _int(p, "give_qty", 1, state.env.inventory_capacity)
    want = _resource_at(p, "want_resource")
    want_qty = _int(p, "want_qty", 1, state.env.inventory_capacity)
    if proposer.inventory[give] < give_qty:
        raise CommandRejected("proposer does not have enough of the offered resource")
    expires_in = _int(p, "expires_in", 1, 20) if "expires_in" in p else 10
    recipient.pending_offer = Offer(
        from_id=from_id, to_id=to_id, give=give, give_qty=give_qty, want=want, want_qty=want_qty,
        counter_count=0, expires_tick=state.tick + expires_in,
    )
    sink.emit("trade_offered", from_id=from_id, to_id=to_id, give=give.value, give_qty=give_qty,
              want=want.value, want_qty=want_qty)


def _respond_trade(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {
        "citizen_id", "response",
        "counter_give_resource", "counter_give_qty", "counter_want_resource", "counter_want_qty",
    })
    cid = _citizen_id(state, p, "citizen_id")
    c = state.citizens[cid]
    offer = c.pending_offer
    if offer is None:
        raise CommandRejected("no pending offer for this citizen")
    if state.tick > offer.expires_tick:
        c.pending_offer = None
        raise CommandRejected("offer has expired")
    response = p.get("response")
    if response == "reject":
        c.pending_offer = None
        sink.emit("trade_rejected", from_id=offer.from_id, to_id=offer.to_id)
        return
    if response == "accept":
        proposer = state.citizens[offer.from_id]
        # Recheck preconditions: either side's inventory may have changed
        # since the offer was made (same pattern as ai_directive).
        if proposer.inventory[offer.give] < offer.give_qty or c.inventory[offer.want] < offer.want_qty:
            c.pending_offer = None
            raise CommandRejected("preconditions no longer hold; trade not applied")
        proposer.inventory[offer.give] -= offer.give_qty
        c.inventory[offer.give] += offer.give_qty
        c.inventory[offer.want] -= offer.want_qty
        proposer.inventory[offer.want] += offer.want_qty
        c.pending_offer = None
        sink.emit("trade_accepted", from_id=offer.from_id, to_id=offer.to_id,
                  give=offer.give.value, give_qty=offer.give_qty, want=offer.want.value, want_qty=offer.want_qty)
        return
    if response == "counter":
        if offer.counter_count >= MAX_COUNTEROFFERS:
            c.pending_offer = None
            raise CommandRejected("counteroffer limit reached")
        counter_give = _resource_at(p, "counter_give_resource")
        counter_give_qty = _int(p, "counter_give_qty", 1, state.env.inventory_capacity)
        counter_want = _resource_at(p, "counter_want_resource")
        counter_want_qty = _int(p, "counter_want_qty", 1, state.env.inventory_capacity)
        if c.inventory[counter_give] < counter_give_qty:
            c.pending_offer = None
            raise CommandRejected("counter-offerer does not have enough of the offered resource")
        if state.citizens[offer.from_id].pending_offer is not None:
            c.pending_offer = None
            raise CommandRejected("original proposer already has a different pending offer")
        state.citizens[offer.from_id].pending_offer = Offer(
            from_id=cid, to_id=offer.from_id, give=counter_give, give_qty=counter_give_qty,
            want=counter_want, want_qty=counter_want_qty,
            counter_count=offer.counter_count + 1, expires_tick=offer.expires_tick,
        )
        c.pending_offer = None
        sink.emit("trade_countered", from_id=cid, to_id=offer.from_id, counter_count=offer.counter_count + 1)
        return
    raise CommandRejected("response must be one of accept, reject, counter")


INTENT_KINDS = {"approach", "visit", "help", "ignore", "loot", "steal", "mug", "murder"}
CHAT_LOG_MAX = 300
INTENT_TTL = 72


def _set_intent(state: WorldState, c, intent: dict | None) -> None:  # noqa: ANN001
    """Validate and store a free-will proposal on a citizen. The engine still decides whether it is executed:
    crimes need real motive (life.crime_decision), helping needs a wounded victim in reach, and so on."""
    if intent is None:
        return
    if not isinstance(intent, dict) or intent.get("kind") not in INTENT_KINDS:
        raise CommandRejected("intent.kind must be one of " + ", ".join(sorted(INTENT_KINDS)))
    _only(intent, {"kind", "target", "place"})
    kind = intent["kind"]
    out: dict = {"kind": kind, "until": state.tick + INTENT_TTL}
    if kind == "visit":
        out["place"] = _int(intent, "place", 0, len(state.places) - 1)
    elif "target" in intent:
        out["target"] = _int(intent, "target", 0, len(state.citizens) - 1)
        if out["target"] == c.id:
            raise CommandRejected("intent cannot target oneself")
    elif kind in ("approach", "help", "ignore", "loot"):
        raise CommandRejected(f"intent {kind} needs a target")
    if c.intent is None or kind in ("help", "ignore", "loot"):
        c.intent = out


def _citizen_intent(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"citizen_id", "intent", "reason"})
    c = state.citizens[_int(p, "citizen_id", 0, len(state.citizens) - 1)]
    if not c.alive:
        raise CommandRejected("citizen is dead")
    reason = p.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 240:
        raise CommandRejected("reason must be a string of at most 240 characters")
    _set_intent(state, c, p.get("intent"))
    sink.emit("intent_set", citizen_id=c.id, kind=(p.get("intent") or {}).get("kind"), reason=reason)


def _chat_message(state: WorldState, p: dict, sink: EventSink) -> None:
    """One utterance between two citizens standing near each other. The text is free (it comes from the AI
    layer or a flagged local fallback); what it *does* is limited to validated structured fields."""
    _only(p, {"from_id", "to_id", "text", "sentiment", "topic", "intent", "source", "exchange", "thought"})
    a = state.citizens[_int(p, "from_id", 0, len(state.citizens) - 1)]
    b = state.citizens[_int(p, "to_id", 0, len(state.citizens) - 1)]
    text = p.get("text")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 280:
        raise CommandRejected("text must be 1-280 characters")
    if a.id == b.id or not a.alive or not b.alive:
        raise CommandRejected("both speakers must be alive and distinct")
    w = state.map.width
    if abs(a.pos % w - b.pos % w) + abs(a.pos // w - b.pos // w) > 6:
        raise CommandRejected("speakers are not near each other")
    sentiment = _int(p, "sentiment", -2, 2)
    topic = p.get("topic", "")
    if not isinstance(topic, str) or len(topic) > 32:
        raise CommandRejected("topic must be a short string")
    source = p.get("source", "llm")
    if source not in ("llm", "fallback"):
        raise CommandRejected("source must be llm or fallback")
    exchange = _int(p, "exchange", 0, 1 << 30) if "exchange" in p else 0
    from .life import Life, clamp  # local import: life imports model only, but keeps commands light

    life = Life(state, None)
    life.bump(a, b, aff=sentiment * 30, trust=4 * sentiment, fam=10, mutual=True)
    a.last_chat = b.last_chat = state.tick
    a.stress = clamp(a.stress - (6 if sentiment > 0 else 0) + (10 if sentiment < 0 else 0))
    # gossip: the speaker passes on the most recent thing they know about
    for n in a.news[-2:]:
        life.hear(b, n)
    thought = p.get("thought")
    if isinstance(thought, str) and thought.strip():
        a.thought, a.thought_tick = thought.strip()[:200], state.tick
    _set_intent(state, a, p.get("intent"))
    msg = {"id": state.next_id, "tick": state.tick, "from": a.id, "to": b.id, "text": text.strip(), "sentiment": sentiment,
           "topic": topic, "source": source, "exchange": exchange,
           "bond": b.relations[a.id].affinity if a.id in b.relations else 0}
    state.next_id += 1
    state.chat.append(msg)
    if len(state.chat) > CHAT_LOG_MAX:
        del state.chat[: len(state.chat) - CHAT_LOG_MAX]
    sink.emit("chat", id=msg["id"], from_id=a.id, to_id=b.id, text=msg["text"], sentiment=sentiment, topic=topic, source=source)


def _set_decision_mode(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"ttl"})
    state.decision_ttl = _int(p, "ttl", 0, 120)
    sink.emit("decision_mode", ttl=state.decision_ttl)


def _resolve_dilemma(state: WorldState, p: dict, sink: EventSink) -> None:
    _only(p, {"id", "choice", "reason"})
    did = _int(p, "id", 0, 10 ** 9)
    d = next((x for x in state.dilemmas if x["id"] == did), None)
    if d is None or d["status"] != "open":
        raise CommandRejected("dilemma is not open")
    choice = p.get("choice")
    if choice not in d["options"]:
        raise CommandRejected("choice must be one of " + ", ".join(d["options"]))
    reason = str(p.get("reason", "")).strip()[:200]
    d["status"], d["choice"], d["reason"] = "resolved", choice, reason
    c = state.citizens[d["citizen"]]
    if reason and c.alive:
        c.thought, c.thought_tick = reason, state.tick
    sink.emit("dilemma_resolved", id=did, citizen_id=d["citizen"], target=d["target"], dilemma=d["kind"], choice=choice, reason=reason)


HANDLERS: dict[str, Callable[[WorldState, dict, EventSink], None]] = {
    "set_regeneration": _set_regeneration,
    "set_trade_friction": _set_trade_friction,
    "spawn_deposit": _spawn_deposit,
    "adjust_storage": _adjust_storage,
    "set_policy": _set_policy,
    "ai_directive": _ai_directive,
    "propose_trade": _propose_trade,
    "respond_trade": _respond_trade,
    "chat_message": _chat_message,
    "citizen_intent": _citizen_intent,
    "set_decision_mode": _set_decision_mode,
    "resolve_dilemma": _resolve_dilemma,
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
