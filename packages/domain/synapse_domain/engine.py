"""Deterministic tick engine.

Tick order (documented in ARCHITECTURE.md):
 1. scheduled scenario commands, then external commands sorted by sequence
 2. resource regeneration (every ``regen_period`` ticks)
 3. needs, health and deaths
 4. per-citizen decisions and plan execution, in a rotating fair order
 5. settlement upkeep: decay, spoilage, price adjustment
 6. tick/version increment

``Engine.step`` mutates the state it owns and returns the events it emitted.
The same initial state + the same command stream always yields the same
canonical state hash (see ``serialize.state_hash``).
"""

from __future__ import annotations

from typing import Callable, Iterable

from .commands import Command, apply_command
from .events import Event, EventSink
from .life import SERVICE_PLANS, Life
from .model import (
    RESOURCES,
    SCALE,
    Action,
    Citizen,
    Plan,
    Resource,
    Role,
    WorldState,
)
from .pathfinding import PathCache
from .society import daily_society, record_income
from .policy import REST_GAIN, Planner, room

EAT_RELIEF = 250
DRINK_RELIEF = 200
OPPORTUNISTIC_CONSUME = 600
VISION_RADIUS = 4
STORAGE_BASE = 150
STORAGE_PER_INTEGRITY = 350  # extra capacity at full integrity
REPAIR_GAIN = 60
PRICE_TARGET = {Resource.FOOD: 80, Resource.WATER: 80, Resource.WOOD: 40}
PRICE_BASE = {Resource.FOOD: 6, Resource.WATER: 4, Resource.WOOD: 5}
PRICE_MAX_MULT = 5


def storage_capacity(integrity: int) -> int:
    return STORAGE_BASE + STORAGE_PER_INTEGRITY * integrity // SCALE


