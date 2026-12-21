"""Local (rule-based) decision layer: utility scoring + plan construction.

Each candidate gets an integer utility score built from needs, personality
and role goals; a small seeded jitter breaks ties reproducibly. Candidates are
tried best-first and the first one that can actually be planned (reachable,
affordable, stocked) wins. This layer never needs a network call, which is
what keeps the simulation alive when every AI provider is down.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .model import (
    SCALE,
    Action,
    Citizen,
    DecisionRecord,
    Plan,
    Resource,
    Role,
    WorldState,
)

DIRECTIVE_SCORE = 2 * SCALE + 1  # outranks every local candidate, including forced rest
from .clock import phase
from .pathfinding import PathCache, path_cache_route
from .schedule import routine

URGENT = 750
FORCED_REST_ENERGY = 150
REST_TARGET_ENERGY = 800
REST_GAIN = 8
JITTER = 8
MAX_CARRY_TRIP = 10


@dataclass(slots=True)
class Candidate:
    score: int
    order: int
    label: str
    build: Callable[[], Plan | str | None]  # Plan, "eat"/"drink" (instant) or None


def manhattan(state: WorldState, a: int, b: int) -> int:
    w = state.map.width
    return abs(a % w - b % w) + abs(a // w - b // w)


def unit_buy_cost(state: WorldState, sid: int, r: Resource) -> int:
    price = state.settlements[sid].prices[r]
    return -(-price * (100 + state.env.trade_friction_pct) // 100)  # ceil


def room(state: WorldState, c: Citizen) -> int:
    return state.env.inventory_capacity - c.carried()


class Planner:
    def __init__(self, state: WorldState, cache: PathCache) -> None:
        self.state = state
        self.cache = cache

    # ----------------------------------------------------------- plan helpers
    def route(self, c: Citizen, destination: int) -> list[int] | None:
        return path_cache_route(self.cache, self.state.map, c.pos, destination)

    def known_tiles(self, c: Citizen, r: Resource, min_stock: int = 1, k: int = 3) -> list[int]:
        tiles = self.state.map
        home = self.state.settlements[c.home]
        found = [
            i
            for i in home.known
            if tiles.resource_at(i) is r and tiles.stock[i] >= min_stock
        ]
        found.sort(key=lambda i: (manhattan(self.state, c.pos, i), i))
        return found[:k]

    def harvest(self, c: Citizen, r: Resource, quantity: int, purpose: str, score: int) -> Plan | None:
        quantity = min(quantity, room(self.state, c))
        if quantity <= 0:
            return None
        for tile in self.known_tiles(c, r, min_stock=min(2, quantity)):
            access = sorted(
                self.state.map.access_tiles(tile),
                key=lambda i: (manhattan(self.state, c.pos, i), i),
            )
            for a in access[:2]:
                path = self.route(c, a)
                if path is not None:
                    return Plan(Action.GATHER, purpose, score, a, path, r, tile, None, quantity)
        return None

    def at_settlement(
        self, c: Citizen, action: Action, sid: int, r: Resource | None, qty: int, purpose: str, score: int,
        work: int = 0,
    ) -> Plan | None:
        dest = self.state.settlements[sid].pos
        path = self.route(c, dest)
        if path is None:
            return None
        return Plan(action, purpose, score, dest, path, r, None, sid, qty, work)

    def rest(self, c: Citizen, purpose: str, score: int) -> Plan:
        ticks = max(1, (REST_TARGET_ENERGY - c.energy) // REST_GAIN + 1)
        return Plan(Action.REST, purpose, score, c.pos, [], work_left=ticks)

    # -------------------------------------------------------------- needs
    def secure(self, c: Citizen, r: Resource, level: int, purpose: str, score: int) -> Plan | None:
        s = self.state
        home = s.settlements[c.home]
        options: list[Callable[[], Plan | None]] = []
        if home.storage[r] > 0:
            if level >= home.policy["ration_threshold"] and home.policy["ration_limit"] > 0:
                options.append(lambda: self.at_settlement(
                    c, Action.WITHDRAW, c.home, r, home.policy["ration_limit"], purpose, score))
            cost = unit_buy_cost(s, c.home, r)
            if c.credits >= cost:
                qty = min(3, c.credits // cost)
                options.append(lambda: self.at_settlement(c, Action.BUY, c.home, r, qty, purpose, score))
        gather = lambda: self.harvest(c, r, 4, purpose, score)  # noqa: E731
        nearest = self.known_tiles(c, r, k=1)
        dist_tile = manhattan(s, c.pos, nearest[0]) if nearest else 1 << 30
        dist_home = manhattan(s, c.pos, home.pos)
        # Thrifty citizens accept a longer walk to avoid spending credits.
        if dist_home <= dist_tile + 6 - (c.traits.thrift - 50) // 10:
            options.append(gather)
        else:
            options.insert(0, gather)
        for build in options:
            plan = build()
            if plan is not None:
                return plan
        return None

    # -------------------------------------------------------------- roles
    def scarcest(self, c: Citizen) -> list[Resource]:
        home = self.state.settlements[c.home]
        return sorted((Resource.FOOD, Resource.WATER), key=lambda r: (home.storage[r], r != Resource.FOOD))

    def labour(self, c: Citizen, score: int) -> Plan | None:
        from .engine import storage_capacity  # local import avoids a cycle

        home = self.state.settlements[c.home]
        target = min(home.policy["stockpile_target"], storage_capacity(home.integrity))
        for r in self.scarcest(c):
            if home.storage[r] >= target:
                continue
            plan = self.harvest(c, r, MAX_CARRY_TRIP, f"supply_{r.value}", score)
            if plan is not None:
                plan.then = Plan(Action.SELL, plan.purpose, score, self.state.settlements[c.home].pos,
                                 resource=r, settlement_id=c.home)
                return plan
        return None

    def build_work(self, c: Citizen, score: int) -> Plan | None:
        home = self.state.settlements[c.home]
        if home.integrity < 900:
            if c.inventory[Resource.WOOD] >= 2:
                return self.at_settlement(c, Action.REPAIR, c.home, Resource.WOOD, 2, "repair_storage", score, 3)
            plan = self.harvest(c, Resource.WOOD, 4, "repair_storage", score)
            if plan is not None:
                plan.then = Plan(Action.REPAIR, "repair_storage", score, home.pos,
                                 resource=Resource.WOOD, settlement_id=c.home, quantity=2, work_left=3)
            return plan
        plan = self.harvest(c, Resource.WOOD, 6, "supply_wood", score)
        if plan is not None:
            plan.then = Plan(Action.SELL, "supply_wood", score, home.pos, resource=Resource.WOOD,
                             settlement_id=c.home)
        return plan

    def trade_work(self, c: Citizen, score: int) -> Plan | None:
        s = self.state
        best: tuple[int, int, int, int, Resource] | None = None  # (-profit, idx order...)
        for r in (Resource.FOOD, Resource.WATER, Resource.WOOD):
            for a in s.settlements:
                for b in s.settlements:
                    if a.id == b.id or a.storage[r] < 3:
                        continue
                    cost = unit_buy_cost(s, a.id, r)
                    profit = b.prices[r] - cost
                    if profit >= 1 and c.credits >= cost * 3:
                        key = (-profit, a.id, b.id, 0, r)
                        if best is None or key < best:
                            best = key
        if best is None:
            return None
        _, aid, bid, _, r = best
        cost = unit_buy_cost(s, aid, r)
        qty = min(8, c.credits // cost, s.settlements[aid].storage[r], room(s, c))
        if qty <= 0:
            return None
        plan = self.at_settlement(c, Action.BUY, aid, r, qty, f"arbitrage_{r.value}", score)
        if plan is not None:
            plan.then = Plan(Action.SELL, plan.purpose, score, s.settlements[bid].pos, resource=r,
                             settlement_id=bid, quantity=qty)
        return plan

    def scout_work(self, c: Citizen, score: int) -> Plan | None:
        s = self.state
        tiles = s.map
        home = s.settlements[c.home]
        hx, hy = tiles.xy(home.pos)
        best: tuple[int, int, list[int]] | None = None
        for _ in range(8):
            x = hx + s.rng.between(-24, 24)
            y = hy + s.rng.between(-24, 24)
            if not tiles.in_bounds(x, y):
                continue
            target = tiles.idx(x, y)
            if not tiles.walkable(target) or manhattan(s, home.pos, target) < 8:
                continue
            unknown = 0
            for yy in range(max(0, y - 5), min(tiles.height, y + 6)):
                for xx in range(max(0, x - 5), min(tiles.width, x + 6)):
                    i = tiles.idx(xx, yy)
                    if tiles.capacity[i] > 0 and i not in home.known:
                        unknown += 1
            key = (-unknown, target)
            if best is None or key < (best[0], best[1]):
                path = self.route(c, target)
                if path is not None:
                    best = (-unknown, target, path)
        if best is None:
            return None
        return Plan(Action.EXPLORE, "scout_region", score, best[1], best[2])

    def role_work(self, c: Citizen, score: int) -> Plan | None:
        if c.role is Role.BUILDER:
            return self.build_work(c, score) or self.labour(c, score)
        if c.role in (Role.TRADER, Role.SHOPKEEPER, Role.BANKER):
            return self.trade_work(c, score) or self.labour(c, score)
        if c.role is Role.SCOUT:
            return self.scout_work(c, score) or self.labour(c, score)
        # Gatherers, and mediators/stewards once their negotiation
        # candidate (below) finds nothing to broker this tick, supply
        # their settlement same as everyone else.
        return self.labour(c, score)

    # ------------------------------------------------------- negotiation
    def offer_response(self, c: Citizen) -> str | None:
        """Pure decision (no state mutation): how ``c`` should answer a
        pending incoming trade offer, based only on their own need for
        what's offered and whether they can spare what's asked for.
        Returns ``None`` if there's nothing pending to answer."""
        offer = c.pending_offer
        if offer is None:
            return None
        need_for_give = c.hunger if offer.give is Resource.FOOD else (
            c.thirst if offer.give is Resource.WATER else 0)
        wants_it = c.inventory[offer.give] == 0 and need_for_give >= 250
        need_for_want = c.hunger if offer.want is Resource.FOOD else (
            c.thirst if offer.want is Resource.WATER else 0)
        can_spare = c.inventory[offer.want] >= offer.want_qty and need_for_want < 450
        return "accept" if wants_it and can_spare else "reject"

    def negotiation_candidate(self, c: Citizen) -> dict | None:
        """Mediators/stewards proactively redistribute a staple they can
        spare to a settlement-mate who has none and needs it, asking for
        wood in return (a near-universal commodity) or, failing that,
        whichever staple the recipient can spare back. Deterministic: scans
        settlement-mates in id order and proposes the first viable match."""
        s = self.state
        for r in (Resource.FOOD, Resource.WATER):
            my_need = c.hunger if r is Resource.FOOD else c.thirst
            if c.inventory[r] < 3 or my_need >= 400:
                continue
            for other in s.citizens:
                if other.id == c.id or not other.alive or other.home != c.home:
                    continue
                if other.pending_offer is not None:
                    continue
                their_need = other.hunger if r is Resource.FOOD else other.thirst
                if other.inventory[r] > 0 or their_need < 350:
                    continue
                want, want_qty = Resource.WOOD, 1
                if other.inventory[want] < want_qty:
                    alt = next(
                        (rr for rr in (Resource.FOOD, Resource.WATER)
                         if rr is not r and other.inventory[rr] >= 1),
                        None,
                    )
                    if alt is None:
                        continue
                    want, want_qty = alt, 1
                return {
                    "from_id": c.id, "to_id": other.id,
                    "give_resource": r.value, "give_qty": 2,
                    "want_resource": want.value, "want_qty": want_qty,
                    "expires_in": 10,
                }
        return None

    # ------------------------------------------------------- AI directives
    def _realize_directive(self, c: Citizen) -> Plan | str | None:
        """Consume a pending AI directive, rechecking it is still legal.

        One-shot: the directive is cleared whether or not it could be
        realized, so a stale or now-illegal proposal silently falls back to
        the local policy on the very next call rather than retrying forever.
        """
        d = c.directive
        if d is None:
            return None
        s = self.state
        c.directive = None
        if s.tick > d.expires_tick:
            return None
        plan: Plan | str | None = None
        if d.action is Action.EAT and c.inventory[Resource.FOOD] > 0:
            plan = "eat"
        elif d.action is Action.DRINK and c.inventory[Resource.WATER] > 0:
            plan = "drink"
        elif d.action is Action.REST:
            plan = self.rest(c, "ai_directive", DIRECTIVE_SCORE)
        elif d.action is Action.GATHER and d.resource is not None:
            plan = self.harvest(c, d.resource, max(1, d.quantity) if d.quantity else 4,
                                 "ai_directive", DIRECTIVE_SCORE)
        elif d.action in (Action.SELL, Action.BUY, Action.WITHDRAW, Action.REPAIR):
            sid = d.target_id
            if sid is not None and 0 <= sid < len(s.settlements):
                plan = self.at_settlement(c, d.action, sid, d.resource, max(0, d.quantity),
                                           "ai_directive", DIRECTIVE_SCORE)
        elif d.action is Action.EXPLORE and d.target_id is not None:
            tile = d.target_id
            if 0 <= tile < len(s.map.terrain) and s.map.walkable(tile):
                path = self.route(c, tile)
                if path is not None:
                    plan = Plan(Action.EXPLORE, "ai_directive", DIRECTIVE_SCORE, tile, path)
        return plan

    # ------------------------------------------------------------ decision
    def decide(self, c: Citizen) -> Plan | str | None:
        s = self.state
        pending_reason = c.directive.reason_summary if c.directive is not None else ""
        directive_plan = self._realize_directive(c)
        if directive_plan is not None:
            action = directive_plan if isinstance(directive_plan, str) else directive_plan.action.value
            c.decision = DecisionRecord(
                tick=s.tick, source="ai", action=action, purpose="ai_directive",
                score=DIRECTIVE_SCORE, alternatives=[], reason=pending_reason,
            )
            return directive_plan
        bias = (c.traits.caution - 50) * 2  # cautious citizens act on needs earlier
        cands: list[Candidate] = []
        food, water = c.inventory[Resource.FOOD], c.inventory[Resource.WATER]

        if c.energy < FORCED_REST_ENERGY:
            cands.append(Candidate(2 * SCALE, 0, "rest", lambda: self.rest(c, "exhausted", 2 * SCALE)))
        if food > 0 and c.hunger + bias >= 250:
            cands.append(Candidate(c.hunger + bias, 1, "eat", lambda: "eat"))
        if water > 0 and c.thirst + bias >= 250:
            cands.append(Candidate(c.thirst + bias, 2, "drink", lambda: "drink"))
        if food == 0 and c.hunger + bias >= 350:
            sc = c.hunger + bias - 100
            cands.append(Candidate(sc, 3, "secure_food",
                                   lambda sc=sc: self.secure(c, Resource.FOOD, c.hunger, "secure_food", sc)))
        if water == 0 and c.thirst + bias >= 350:
            sc = c.thirst + bias - 100
            cands.append(Candidate(sc, 4, "secure_water",
                                   lambda sc=sc: self.secure(c, Resource.WATER, c.thirst, "secure_water", sc)))
        if c.energy < 600:
            sc = (SCALE - c.energy) - 400
            cands.append(Candidate(sc, 5, "rest", lambda sc=sc: self.rest(c, "tired", sc)))
        from .society import work_motivation
        work = 150 + 2 * c.traits.diligence + work_motivation(c)
        if phase(s.tick) in ("work", "lunch", "wake"):  # nobody works at night
            cands.append(Candidate(work, 6, f"work_{c.role.value}", lambda: self.role_work(c, work)))
        cands.extend(routine(self, c, Candidate, bias))

        for cand in cands:
            cand.score += s.rng.below(JITTER)
        cands.sort(key=lambda k: (-k.score, k.order))

        chosen: Plan | str | None = None
        label = "idle"
        score = 0
        for cand in cands:
            result = cand.build()
            if result is not None:
                chosen, label, score = result, cand.label, cand.score
                break
        if chosen is None:
            chosen = Plan(Action.REST, "idle", 0, c.pos, [], work_left=10)
        action = chosen if isinstance(chosen, str) else chosen.action.value
        c.decision = DecisionRecord(
            tick=s.tick,
            source="rule",
            action=action,
            purpose=label,
            score=score,
            alternatives=[(k.label, k.score) for k in cands[:4]],
        )
        return chosen


