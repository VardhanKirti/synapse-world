"""Life mechanics: health."""
from __future__ import annotations

from .clock import TICKS_PER_DAY, outdoor_temp
from .events import EventSink
from .metrics import wealth as net_wealth
from .model import RESOURCES, SCALE, Action, Citizen, Plan, Resource, Role
from .life_common import MEAL_PRICE, RESCUE_WINDOW, STARVE_DAYS, WAGE, manhattan, clamp

class HealthLife:
    def kill(self, c: Citizen, cause: str, sink: EventSink, killer: Citizen | None = None) -> None:
        s = self.s
        if not c.alive:
            return
        c.alive = False
        c.plan = None
        c.death_cause = cause
        c.carried_by = None
        c.wound_until = 0
        if killer is not None:  # the killer keeps the loot (and gets away with it unless identified)
            c.killed_by = killer.id
            killer.credits += c.credits + c.savings
            c.savings = 0
            c.credits = 0
            for r in RESOURCES:
                killer.inventory[r] += c.inventory[r]
                c.inventory[r] = 0
        else:  # estate returns to the home settlement (conserves credits and goods)
            home = s.settlements[c.home]
            home.treasury += c.credits + c.savings
            c.savings = 0
            c.credits = 0
            for r in RESOURCES:
                home.storage[r] += c.inventory[r]
                c.inventory[r] = 0
        for x in s.citizens:
            if x.carried_by == c.id:
                x.carried_by = None
        sink.emit("citizen_died", citizen_id=c.id, cause=cause, **({"killed_by": killer.id} if killer else {}))
        near = self.bystanders(c.pos, exclude=(c.id,), radius=7)
        self.add_news("death", c.pos, near, who=c.id, cause=cause)
        for w in near:  # grief
            r = w.relations.get(c.id)
            if r and r.affinity > 200:
                w.stress = clamp(w.stress + 120)

    def update_vitals(self, sink: EventSink) -> None:
        s, env, tick = self.s, self.s.env, self.s.tick
        for c in s.citizens:
            if not c.alive:
                continue
            if c.intent and c.intent.get("until", 0) < tick:
                c.intent = None
            sleeping = self.asleep(c)
            hr, tr = env.hunger_rate, env.thirst_rate
            if sleeping or c.in_care_until > tick:
                hr, tr = max(1, hr // 2), max(1, tr // 2)
            c.hunger = min(SCALE, c.hunger + hr)
            c.thirst = min(SCALE, c.thirst + tr)
            shelter = self.sheltered(c)
            # heat: outdoors follows the weather; villages and buildings hold warmth; a wood fire adds more
            if shelter and sleeping and c.heat < 560 and tick >= c.warm_until and c.inventory[Resource.WOOD] > 0:
                c.inventory[Resource.WOOD] -= 1
                s.consumed[Resource.WOOD] += 1
                c.warm_until = tick + 36
            target = outdoor_temp(tick)
            if shelter:
                target = 520 + (110 if tick < c.warm_until else 0)
            if c.in_care_until > tick:
                target = 620
            rate = 6 if shelter else 3
            c.heat = clamp(c.heat + max(-rate, min(rate, target - c.heat)))
            wounded = c.wound_until > 0
            wealth = net_wealth(s, c)
            # stress
            d = 0
            d += c.hunger > 600
            d += c.thirst > 600
            d += c.heat < 300
            d += 2 if wounded else 0
            d += wealth < 10
            d += c.energy < 200
            d += 1 if (c.debt > 0 and tick - c.debt_tick > TICKS_PER_DAY) else 0
            if c.hunger < 400 and c.thirst < 400 and c.heat >= 400 and not wounded:
                d -= 2 if (sleeping or shelter) else 1
            c.stress = clamp(c.stress + d)
            if tick % 24 == 0 and c.reputation < 500:
                c.reputation += 1  # a good name is slowly rebuilt
            # survival counters
            c.starving = c.starving + 1 if c.hunger >= 800 else max(0, c.starving - 2)
            c.parched = c.parched + 1 if c.thirst >= 800 else max(0, c.parched - 2)
            c.exposed = c.exposed + 1 if c.heat < 150 else max(0, c.exposed - 2)
            # damage
            dmg = 0
            if c.hunger >= 900:
                dmg += 3 if c.hunger >= SCALE else 1
            if c.thirst >= 900:
                dmg += 5
            if c.energy == 0:
                dmg += 1
            if wounded:
                dmg += 3
            if c.stress >= 900:
                dmg += 1
            if c.heat < 150:
                dmg += 2
            if dmg:
                c.health = max(0, c.health - dmg)
            elif c.hunger < 500 and c.thirst < 500:
                c.health = min(SCALE, c.health + (6 if c.in_care_until > tick else 2))
            # collapse from exhaustion / illness creates a rescue case
            if 0 < c.health < 150 and not wounded and tick - c.last_collapse > TICKS_PER_DAY:
                c.last_collapse = tick
                self.injure(c, "collapsed", sink)
                wounded = True
            # death criteria
            cause = ""
            if c.starving >= STARVE_DAYS * TICKS_PER_DAY and wealth < MEAL_PRICE:
                cause = "starvation"
            elif c.parched >= TICKS_PER_DAY:
                cause = "dehydration"
            elif c.exposed >= TICKS_PER_DAY // 2:
                cause = "exposure"
            elif (c.wound_until > 0 and tick >= c.wound_until and c.in_care_until <= tick) or c.health == 0:
                if c.thirst >= 900 and c.thirst >= c.hunger:
                    cause = "dehydration"
                elif c.hunger >= 900:
                    cause = "starvation"
                elif c.heat < 150:
                    cause = "exposure"
                else:
                    cause = "bled_out" if wounded else "collapse"
            if cause:
                self.kill(c, cause, sink)
        self.jail_upkeep(sink)

    def injure(self, c: Citizen, how: str, sink: EventSink, by: Citizen | None = None) -> None:
        s = self.s
        if not c.alive or c.wound_until > 0:
            return
        c.wound_until = s.tick + RESCUE_WINDOW
        c.plan = None
        c.stress = clamp(c.stress + 200)
        sink.emit("citizen_injured", citizen_id=c.id, how=how, deadline=c.wound_until, **({"by": by.id} if by else {}))
        near = self.bystanders(c.pos, exclude=(c.id,), radius=6)
        self.add_news("injured", c.pos, near + [c], who=c.id, how=how)
        self.file_report("medical", victim=c.id, suspect=None, pos=c.pos, delay=3)

    def rescue_plan(self, helper: Citizen, victim: Citizen) -> Plan | None:
        hosp = self.nearest_place(victim, "hospital")
        if hosp is None or not victim.alive or victim.carried_by is not None:
            return None
        path = self.planner.route(helper, victim.pos)
        if path is None:
            return None
        deliver = Plan(Action.RESCUE, "rescue_deliver", 2 * SCALE, hosp.pos, place_id=hosp.id, target_id=victim.id)
        return Plan(Action.RESCUE, "rescue_pickup", 2 * SCALE, victim.pos, path, target_id=victim.id, then=deliver)

    def rescue_scan(self, sink: EventSink) -> None:
        """Bystanders who come across a wounded person decide for themselves: help, walk on, or exploit."""
        s, tick = self.s, self.s.tick
        claimed = {c.plan.target_id for c in s.citizens if c.alive and c.plan is not None and c.plan.action is Action.RESCUE}
        for v in s.citizens:
            if not v.alive or v.wound_until == 0 or v.carried_by is not None or v.in_care_until > tick or v.id in claimed:
                continue
            for a in self.bystanders(v.pos, exclude=(v.id,), radius=5):
                if not self.free(a) or a.hunger >= 900 or a.thirst >= 900:
                    continue
                if (a.plan is not None and a.plan.action is Action.RESCUE) or tick - a.decided.get(v.id, -999) < 30:
                    continue
                choice = self.choose_toward_wounded(a, v)
                if choice == "wait":  # the AI chooser has the question; check again next tick
                    continue
                a.decided[v.id] = tick
                if len(a.decided) > 12:
                    a.decided.pop(next(iter(a.decided)))
                if choice == "help":
                    plan = self.rescue_plan(a, v)
                    if plan is not None:
                        a.plan = plan
                        claimed.add(v.id)
                        sink.emit("rescue_started", helper=a.id, victim=v.id)
                        self.bump(v, a, aff=60, trust=40)
                        break
                elif choice == "loot":
                    if manhattan(s, a.pos, v.pos) <= 2 and v.credits > 0:
                        self.commit_crime(a, v, "looting", sink)
                        break
                else:
                    sink.emit("passed_by", citizen_id=a.id, victim=v.id)
                    self.bump(v, a, aff=-30, trust=-40)
        for v in s.citizens:  # drop captives whose carrier is gone
            if v.carried_by is not None:
                h = s.citizens[v.carried_by]
                if not h.alive or h.plan is None or h.plan.action is not Action.RESCUE:
                    v.carried_by = None

    def choose_toward_wounded(self, a: Citizen, v: Citizen) -> str:
        """The person's own call. An AI-proposed intent about this victim wins; otherwise a utility of conscience,
        affection, standing and their own needs decides."""
        if a.intent and a.intent.get("target") == v.id and a.intent.get("kind") in ("help", "ignore", "loot"):
            k = a.intent["kind"]
            a.intent = None
            return k
        if a.role in (Role.DOCTOR, Role.POLICE):
            return "help"
        opts = ["help", "ignore"] + (["loot"] if v.credits > 8 and manhattan(self.s, a.pos, v.pos) <= 2 else [])
        state, key = self.consult(a, v, "wounded", opts)
        if state == "wait":
            return "wait"
        if state == "choice" and key in opts:
            return key
        aff = a.relations[v.id].affinity if v.id in a.relations else 0
        score = (a.traits.compassion * 2 + max(0, aff) // 8 + (v.reputation - 500) // 25 + a.reputation // 25
                 - (a.hunger + a.thirst) // 25 - (100 - a.traits.morality) // 2)
        if self.s.society_version and a.home == v.home:
            score += (a.loyalty - 500) // 20
        if score >= 80:
            return "help"
        if self.desperation(a) >= 55 and a.traits.morality < 40 and v.credits > 8:
            return "loot"
        return "ignore"

    def follow_carried(self) -> None:
        for v in self.s.citizens:
            if v.carried_by is not None:
                h = self.s.citizens[v.carried_by]
                if h.alive:
                    v.pos = h.pos

    def pickup(self, helper: Citizen, victim: Citizen) -> bool:
        if not victim.alive or victim.wound_until == 0 or victim.carried_by not in (None, helper.id):
            return False
        victim.carried_by = helper.id
        victim.pos = helper.pos
        return True

    def admit(self, helper: Citizen, victim: Citizen, place, sink: EventSink) -> None:  # noqa: ANN001
        s, tick = self.s, self.s.tick
        victim.carried_by = None
        victim.pos = place.pos
        victim.in_care_until = tick + 48
        doctors = [d for d in s.citizens if d.alive and d.role is Role.DOCTOR]
        near = [d for d in doctors if manhattan(s, d.pos, place.pos) <= 6]
        victim.treat_at = tick + (4 if near else 12 if doctors else 10 ** 9)
        sink.emit("admitted", citizen_id=victim.id, helper=helper.id, place_id=place.id)
        if helper.id != victim.id:
            helper.reputation = clamp(helper.reputation + 60)
            helper.stress = clamp(helper.stress - 40)
            self.bump(victim, helper, aff=250, trust=200, fam=30)
            self.bump(helper, victim, aff=80, trust=40, fam=30)
            sink.emit("rescued", helper=helper.id, victim=victim.id, minutes_left=(victim.wound_until - tick) * 5)
            self.add_news("rescue", place.pos, self.bystanders(place.pos, radius=6), helper=helper.id, who=victim.id)

    def hospital_tick(self, sink: EventSink) -> None:
        s, tick = self.s, self.s.tick
        for v in s.citizens:
            if not v.alive:
                continue
            if v.treat_at and tick >= v.treat_at and v.wound_until > 0:
                v.wound_until = 0
                v.health = clamp(v.health + 250)
                v.treat_at = 0
                home = s.settlements[v.home]
                fee = min(v.credits, 15)
                v.credits -= fee
                home.treasury += fee
                docs = [d for d in s.citizens if d.alive and d.role is Role.DOCTOR and manhattan(s, d.pos, v.pos) <= 8]
                if docs:
                    d = min(docs, key=lambda x: (manhattan(s, x.pos, v.pos), x.id))
                    pay = min(WAGE[Role.DOCTOR], home.treasury)
                    home.treasury -= pay
                    d.credits += pay
                    d.reputation = clamp(d.reputation + 5)
                sink.emit("treated", citizen_id=v.id, fee=fee)
            if v.in_care_until and tick >= v.in_care_until:
                v.in_care_until = 0

    def rescue_step(self, c: Citizen, plan: Plan, sink: EventSink, fail, complete) -> None:  # noqa: ANN001
        s = self.s
        v = s.citizens[plan.target_id] if plan.target_id is not None else None
        if v is None or not v.alive:
            fail(c, "victim_gone", sink)
            return
        if plan.purpose == "rescue_pickup":
            if manhattan(s, c.pos, v.pos) > 1 or not self.pickup(c, v):
                fail(c, "cannot_reach_victim", sink)
                return
            sink.emit("carrying", helper=c.id, victim=v.id)
            complete(c, sink)
        else:
            self.admit(c, v, self.place(plan.place_id), sink)
            complete(c, sink)

    def tick_accidents(self, sink: EventSink) -> None:
        s = self.s
        for c in s.citizens:
            if c.alive and c.wound_until == 0 and c.plan is not None and c.plan.action in (Action.GATHER, Action.REPAIR):
                if s.rng.below(4500) == 0:
                    c.health = max(1, c.health - 120)
                    self.injure(c, "accident", sink)

