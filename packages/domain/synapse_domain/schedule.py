"""Daily routine: turns the clock phase into extra decision candidates.

Day is 06:00-18:00 and is work time.  Nobody works at night; the night is for dinner, company and sleep.
Doctors and police sleep like everyone else but are on call: ``Life.dispatch`` wakes the nearest one for an
emergency (this is the single, deliberate exception to "no work at night").

Candidates use the same integer utility scale as the needs in ``policy.Planner.decide`` so an urgent
thirst/hunger still beats the routine, and the routine beats generic labour.
"""

from __future__ import annotations

from .clock import hour_x10, meal_window, phase, ticks_until
from .life import MEAL_PRICE, SHOP_PRICE
from .model import SCALE, Action, Citizen, Plan, Resource, Role


def _nearest(planner, c: Citizen, kind: str):  # noqa: ANN001
    s = planner.state
    best = None
    for p in s.places:
        if p.kind != kind:
            continue
        key = (abs(p.pos % s.map.width - c.pos % s.map.width) + abs(p.pos // s.map.width - c.pos // s.map.width), p.id)
        if best is None or key < best[0]:
            best = (key, p)
    return best[1] if best else None


def _open(planner, place) -> bool:  # noqa: ANN001
    from .life import Life  # local import: avoids a cycle at module import time

    return Life(planner.state, planner).is_open(place)


def routine(planner, c: Citizen, Candidate, bias: int) -> list:  # noqa: ANN001, N803
    """Return the routine candidates for ``c`` right now (order values 10+ keep them after needs on ties)."""
    s = planner.state
    tick = s.tick
    ph = phase(tick)
    home = s.settlements[c.home]
    cands: list = []

    def go(action: Action, purpose: str, score: int, dest: int, work: int = 0, place_id: int | None = None,
           target: int | None = None):
        path = planner.route(c, dest)
        if path is None:
            return None
        return Plan(action, purpose, score, dest, path, work_left=work, place_id=place_id, target_id=target)

    # ---- free will proposed by the AI layer (validated by the engine, one-shot)
    it = c.intent
    if it and it.get("kind") == "approach" and it.get("target") is not None and 0 <= it["target"] < len(s.citizens):
        tgt = s.citizens[it["target"]]
        if tgt.alive:
            c.intent = None
            cands.append(Candidate(SCALE + 100, 9, "approach", lambda t=tgt: go(Action.REST, "social", SCALE + 100, t.pos, 18)))
    elif it and it.get("kind") == "visit" and it.get("place") is not None and 0 <= it["place"] < len(s.places):
        pl = s.places[it["place"]]
        c.intent = None
        cands.append(Candidate(SCALE + 100, 9, "visit", lambda p=pl: go(Action.REST, "visit", SCALE + 100, p.pos, 18, p.id)))

    # ---- sleep: 21:00-05:30 at home, warm
    if ph == "sleep" and c.hunger < 850 and c.thirst < 850:
        wake = ticks_until(tick, 55)
        cands.append(Candidate(720, 10, "sleep", lambda: go(Action.REST, "sleep", 720, home.pos, wake)))
    # ---- cold: get inside
    if c.heat < 250:
        cands.append(Candidate(800, 11, "shelter", lambda: go(Action.REST, "shelter", 800, home.pos, 12)))

    # ---- meals: lower the thresholds in the meal windows so people eat and drink on a rhythm
    if meal_window(tick):
        if c.inventory[Resource.FOOD] > 0 and c.hunger >= 150:
            cands.append(Candidate(c.hunger + 400, 1, "eat_meal", lambda: "eat"))
        elif c.inventory[Resource.FOOD] == 0 and c.hunger >= 250:
            sc = c.hunger + 250
            cands.append(Candidate(sc, 3, "meal_food", lambda sc=sc: planner.secure(c, Resource.FOOD, c.hunger, "secure_food", sc)))
        if c.inventory[Resource.WATER] > 0 and c.thirst >= 150:
            cands.append(Candidate(c.thirst + 400, 2, "drink_meal", lambda: "drink"))
        elif c.inventory[Resource.WATER] == 0 and c.thirst >= 250:
            sc = c.thirst + 250
            cands.append(Candidate(sc, 4, "meal_water", lambda sc=sc: planner.secure(c, Resource.WATER, c.thirst, "secure_water", sc)))

    # ---- lunch out: sociable people with money eat at a restaurant
    if ph == "lunch" and c.hunger >= 250 and c.credits >= MEAL_PRICE + 6 and c.traits.sociability >= 35 and c.workplace is None:
        r = _nearest(planner, c, "restaurant")
        if r is not None and _open(planner, r):
            cands.append(Candidate(c.hunger + 330, 12, "dine_out", lambda r=r: go(Action.SERVICE, "meal", c.hunger + 330, r.pos, 1, r.id)))

    # ---- shop for supplies on a working day
    if ph in ("work", "lunch") and c.inventory[Resource.FOOD] == 0 and c.hunger >= 200 and c.credits >= SHOP_PRICE + 8:
        sh = _nearest(planner, c, "shop")
        if sh is not None and _open(planner, sh):
            cands.append(Candidate(c.hunger + 200, 13, "shop", lambda sh=sh: go(Action.SERVICE, "shop", c.hunger + 200, sh.pos, 1, sh.id)))

    # ---- bank: borrow when broke and hungry, repay when comfortable
    if ph in ("work", "lunch") and c.credits < 8 and c.debt == 0 and c.reputation >= 350 and c.hunger >= 450:
        bk = _nearest(planner, c, "bank")
        if bk is not None and _open(planner, bk):
            cands.append(Candidate(c.hunger + 150, 14, "borrow", lambda bk=bk: go(Action.SERVICE, "loan", c.hunger + 150, bk.pos, 1, bk.id)))
    if ph in ("work", "lunch") and c.debt > 0 and c.credits >= c.debt + 30:
        bk = _nearest(planner, c, "bank")
        if bk is not None and _open(planner, bk):
            cands.append(Candidate(420, 15, "repay", lambda bk=bk: go(Action.SERVICE, "repay", 420, bk.pos, 1, bk.id)))

    # ---- work: only in daylight work hours, at the assigned building when the role has one
    if ph == "work":
        pl = s.places[c.workplace] if c.workplace is not None and c.workplace < len(s.places) else None
        if pl is not None:
            left = max(2, ticks_until(tick, 175))
            score = 480
            if s.society_version and pl.kind in ("police", "restaurant", "school") and sum(x.alive and x.workplace == pl.id for x in s.citizens) <= 2:
                # An unstaffed institution gets a modest priority boost while
                # citizens still prioritize severe hunger, thirst and exhaustion.
                if c.hunger < 550 and c.thirst < 550 and c.energy > 350 and not _open(planner, pl):
                    score += 100
            cands.append(Candidate(score, 16, "workplace", lambda pl=pl, left=left, score=score: go(Action.WORK, "work_place", score, pl.pos, left, pl.id)))
    # ---- commute home before dusk
    if ph == "commute":
        far = abs(home.pos % s.map.width - c.pos % s.map.width) + abs(home.pos // s.map.width - c.pos // s.map.width) > 4
        if far:
            cands.append(Candidate(600, 17, "commute", lambda: go(Action.REST, "commute_home", 600, home.pos, 1)))
    # ---- evening: dinner has been handled above; spend the rest of the evening among people
    if ph == "evening" and c.hunger < 700 and c.thirst < 700:
        cands.append(Candidate(380, 18, "socialise", lambda: go(Action.REST, "social", 380, home.pos, 30)))
    return cands


def work_allowed(c: Citizen, tick: int) -> bool:
    """Generic role labour (gathering, trading ...) is daytime only; needs are always allowed."""
    return phase(tick) in ("work", "lunch", "wake") or 60 <= hour_x10(tick) < 180
