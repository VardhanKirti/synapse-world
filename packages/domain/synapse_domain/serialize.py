"""Canonical serialization, snapshot restore and state hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .model import (
    Action,
    Citizen,
    DecisionRecord,
    Directive,
    Environment,
    Offer,
    Place,
    Plan,
    Relation,
    Resource,
    Role,
    Settlement,
    TileMap,
    Traits,
    WorldState,
)
from .rng import Rng

SNAPSHOT_FORMAT = 1


def _res(d: dict[Resource, int]) -> dict[str, int]:
    return {r.value: v for r, v in d.items()}


def _unres(d: dict[str, int]) -> dict[Resource, int]:
    return {Resource(k): v for k, v in d.items()}


def _directive(d: Directive | None) -> dict[str, Any] | None:
    if d is None:
        return None
    return {
        "action": d.action.value,
        "resource": d.resource.value if d.resource else None,
        "target_id": d.target_id,
        "quantity": d.quantity,
        "reason_summary": d.reason_summary,
        "evidence_ids": list(d.evidence_ids),
        "expires_tick": d.expires_tick,
    }


def _undirective(d: dict[str, Any] | None) -> Directive | None:
    if d is None:
        return None
    return Directive(
        action=Action(d["action"]),
        resource=Resource(d["resource"]) if d["resource"] else None,
        target_id=d["target_id"],
        quantity=d["quantity"],
        reason_summary=d["reason_summary"],
        evidence_ids=list(d["evidence_ids"]),
        expires_tick=d["expires_tick"],
    )


def _offer(o: Offer | None) -> dict[str, Any] | None:
    if o is None:
        return None
    return {
        "from_id": o.from_id,
        "to_id": o.to_id,
        "give": o.give.value,
        "give_qty": o.give_qty,
        "want": o.want.value,
        "want_qty": o.want_qty,
        "counter_count": o.counter_count,
        "expires_tick": o.expires_tick,
    }


def _unoffer(o: dict[str, Any] | None) -> Offer | None:
    if o is None:
        return None
    return Offer(
        from_id=o["from_id"], to_id=o["to_id"],
        give=Resource(o["give"]), give_qty=o["give_qty"],
        want=Resource(o["want"]), want_qty=o["want_qty"],
        counter_count=o["counter_count"], expires_tick=o["expires_tick"],
    )


def _plan(p: Plan | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {
        "action": p.action.value,
        "purpose": p.purpose,
        "score": p.score,
        "destination": p.destination,
        "path": list(p.path),
        "resource": p.resource.value if p.resource else None,
        "resource_tile": p.resource_tile,
        "settlement_id": p.settlement_id,
        "quantity": p.quantity,
        "work_left": p.work_left,
        "progress": p.progress,
        "place_id": p.place_id,
        "target_id": p.target_id,
        "then": _plan(p.then),
    }


def _unplan(d: dict[str, Any] | None) -> Plan | None:
    if d is None:
        return None
    return Plan(
        action=Action(d["action"]),
        purpose=d["purpose"],
        score=d["score"],
        destination=d["destination"],
        path=list(d["path"]),
        resource=Resource(d["resource"]) if d["resource"] else None,
        resource_tile=d["resource_tile"],
        settlement_id=d["settlement_id"],
        quantity=d["quantity"],
        work_left=d["work_left"],
        progress=d["progress"],
        place_id=d.get("place_id"),
        target_id=d.get("target_id"),
        then=_unplan(d["then"]),
    )


LIFE_FIELDS = (
    "gender", "heat", "stress", "reputation", "skill", "wound_until", "treat_at", "in_care_until", "starving",
    "parched", "exposed", "work_streak", "jailed_until", "carried_by", "workplace", "debt", "debt_tick",
    "warm_until", "wanted", "crimes", "last_collapse", "death_cause", "killed_by", "last_chat", "intent", "thought", "thought_tick",
    "ambition", "career_goal", "savings_target", "savings", "loyalty", "days_unemployed", "daily_earnings", "last_work_tick",
)


def _life(c: Citizen) -> dict[str, Any]:
    out: dict[str, Any] = {k: getattr(c, k) for k in LIFE_FIELDS}
    out["intent"] = dict(c.intent) if c.intent else None
    out["relations"] = {str(k): [r.affinity, r.trust, r.familiarity, r.last_tick] for k, r in sorted(c.relations.items())}
    out["news"] = [dict(n) for n in c.news]
    out["decided"] = {str(k): v for k, v in sorted(c.decided.items())}
    return out


def _unlife(c: Citizen, d: dict[str, Any]) -> None:
    for k in LIFE_FIELDS:
        if k in d:
            setattr(c, k, d[k])
    c.relations = {int(k): Relation(*v) for k, v in d.get("relations", {}).items()}
    c.news = [dict(n) for n in d.get("news", [])]
    c.decided = {int(k): v for k, v in d.get("decided", {}).items()}


def to_dict(state: WorldState) -> dict[str, Any]:
    m = state.map
    return {
        "format": SNAPSHOT_FORMAT,
        "society_version": state.society_version,
        "seed": state.seed,
        "scenario_id": state.scenario_id,
        "tick": state.tick,
        "version": state.version,
        "rng": state.rng.state,
        "next_seq": state.next_seq,
        "map": {
            "width": m.width,
            "height": m.height,
            "version": m.version,
            "terrain": list(m.terrain),
            "stock": list(m.stock),
            "capacity": list(m.capacity),
        },
        "places": [{"id": p.id, "kind": p.kind, "name": p.name, "pos": p.pos, "settlement_id": p.settlement_id, "owner_id": p.owner_id, "revenue": p.revenue} for p in state.places],
        "roads": [list(r) for r in state.roads],
        "chat": [dict(x) for x in state.chat],
        "reports": [dict(x) for x in state.reports],
        "next_id": state.next_id,
        "dilemmas": [dict(x) for x in state.dilemmas],
        "decision_ttl": state.decision_ttl,
        "env": {
            "regen": _res(state.env.regen),
            "regen_period": state.env.regen_period,
            "hunger_rate": state.env.hunger_rate,
            "thirst_rate": state.env.thirst_rate,
            "trade_friction_pct": state.env.trade_friction_pct,
            "inventory_capacity": state.env.inventory_capacity,
        },
        "settlements": [
            {
                "id": s.id,
                "name": s.name,
                "pos": s.pos,
                "storage": _res(s.storage),
                "prices": _res(s.prices),
                "treasury": s.treasury,
                "integrity": s.integrity,
                "policy": dict(s.policy),
                "known": sorted(s.known),
            }
            for s in state.settlements
        ],
        "citizens": [
            {
                "id": c.id,
                "name": c.name,
                "role": c.role.value,
                "traits": [c.traits.diligence, c.traits.caution, c.traits.sociability, c.traits.thrift,
                           c.traits.morality, c.traits.compassion, c.traits.aggression],
                "life": _life(c),
                "home": c.home,
                "pos": c.pos,
                "health": c.health,
                "hunger": c.hunger,
                "thirst": c.thirst,
                "energy": c.energy,
                "credits": c.credits,
                "alive": c.alive,
                "inventory": _res(c.inventory),
                "plan": _plan(c.plan),
                "failures": c.failures,
                "directive": _directive(c.directive),
                "pending_offer": _offer(c.pending_offer),
                "decision": None
                if c.decision is None
                else {
                    "tick": c.decision.tick,
                    "source": c.decision.source,
                    "action": c.decision.action,
                    "purpose": c.decision.purpose,
                    "score": c.decision.score,
                    "alternatives": [list(a) for a in c.decision.alternatives],
                    "reason": c.decision.reason,
                },
            }
            for c in state.citizens
        ],
        "produced": _res(state.produced),
        "consumed": _res(state.consumed),
        "initial_totals": _res(state.initial_totals),
        "initial_credits": state.initial_credits,
        "scheduled": [dict(x) for x in state.scheduled],
        "counters": dict(sorted(state.counters.items())),
    }


def from_dict(d: dict[str, Any]) -> WorldState:
    if d.get("format") != SNAPSHOT_FORMAT:
        raise ValueError(f"unsupported snapshot format {d.get('format')!r}")
    m = d["map"]
    e = d["env"]
    state = WorldState(
        seed=d["seed"],
        society_version=d.get("society_version", 0),
        scenario_id=d["scenario_id"],
        tick=d["tick"],
        version=d["version"],
        map=TileMap(m["width"], m["height"], list(m["terrain"]), list(m["stock"]), list(m["capacity"]), m["version"]),
        citizens=[
            Citizen(
                id=c["id"],
                name=c["name"],
                role=Role(c["role"]),
                traits=Traits(*c["traits"]),
                home=c["home"],
                pos=c["pos"],
                health=c["health"],
                hunger=c["hunger"],
                thirst=c["thirst"],
                energy=c["energy"],
                credits=c["credits"],
                alive=c["alive"],
                inventory=_unres(c["inventory"]),
                plan=_unplan(c["plan"]),
                failures=c["failures"],
                directive=_undirective(c.get("directive")),
                pending_offer=_unoffer(c.get("pending_offer")),
                decision=None
                if c["decision"] is None
                else DecisionRecord(
                    tick=c["decision"]["tick"],
                    source=c["decision"]["source"],
                    action=c["decision"]["action"],
                    purpose=c["decision"]["purpose"],
                    score=c["decision"]["score"],
                    alternatives=[tuple(a) for a in c["decision"]["alternatives"]],
                    reason=c["decision"].get("reason", ""),
                ),
            )
            for c in d["citizens"]
        ],
        settlements=[
            Settlement(
                id=s["id"],
                name=s["name"],
                pos=s["pos"],
                storage=_unres(s["storage"]),
                prices=_unres(s["prices"]),
                treasury=s["treasury"],
                integrity=s["integrity"],
                policy=dict(s["policy"]),
                known=set(s["known"]),
            )
            for s in d["settlements"]
        ],
        env=Environment(
            regen=_unres(e["regen"]),
            regen_period=e["regen_period"],
            hunger_rate=e["hunger_rate"],
            thirst_rate=e["thirst_rate"],
            trade_friction_pct=e["trade_friction_pct"],
            inventory_capacity=e["inventory_capacity"],
        ),
        rng=Rng(d["rng"]),
        next_seq=d["next_seq"],
        produced=_unres(d["produced"]),
        consumed=_unres(d["consumed"]),
        initial_totals=_unres(d["initial_totals"]),
        initial_credits=d["initial_credits"],
        scheduled=[dict(x) for x in d["scheduled"]],
        counters=dict(d["counters"]),
        places=[Place(**p) for p in d.get("places", [])],
        roads=[list(r) for r in d.get("roads", [])],
        chat=[dict(x) for x in d.get("chat", [])],
        reports=[dict(x) for x in d.get("reports", [])],
        next_id=d.get("next_id", 1),
        dilemmas=[dict(x) for x in d.get("dilemmas", [])],
        decision_ttl=d.get("decision_ttl", 0),
    )
    for raw, c in zip(d["citizens"], state.citizens):
        _unlife(c, raw.get("life", {}))
    mark_roads(state)
    return state


def mark_roads(state: WorldState) -> None:
    """Derive the per-tile road flags from the stored polylines."""
    flags = [0] * (state.map.width * state.map.height)
    for line in state.roads:
        for i in line:
            flags[i] = 1
    state.map.road = flags


def canonical_json(state: WorldState) -> str:
    return json.dumps(to_dict(state), sort_keys=True, separators=(",", ":"))


def state_hash(state: WorldState) -> str:
    return hashlib.sha256(canonical_json(state).encode()).hexdigest()