class RandomPolicy:
    """Benchmark baseline A (guide §16: "random legal actions"). Tries
    candidate actions in a seeded-random order and takes the first one that
    can actually be planned, so it's a fair structural comparison against
    the real utility policy — never an action the engine can't execute.
    Delegates pathfinding to a real ``Planner`` so ``Engine`` doesn't need
    to know which policy is active."""

    def __init__(self, state: WorldState, cache: PathCache) -> None:
        self.state = state
        self._planner = Planner(state, cache)

    def route(self, c: Citizen, destination: int) -> list[int] | None:
        return self._planner.route(c, destination)

    def decide(self, c: Citizen) -> Plan | str | None:
        s = self.state
        p = self._planner
        candidates: list[Callable[[], Plan | str | None]] = [
            lambda: "eat" if c.inventory[Resource.FOOD] > 0 else None,
            lambda: "drink" if c.inventory[Resource.WATER] > 0 else None,
            lambda: p.rest(c, "random", 0),
            lambda: p.harvest(c, Resource.FOOD, 4, "random", 0),
            lambda: p.harvest(c, Resource.WATER, 4, "random", 0),
            lambda: p.harvest(c, Resource.WOOD, 4, "random", 0),
            lambda: p.role_work(c, 0),
        ]
        order = list(range(len(candidates)))
        for i in range(len(order) - 1, 0, -1):  # seeded Fisher-Yates, deterministic
            j = s.rng.below(i + 1)
            order[i], order[j] = order[j], order[i]
        chosen: Plan | str | None = None
        for idx in order:
            chosen = candidates[idx]()
            if chosen is not None:
                break
        if chosen is None:
            chosen = Plan(Action.REST, "idle", 0, c.pos, [], work_left=5)
        action = chosen if isinstance(chosen, str) else chosen.action.value
        c.decision = DecisionRecord(
            tick=s.tick, source="random", action=action, purpose="random", score=0, alternatives=[],
        )
        return chosen
