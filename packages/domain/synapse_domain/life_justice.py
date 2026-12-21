"""Life mechanics: justice."""
from __future__ import annotations

from .clock import is_day
from .events import EventSink
from .metrics import wealth as net_wealth
from .model import SCALE, Action, Citizen, Plan, Resource, Role
from .life_common import SENTENCE, REP_HIT, SERVICE_PLANS, manhattan, clamp

class JusticeLife:
    def jail_upkeep(self, sink: EventSink) -> None:
        s, tick = self.s, self.s.tick
        for c in s.citizens:
            if not c.alive or c.jailed_until <= 0:
                continue
            if tick >= c.jailed_until:
                c.jailed_until = 0
                sink.emit("released", citizen_id=c.id)
                continue
            if tick % 36 == 0:  # the station feeds prisoners from the town stores
                st = s.settlements[c.home]
                for r, cut in ((Resource.FOOD, 300), (Resource.WATER, 250)):
                    if st.storage[r] > 0:
                        st.storage[r] -= 1
                        s.consumed[r] += 1
                        if r is Resource.FOOD:
                            c.hunger = max(0, c.hunger - cut)
                        else:
                            c.thirst = max(0, c.thirst - cut)

    def file_report(self, kind: str, victim: int, suspect: int | None, pos: int, delay: int = 4, amount: int = 0) -> dict | None:
        s = self.s
        for r in s.reports:  # one open case per victim and kind
            if r["kind"] == kind and r["victim"] == victim and r["status"] in ("open", "assigned"):
                if suspect is not None and r.get("suspect") is None:
                    r["suspect"] = suspect
                return None
        r = {"id": s.next_id, "tick": s.tick, "at": s.tick + delay, "kind": kind, "victim": victim, "suspect": suspect,
             "pos": pos, "status": "open", "officer": None, "amount": amount}
        s.next_id += 1
        s.reports.append(r)
        if len(s.reports) > 80:
            live = [x for x in s.reports if x["status"] in ("open", "assigned")]
            old = [x for x in s.reports if x["status"] not in ("open", "assigned")][-40:]
            s.reports = sorted(live + old, key=lambda x: x["id"])
        return r

    def _dispatchable(self, c: Citizen) -> bool:
        if not self.free(c) or c.hunger >= 900 or c.thirst >= 900:
            return False
        return c.plan is None or c.plan.purpose not in SERVICE_PLANS

    def dispatch(self, sink: EventSink) -> None:
        """Send the nearest free doctor to a medical case and the nearest free officer to a crime. Emergency
        services are on call at night: they wake for a case."""
        s, tick = self.s, self.s.tick
        for r in s.reports:
            if r["status"] == "assigned":
                o = s.citizens[r["officer"]] if r["officer"] is not None else None
                if o is None or not o.alive or o.plan is None or o.plan.purpose not in SERVICE_PLANS:
                    r["status"] = "open"
                    r["officer"] = None
                if tick - r["tick"] > 220:
                    r["status"] = "cold"
                continue
            if r["status"] != "open":
                continue
            if tick - r["tick"] > 220:
                r["status"] = "cold"
                continue
            if tick < r["at"]:
                continue
            medical = r["kind"] == "medical"
            if medical:
                v = s.citizens[r["victim"]]
                if not v.alive or v.wound_until == 0:
                    r["status"] = "closed"
                    continue
            want = Role.DOCTOR if medical else Role.POLICE
            pool = [c for c in s.citizens if c.role is want and self._dispatchable(c)]
            if not pool:
                continue
            o = min(pool, key=lambda c: (manhattan(s, c.pos, r["pos"]), c.id))
            if medical:
                plan = self.rescue_plan(o, s.citizens[r["victim"]])
            else:
                path = self.planner.route(o, r["pos"])
                plan = None if path is None else Plan(Action.PATROL, "respond", 2 * SCALE, r["pos"], path, target_id=r.get("suspect"))
            if plan is None:
                continue
            o.plan = plan
            o.intent = None
            r["status"] = "assigned"
            r["officer"] = o.id
            sink.emit("dispatched", officer=o.id, case=r["id"], kind=r["kind"])

    def desperation(self, a: Citizen) -> int:
        need = max(a.hunger, a.thirst) // 10
        broke = 100 if a.credits < 10 else 40 if a.credits < 40 else 0
        return clamp((need * 5 + broke * 3 + a.stress // 10 * 2) // 10, 0, 100)

    def crime_tick(self, sink: EventSink) -> None:
        s, tick = self.s, self.s.tick
        police = [p for p in s.citizens if p.alive and p.role is Role.POLICE and self.free(p) and not self.asleep(p)]
        for a in s.citizens:
            if not a.alive or (tick + a.id) % 4 != 0 or not self.free(a) or a.role is Role.POLICE:
                continue
            if self.asleep(a) and a.intent is None:
                continue
            forced = a.intent if a.intent and a.intent.get("kind") in ("steal", "mug", "murder") else None
            best = None
            for v in s.citizens:
                if v.id == a.id or not v.alive or v.jailed_until > tick or v.in_care_until > tick or v.carried_by is not None:
                    continue
                if v.role is Role.POLICE or manhattan(s, a.pos, v.pos) > 2:
                    continue
                if forced and forced.get("target") not in (None, v.id):
                    continue
                aw, vw = net_wealth(s, a), net_wealth(s, v)
                if not forced and vw < max(30, aw * 3 // 2 + 15):
                    continue
                key = (-vw, v.id)
                if best is None or key < best[0]:
                    best = (key, v, vw, aw)
            if best is None:
                continue
            _, v, vw, aw = best
            if forced is None and s.decision_ttl > 0:
                des = self.desperation(a)
                rel = a.relations.get(v.id)
                grudge = max(0, -rel.affinity) // 20 if rel else 0
                if des >= 30 or grudge >= 25 or a.traits.morality <= 45:  # a real motive exists: the person decides
                    state, key = self.consult(a, v, "opportunity", ["refrain", "theft", "mugging", "murder"])
                    if state == "wait":
                        continue
                    if state == "choice":
                        if key in ("theft", "mugging", "murder"):
                            if key == "murder" and des < 50 and grudge < 25 and a.traits.aggression < 60:
                                key = "mugging"  # killing needs more than a mild need
                            a.intent = None
                            self.commit_crime(a, v, key, sink)
                        continue
            kind = self.crime_decision(a, v, vw, aw, police, forced)
            if kind is None:
                continue
            a.intent = None
            self.commit_crime(a, v, kind, sink)

    def crime_decision(self, a: Citizen, v: Citizen, vw: int, aw: int, police: list[Citizen], forced) -> str | None:  # noqa: ANN001
        s = self.s
        des = self.desperation(a)
        envy = min(40, (vw - aw) // 4)
        fear = 90 if any(manhattan(s, p.pos, a.pos) <= 10 for p in police) else 0
        rel = a.relations.get(v.id)
        grudge = max(0, -rel.affinity) // 20 if rel else 0
        score = (des * 3 + (100 - a.traits.morality) * 2 + a.traits.aggression + envy + grudge
                 - a.reputation // 10 - fear - (rel.affinity // 30 if rel and rel.affinity > 0 else 0))
        if s.society_version and a.home == v.home:
            score -= max(0, a.loyalty - 500) // 20
        if forced:  # an AI-proposed intent still needs a real motive: need, rivalry or a weak conscience
            if des < 30 and grudge < 25 and a.traits.morality > 45:
                return None
            return {"steal": "theft", "mug": "mugging", "murder": "murder"}[forced["kind"]]
        if score < 380 or s.rng.below(100) >= min(60, (score - 380) // 3 + 8):
            return None
        alone = not self.bystanders(a.pos, exclude=(a.id, v.id), radius=6)
        if score >= 480 and a.traits.aggression >= 55 and a.stress >= 600 and (alone or score >= 540):
            return "murder"
        return "mugging" if score >= 440 else "theft"

    def commit_crime(self, a: Citizen, v: Citizen, kind: str, sink: EventSink) -> None:
        s = self.s
        pos = v.pos
        wit = [w for w in self.bystanders(pos, exclude=(a.id, v.id), radius=6) if self.free(w) or self.wounded(w)]
        victim_knows = True
        if kind == "theft":
            amount = min(v.credits, max(5, v.credits * 35 // 100))
            victim_knows = s.rng.below(100) < 50
        elif kind in ("mugging", "looting"):
            amount = v.credits * 70 // 100
        else:
            amount = v.credits
        v.credits -= amount
        a.credits += amount
        a.crimes += 1
        a.stress = clamp(a.stress + 30 + a.traits.morality // 2)
        v.stress = clamp(v.stress + 250)
        if kind == "mugging" and s.rng.below(100) < 55:
            v.health = max(1, v.health - 150)
            self.injure(v, "mugged", sink, by=a)
        if kind == "murder":
            self.kill(v, "murdered", sink, killer=a)
        sink.emit("crime", kind=kind, criminal=a.id, victim=v.id, amount=amount, witnesses=len(wit), pos=pos)
        recognised = [w for w in wit if s.rng.below(100) < (85 if w.role is Role.POLICE else 55)]
        known = (victim_knows and v.alive) or bool(recognised)
        for w in wit:
            if w in recognised:
                self.bump(w, a, aff=-120, trust=-150)
            w.stress = clamp(w.stress + 80)
        if v.alive and victim_knows:
            self.bump(v, a, aff=-700, trust=-500, fam=40)
        self.add_news("crime", pos, wit + ([v] if v.alive else []), crime=kind, who=a.id if known else None, victim=v.id)
        if known:
            a.reputation = clamp(a.reputation - REP_HIT[kind])
            a.wanted = True
            delay = 0 if any(w.role is Role.POLICE for w in recognised) else s.rng.between(2, 8)
            self.file_report("crime", victim=v.id, suspect=a.id, pos=pos, delay=delay, amount=amount)
        elif kind == "murder":  # nobody saw: the body is found later and the case starts cold
            self.file_report("crime", victim=v.id, suspect=None, pos=pos, delay=72, amount=amount)

    def arrest(self, officer: Citizen, suspect: Citizen, sink: EventSink) -> None:
        s, tick = self.s, self.s.tick
        station = self.nearest_place(officer, "police")
        kind = "theft"
        for r in s.reports:
            if r["kind"] == "crime" and r.get("suspect") == suspect.id and r["status"] in ("open", "assigned"):
                if not s.citizens[r["victim"]].alive:
                    kind = "murder"
                elif r["amount"] >= 30 and kind != "murder":
                    kind = "mugging"
        sentence = SENTENCE[kind]
        home = s.settlements[suspect.home]
        lawyers = [x for x in s.citizens if x.alive and x.role is Role.LAWYER and is_day(tick)]
        if lawyers:  # a hearing: the defender argues for a lighter sentence and is paid from the town purse
            sentence = sentence * 3 // 4
            fee = min(6, home.treasury)
            home.treasury -= fee
            lawyers[0].credits += fee
        suspect.jailed_until = tick + sentence
        suspect.plan = None
        suspect.wanted = False
        suspect.intent = None
        suspect.stress = clamp(suspect.stress + 100)
        suspect.reputation = clamp(suspect.reputation - 50)
        if station is not None:
            suspect.pos = station.pos
        for r in s.reports:  # restitution to the victim (or the victim's town if they died)
            if r["kind"] == "crime" and r.get("suspect") == suspect.id and r["status"] in ("open", "assigned"):
                r["status"] = "closed"
                vic = s.citizens[r["victim"]]
                back = min(suspect.credits, r["amount"])
                suspect.credits -= back
                if vic.alive:
                    vic.credits += back
                    self.bump(vic, officer, aff=150, trust=150)
                else:
                    s.settlements[vic.home].treasury += back
        officer.reputation = clamp(officer.reputation + 30)
        sink.emit("arrested", officer=officer.id, suspect=suspect.id, sentence=sentence)
        self.add_news("arrest", suspect.pos, self.bystanders(officer.pos, radius=8), who=suspect.id, officer=officer.id)

    def pursue_step(self, c: Citizen, plan: Plan, sink: EventSink, step) -> None:  # noqa: ANN001
        """Officer chasing a named suspect."""
        s = self.s
        sus = s.citizens[plan.target_id] if plan.target_id is not None else None
        if sus is None or not sus.alive or sus.jailed_until > s.tick or sus.in_care_until > s.tick:
            c.plan = None
            return
        if sus.wound_until > 0:  # an injured suspect is a patient first: carry them to hospital, charge later
            c.plan = self.rescue_plan(c, sus)
            return
        if manhattan(s, c.pos, sus.pos) <= 1:
            self.arrest(c, sus, sink)
            c.plan = None
            return
        plan.progress += 1
        if plan.progress > 160:
            c.plan = None
            return
        if not plan.path or plan.progress % 3 == 0:
            path = self.planner.route(c, sus.pos)
            if path is None:
                c.plan = None
                return
            plan.path = path
            plan.destination = sus.pos
        step(c, plan, sink)

    def arrive_at_scene(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        """Officer reached the crime scene: question witnesses, then pursue the named suspect (or close cold)."""
        s = self.s
        case = next((r for r in s.reports if r["officer"] == c.id and r["status"] == "assigned"), None)
        if case is None:
            c.plan = None
            return
        sus_id = case.get("suspect")
        if sus_id is None:
            plan.work_left = plan.work_left or 10
            plan.work_left -= 1
            if plan.work_left > 0:
                return
            for w in self.bystanders(case["pos"], radius=7):
                for n in w.news:
                    if n["kind"] == "crime" and n.get("who") is not None and n.get("victim") == case["victim"]:
                        case["suspect"] = n["who"]
            if case.get("suspect") is None:
                case["status"] = "cold"
                sink.emit("case_cold", officer=c.id, case=case["id"])
                c.plan = None
                return
            sus_id = case["suspect"]
        plan.purpose = "pursue"
        plan.target_id = sus_id
        plan.progress = 0

