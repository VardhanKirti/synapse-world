"""Life systems: vitals, survival, health care, crime and policing, social bonds and workplaces.

This module owns every rule that is about *people living together*; the engine calls into it once per tick.
All randomness comes from ``state.rng`` and all iteration is in citizen-id order, so a run is reproducible.

Survival rules
  hunger    rises every tick (half speed asleep).  starving = ticks with hunger >= 800.
  death by starvation  : starving >= 2 days AND the citizen cannot afford a meal (wealth < MEAL_PRICE)
  death by dehydration : thirst >= 800 for a full day
  death by exposure    : heat < 150 for half a day
  death by bleeding    : an untreated wound reaches its deadline (RESCUE_WINDOW ticks after the injury)
  health 0             : any damage source wore the body down
Wealth is credits + goods at fixed value.  It buys food and warmth, pays the hospital and the bank, and is
what some desperate people decide to take from others.
"""

from __future__ import annotations

from .clock import TICKS_PER_DAY, is_day, outdoor_temp, phase
from .events import EventSink
from .metrics import wealth as net_wealth
from .model import RESOURCES, SCALE, Action, Citizen, Plan, Relation, Resource, Role, WorldState

from .life_common import MEAL_PRICE, SHOP_PRICE, RESCUE_WINDOW, STARVE_DAYS, WAGE, SENTENCE, REP_HIT, NEWS_MAX, SERVICE_PLANS, manhattan, clamp
from .life_social import SocialLife
from .life_health import HealthLife
from .life_justice import JusticeLife
from .life_work import WorkLife


class Life(SocialLife, HealthLife, JusticeLife, WorkLife):
    def __init__(self, state: WorldState, planner) -> None:  # noqa: ANN001
        self.s = state
        self.planner = planner

    def wounded(self, c: Citizen) -> bool:
        return c.alive and c.wound_until > 0

    def asleep(self, c: Citizen) -> bool:
        return c.plan is not None and c.plan.purpose == "sleep"

    def free(self, c: Citizen) -> bool:
        """Able to act on their own this tick."""
        t = self.s.tick
        return c.alive and c.jailed_until <= t and c.carried_by is None and c.in_care_until <= t and c.wound_until == 0

    def place(self, pid: int | None):
        return self.s.places[pid] if pid is not None and 0 <= pid < len(self.s.places) else None

    def nearest_place(self, c: Citizen, kind: str):
        opts = [p for p in self.s.places if p.kind == kind]
        return min(opts, key=lambda p: (manhattan(self.s, c.pos, p.pos), p.id)) if opts else None

    def staff_present(self, place) -> list[Citizen]:  # noqa: ANN001
        s = self.s
        return [x for x in s.citizens if x.alive and x.workplace == place.id and manhattan(s, x.pos, place.pos) <= 3
                and x.jailed_until <= s.tick and x.wound_until == 0]

    def is_open(self, place) -> bool:  # noqa: ANN001
        return phase(self.s.tick) in ("work", "lunch", "wake") and bool(self.staff_present(place))

    def sheltered(self, c: Citizen) -> bool:
        s = self.s
        if c.jailed_until > s.tick or c.in_care_until > s.tick:
            return True
        return any(manhattan(s, c.pos, st.pos) <= 4 for st in s.settlements) or any(
            manhattan(s, c.pos, p.pos) <= 2 for p in s.places)














    DILEMMA_WINDOW = {"wounded": 200, "opportunity": 80}
    MAX_OPEN_DILEMMAS = 8

    def consult(self, a: Citizen, v: Citizen, kind: str, options: list[str]) -> tuple[str, str | None]:
        """Hand a real choice to the AI chooser. Returns ("wait", None) while the answer is pending, ("choice", key)
        once it has been given, or ("fallback", None) when delegation is off, busy or timed out, in which case the
        caller applies its own deterministic rule. The engine never blocks: an unanswered dilemma simply expires."""
        s = self.s
        if s.decision_ttl <= 0:
            return "fallback", None
        window = self.DILEMMA_WINDOW[kind]
        for d in reversed(s.dilemmas):
            if d["citizen"] == a.id and d["target"] == v.id and d["kind"] == kind and s.tick - d["tick"] < window:
                if d["status"] == "open":
                    return "wait", None
                if d["status"] in ("resolved", "used"):
                    d["status"] = "used"
                    return "choice", d["choice"]
                return "fallback", None
        if sum(1 for d in s.dilemmas if d["status"] == "open") >= self.MAX_OPEN_DILEMMAS:
            return "fallback", None
        s.dilemmas.append({"id": s.next_id, "tick": s.tick, "expires": s.tick + s.decision_ttl, "citizen": a.id,
                           "target": v.id, "kind": kind, "options": list(options), "status": "open", "choice": None, "reason": ""})
        s.next_id += 1
        if len(s.dilemmas) > 60:
            s.dilemmas = [d for d in s.dilemmas if d["status"] == "open"] + [d for d in s.dilemmas if d["status"] != "open"][-40:]
            s.dilemmas.sort(key=lambda d: d["id"])
        return "wait", None

    def expire_dilemmas(self, sink: EventSink) -> None:
        for d in self.s.dilemmas:
            if d["status"] == "open" and self.s.tick >= d["expires"]:
                d["status"] = "expired"
                sink.emit("dilemma_expired", id=d["id"], citizen_id=d["citizen"], dilemma=d["kind"])










        # an unnoticed theft: the thief gets away with it