class Engine:
    def __init__(
        self, state: WorldState, cache: PathCache | None = None,
        policy_factory: "Callable[[WorldState, PathCache], object]" = Planner,
    ) -> None:
        """``policy_factory`` lets a caller swap in an alternate decision
        policy (e.g. ``RandomPolicy`` for benchmark baseline A) while
        keeping the same tick mechanics; it must expose ``decide(citizen)``
        and ``route(citizen, destination)`` like ``Planner`` does."""
        self.state = state
        self.cache = cache or PathCache()
        self.planner = policy_factory(state, self.cache)
        self.life = Life(state, self.planner)

    # ------------------------------------------------------------------ API
    def step(self, commands: Iterable[Command] = ()) -> list[Event]:
        s = self.state
        sink = EventSink(s)
        self._apply_commands(commands, sink)
        daily_society(s, sink)
        if s.tick > 0 and s.tick % s.env.regen_period == 0:
            self._regenerate()
        life = self.life
        life.update_vitals(sink)
        life.follow_carried()
        life.hospital_tick(sink)
        life.tick_accidents(sink)
        life.dispatch(sink)
        life.expire_dilemmas(sink)
        life.rescue_scan(sink)
        life.crime_tick(sink)
        life.social_tick(sink)
        n = len(s.citizens)
        if n:
            offset = s.tick % n
            for k in range(n):
                c = s.citizens[(offset + k) % n]
                if c.alive:
                    self._act(c, sink)
        life.follow_carried()
        self._upkeep(sink)
        s.tick += 1
        s.version += 1
        return sink.events

    def run(self, ticks: int) -> list[Event]:
        events: list[Event] = []
        for _ in range(ticks):
            events.extend(self.step())
        return events

    # ------------------------------------------------------------- phases
    def _apply_commands(self, commands: Iterable[Command], sink: EventSink) -> None:
        s = self.state
        due = [c for c in s.scheduled if c["tick"] == s.tick]
        if due:
            s.scheduled = [c for c in s.scheduled if c["tick"] != s.tick]
            for c in due:
                apply_command(s, c["kind"], c["params"], sink, origin="scenario", seq=None)
        for cmd in sorted(commands, key=lambda c: c.seq):
            apply_command(s, cmd.kind, cmd.params, sink, origin="user", seq=cmd.seq)

    def _regenerate(self) -> None:
        """Distribute each resource's per-period budget, emptiest tiles first.

        The budget is world-level (units per period), so scarcity scenarios
        change total supply directly instead of scaling with map size.
        """
        s = self.state
        tiles = s.map
        below: dict[Resource, list[tuple[int, int]]] = {r: [] for r in RESOURCES}
        for i, cap in enumerate(tiles.capacity):
            if cap > 0 and tiles.stock[i] < cap:
                r = tiles.resource_at(i)
                if r is not None:
                    below[r].append((tiles.stock[i] * SCALE // cap, i))
        for r in RESOURCES:
            budget = s.env.regen[r]
            candidates = sorted(below[r])
            while budget > 0 and candidates:
                still: list[tuple[int, int]] = []
                for _, i in candidates:
                    if budget == 0:
                        break
                    tiles.stock[i] += 1
                    s.produced[r] += 1
                    budget -= 1
                    if tiles.stock[i] < tiles.capacity[i]:
                        still.append((0, i))
                candidates = still

    def _update_needs(self, sink: EventSink) -> None:
        s = self.state
        env = s.env
        for c in s.citizens:
            if not c.alive:
                continue
            c.hunger = min(SCALE, c.hunger + env.hunger_rate)
            c.thirst = min(SCALE, c.thirst + env.thirst_rate)
            damage = 0
            if c.hunger >= 900:
                damage += 3
            if c.thirst >= 900:
                damage += 5
            if c.energy == 0:
                damage += 1
            if damage:
                c.health = max(0, c.health - damage)
            elif c.hunger < 500 and c.thirst < 500:
                c.health = min(SCALE, c.health + 2)
            if c.health == 0:
                c.alive = False
                c.plan = None
                cause = "thirst" if c.thirst >= c.hunger else "hunger"
                sink.emit("citizen_died", citizen_id=c.id, cause=cause)

    def _act(self, c: Citizen, sink: EventSink) -> None:
        s = self.state
        if not self.life.free(c):  # wounded, in care, carried or in jail: cannot act
            return
        self._observe(c)
        # Opportunistic consumption never drops the current plan.
        if c.inventory[Resource.WATER] and c.thirst >= OPPORTUNISTIC_CONSUME:
            self._consume(c, Resource.WATER, sink)
            return
        if c.inventory[Resource.FOOD] and c.hunger >= OPPORTUNISTIC_CONSUME:
            self._consume(c, Resource.FOOD, sink)
            return
        if c.pending_offer is not None:
            respond = getattr(self.planner, "offer_response", None)
            response = respond(c) if respond is not None else None
            if response is not None:
                apply_command(s, "respond_trade", {"citizen_id": c.id, "response": response},
                               sink, origin="citizen", seq=None)
                return
        if c.plan is None and c.role in (Role.MEDIATOR, Role.STEWARD):
            propose = getattr(self.planner, "negotiation_candidate", None)
            candidate = propose(c) if propose is not None else None
            if candidate is not None and apply_command(s, "propose_trade", candidate, sink,
                                                         origin="citizen", seq=None):
                return
        if c.plan is not None and self._should_interrupt(c):
            sink.emit("plan_interrupted", citizen_id=c.id, purpose=c.plan.purpose)
            c.plan = None
        if c.plan is None:
            decision = self.planner.decide(c)
            if decision == "eat":
                self._consume(c, Resource.FOOD, sink)
                return
            if decision == "drink":
                self._consume(c, Resource.WATER, sink)
                return
            assert isinstance(decision, Plan)
            c.plan = decision
            s.bump("plans_started")
            sink.emit("plan_started", citizen_id=c.id, action=decision.action.value,
                      purpose=decision.purpose, destination=decision.destination)
        self._execute(c, sink)

    def _should_interrupt(self, c: Citizen) -> bool:
        plan = c.plan
        assert plan is not None
        if plan.purpose == "exhausted" or plan.purpose in SERVICE_PLANS:
            return False
        if plan.purpose == "sleep":
            return max(c.hunger, c.thirst) >= 850
        for level, purpose in ((c.thirst, "secure_water"), (c.hunger, "secure_food")):
            if level >= 750 and plan.purpose != purpose and level - 100 > plan.score + 150:
                return True
        return False

    def _observe(self, c: Citizen) -> None:
        s = self.state
        if (s.tick + c.id) % 4:
            return
        tiles = s.map
        x, y = tiles.xy(c.pos)
        known = s.settlements[c.home].known
        new = 0
        for yy in range(max(0, y - VISION_RADIUS), min(tiles.height, y + VISION_RADIUS + 1)):
            row = yy * tiles.width
            for xx in range(max(0, x - VISION_RADIUS), min(tiles.width, x + VISION_RADIUS + 1)):
                i = row + xx
                if tiles.capacity[i] > 0 and i not in known:
                    known.add(i)
                    new += 1
        if new and c.plan is not None and c.plan.action is Action.EXPLORE:
            c.plan.progress += new

    def _consume(self, c: Citizen, r: Resource, sink: EventSink) -> None:
        c.inventory[r] -= 1
        self.state.consumed[r] += 1
        if r is Resource.FOOD:
            c.hunger = max(0, c.hunger - EAT_RELIEF)
            sink.emit("ate", citizen_id=c.id)
        else:
            c.thirst = max(0, c.thirst - DRINK_RELIEF)
            sink.emit("drank", citizen_id=c.id)

    def _fail(self, c: Citizen, reason: str, sink: EventSink) -> None:
        plan = c.plan
        assert plan is not None
        c.failures += 1
        self.state.bump("plans_failed")
        sink.emit("plan_failed", citizen_id=c.id, action=plan.action.value, purpose=plan.purpose,
                  reason=reason, consecutive=c.failures)
        c.plan = None

    def _complete(self, c: Citizen, sink: EventSink) -> None:
        plan = c.plan
        assert plan is not None
        c.failures = 0
        nxt = plan.then
        c.plan = None
        if nxt is not None:
            path = self.planner.route(c, nxt.destination)
            if path is None:
                c.plan = nxt
                self._fail(c, "unreachable", sink)
                return
            nxt.path = path
            c.plan = nxt

    def _execute(self, c: Citizen, sink: EventSink) -> None:
        s = self.state
        plan = c.plan
        assert plan is not None
        if plan.action is Action.PATROL and plan.purpose == "pursue":
            self.life.pursue_step(c, plan, sink, self._step_path)
            return
        if plan.path:
            self._step_path(c, plan, sink)
            return
        if c.pos != plan.destination:
            self._fail(c, "not_at_destination", sink)
            return
        handler = {
            Action.GATHER: self._do_gather,
            Action.SELL: self._do_sell,
            Action.BUY: self._do_buy,
            Action.WITHDRAW: self._do_withdraw,
            Action.REPAIR: self._do_repair,
            Action.EXPLORE: self._do_explore,
            Action.REST: self._do_rest,
            Action.WORK: self._do_work,
            Action.SERVICE: self._do_service,
            Action.RESCUE: self._do_rescue,
            Action.PATROL: self._do_patrol,
        }[plan.action]
        handler(c, plan, sink)

    def _step_path(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        s = self.state
        if not plan.path:
            return
        nxt = plan.path[0]
        if not s.map.walkable(nxt) or s.map.neighbours(c.pos).count(nxt) != 1:
            self._fail(c, "path_blocked", sink)
            return
        plan.path.pop(0)
        c.pos = nxt
        c.energy = max(0, c.energy - 1)

    # ------------------------------------------------------------ actions
    def _do_gather(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        tiles = self.state.map
        tile = plan.resource_tile
        assert tile is not None and plan.resource is not None
        if tiles.resource_at(tile) is not plan.resource:
            self._fail(c, "resource_gone", sink)
            return
        rate = 3 if c.role is Role.GATHERER else 2
        take = min(rate, tiles.stock[tile], plan.quantity, room(self.state, c))
        c.energy = max(0, c.energy - 1)
        if take > 0:
            tiles.stock[tile] -= take
            c.inventory[plan.resource] += take
            plan.quantity -= take
            plan.progress += take
        if take == 0 or plan.quantity == 0 or room(self.state, c) == 0 or tiles.stock[tile] == 0:
            if plan.progress == 0:
                self._fail(c, "depleted", sink)
                return
            sink.emit("gathered", citizen_id=c.id, resource=plan.resource.value, amount=plan.progress,
                      tile=tile)
            self._complete(c, sink)

    def _do_sell(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        s = self.state
        r = plan.resource
        assert r is not None and plan.settlement_id is not None
        st = s.settlements[plan.settlement_id]
        keep = 0 if r is Resource.WOOD or c.role is Role.TRADER else 1
        qty = c.inventory[r] - keep
        if plan.quantity:
            qty = min(qty, plan.quantity)
        if qty <= 0:
            self._complete(c, sink)
            return
        pay = min(st.treasury, st.prices[r] * qty)
        c.inventory[r] -= qty
        st.storage[r] += qty
        st.treasury -= pay
        c.credits += pay
        record_income(s, c, pay, sink)
        s.bump("market_trades")
        sink.emit("sold", citizen_id=c.id, settlement_id=st.id, resource=r.value, quantity=qty, credits=pay)
        self._complete(c, sink)

    def _do_buy(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        s = self.state
        r = plan.resource
        assert r is not None and plan.settlement_id is not None
        st = s.settlements[plan.settlement_id]
        from .policy import unit_buy_cost

        cost = unit_buy_cost(s, st.id, r)
        qty = min(plan.quantity, st.storage[r], c.credits // cost, room(s, c))
        if qty <= 0:
            self._fail(c, "cannot_buy", sink)
            return
        total = qty * cost
        c.credits -= total
        st.treasury += total
        st.storage[r] -= qty
        c.inventory[r] += qty
        s.bump("market_trades")
        if plan.then is not None and plan.then.action is Action.SELL:
            plan.then.quantity = qty
        sink.emit("bought", citizen_id=c.id, settlement_id=st.id, resource=r.value, quantity=qty, credits=total)
        self._complete(c, sink)

    def _do_withdraw(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        s = self.state
        r = plan.resource
        assert r is not None and plan.settlement_id is not None
        st = s.settlements[plan.settlement_id]
        level = c.hunger if r is Resource.FOOD else c.thirst
        # Preconditions are re-checked at execution time, not trusted from planning.
        if level < st.policy["ration_threshold"]:
            self._fail(c, "need_below_ration_threshold", sink)
            return
        qty = min(st.policy["ration_limit"], st.storage[r], room(s, c))
        if qty <= 0:
            self._fail(c, "storage_empty", sink)
            return
        st.storage[r] -= qty
        c.inventory[r] += qty
        sink.emit("rationed", citizen_id=c.id, settlement_id=st.id, resource=r.value, quantity=qty)
        self._complete(c, sink)

    def _do_repair(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        s = self.state
        assert plan.settlement_id is not None
        st = s.settlements[plan.settlement_id]
        c.energy = max(0, c.energy - 1)
        if plan.work_left > 1:
            plan.work_left -= 1
            return
        if c.inventory[Resource.WOOD] < 2:
            self._fail(c, "no_wood", sink)
            return
        c.inventory[Resource.WOOD] -= 2
        s.consumed[Resource.WOOD] += 2
        before = st.integrity
        st.integrity = min(SCALE, st.integrity + REPAIR_GAIN)
        sink.emit("repaired", citizen_id=c.id, settlement_id=st.id, before=before, after=st.integrity)
        self._complete(c, sink)

    def _do_explore(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        sink.emit("area_scouted", citizen_id=c.id, tile=c.pos, discovered=plan.progress)
        self._complete(c, sink)

    def _do_rest(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        c.energy = min(SCALE, c.energy + REST_GAIN)
        plan.work_left -= 1
        stay = plan.purpose in ("idle", "sleep", "social", "shelter", "visit", "commute_home")
        if plan.work_left <= 0 or (c.energy >= SCALE and not stay):
            self._complete(c, sink)

    def _do_work(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        if (self.state.tick + c.id) % 4 == 0:
            c.energy = max(0, c.energy - 1)
        self.life.work_step(c, plan, sink)

    def _do_service(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        if self.life.service_step(c, plan, sink, self._fail):
            self._complete(c, sink)

    def _do_rescue(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        self.life.rescue_step(c, plan, sink, self._fail, self._complete)

    def _do_patrol(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        self.life.arrive_at_scene(c, plan, sink)

    # ------------------------------------------------------------- upkeep
    def _upkeep(self, sink: EventSink) -> None:
        s = self.state
        for st in s.settlements:
            if s.tick % 5 == 0 and st.integrity > 0:
                st.integrity -= 1
            cap = storage_capacity(st.integrity)
            for r in RESOURCES:
                excess = st.storage[r] - cap
                if excess > 0:
                    st.storage[r] -= excess
                    s.consumed[r] += excess
                    sink.emit("spoiled", settlement_id=st.id, resource=r.value, quantity=excess)
            if s.tick % 10 == 0:
                for r in RESOURCES:
                    target = PRICE_TARGET[r]
                    price = st.prices[r]
                    new = price
                    if st.storage[r] < target // 2:
                        new = min(PRICE_BASE[r] * PRICE_MAX_MULT, price + 1)
                    elif st.storage[r] > target * 3 // 2:
                        new = max(1, price - 1)
                    if new != price:
                        st.prices[r] = new
                        sink.emit("price_changed", settlement_id=st.id, resource=r.value, before=price, after=new)
