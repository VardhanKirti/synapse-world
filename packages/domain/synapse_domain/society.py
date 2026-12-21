"""Deterministic economic and civic institutions for newly generated worlds."""
from __future__ import annotations

from .clock import TICKS_PER_DAY
from .events import EventSink
from .model import Citizen, Resource, Role, WorldState

BUSINESS_KINDS = {"shop", "restaurant"}
CIVIC_ROLES = {Role.TEACHER, Role.LAWYER, Role.BANKER, Role.DOCTOR, Role.POLICE,
               Role.CHEF, Role.SHOPKEEPER, Role.STUDENT}


def initialize_citizen(c: Citizen) -> None:
    traits = c.traits
    c.ambition = max(
        ((traits.thrift, "financial security"), (traits.compassion, "community service"),
         (traits.diligence, "career advancement"), (traits.sociability, "social belonging")),
        key=lambda item: item[0],
    )[1]
    c.savings_target = 30 + traits.thrift
    c.career_goal = c.role.value if c.role != Role.STUDENT else "teacher"
    c.loyalty = 300 + traits.morality * 4


def work_motivation(c: Citizen) -> int:
    if c.ambition == "financial security" and c.credits < c.savings_target:
        return 80
    if c.ambition == "career advancement":
        return 50 + c.skill // 20
    return 0


def record_income(s: WorldState, c: Citizen, amount: int, sink: EventSink) -> None:
    if not s.society_version or amount <= 0:
        return
    home = s.settlements[c.home]
    # Income is already credited by the caller. Tax transfers existing credits.
    tax = min(c.credits, amount * home.policy.get("tax_pct", 10) // 100)
    c.credits -= tax
    home.treasury += tax
    c.daily_earnings += amount - tax
    c.last_work_tick = s.tick
    s.bump("tax_revenue", tax)
    if tax:
        sink.emit("tax_paid", citizen_id=c.id, settlement_id=home.id, amount=tax)


def business_revenue(s: WorldState, place, worker: Citizen, amount: int, sink: EventSink) -> None:
    if not s.society_version:
        return
    place.revenue += amount
    if place.owner_id is not None and place.owner_id != worker.id:
        owner = s.citizens[place.owner_id]
        royalty = min(worker.credits, amount // 3) if owner.alive else 0
        worker.credits -= royalty
        owner.credits += royalty
        record_income(s, owner, royalty, sink)
        amount -= royalty
    record_income(s, worker, amount, sink)


def _election(s: WorldState, settlement, residents: list[Citizen], sink: EventSink) -> None:
    candidates = sorted(residents, key=lambda c: (-(c.reputation + c.skill), c.id))[:3]
    if not candidates:
        return
    votes = {c.id: 0 for c in candidates}
    for voter in residents:
        def preference(candidate):
            bond = voter.relations.get(candidate.id)
            return (candidate.reputation + (bond.trust + bond.affinity if bond else 0)
                    + voter.traits.compassion * candidate.traits.compassion // 20,
                    -candidate.id)
        votes[max(candidates, key=preference).id] += 1
    winner = max(candidates, key=lambda c: (votes[c.id], -c.id))
    settlement.policy["leader_id"] = winner.id
    settlement.policy["tax_pct"] = 5 + winner.traits.compassion // 5
    settlement.policy["relief_pct"] = 4 + winner.traits.compassion // 10
    sink.emit("leader_elected", settlement_id=settlement.id, citizen_id=winner.id,
              votes=votes[winner.id], turnout=len(residents))
    sink.emit("law_enacted", settlement_id=settlement.id, citizen_id=winner.id,
              tax_pct=settlement.policy["tax_pct"], relief_pct=settlement.policy["relief_pct"])


def daily_society(s: WorldState, sink: EventSink) -> None:
    if not s.society_version:
        return
    if s.tick == 0:
        for c in s.citizens:
            initialize_citizen(c)
        return
    # Withdraw only when basic needs or a loan repayment require cash.
    for citizen in s.citizens:
        if citizen.alive and citizen.savings and citizen.credits < 12 and (citizen.hunger > 400 or citizen.thirst > 400):
            amount = min(citizen.savings, 12 - citizen.credits)
            citizen.savings -= amount
            citizen.credits += amount
            sink.emit("savings_withdrawn", citizen_id=citizen.id, amount=amount)
    if s.tick % TICKS_PER_DAY:
        return
    day = s.tick // TICKS_PER_DAY
    for st in s.settlements:
        residents = [c for c in s.citizens if c.alive and c.home == st.id]
        if not residents:
            continue
        leader = st.policy.get("leader_id", -1)
        if day % 7 == 1 or not any(c.id == leader for c in residents):
            _election(s, st, residents, sink)
        st.policy["public_opinion"] = sum(max(0, 1000 - c.stress) for c in residents) // len(residents)
        st.policy["unemployment"] = sum(c.last_work_tick < s.tick - TICKS_PER_DAY for c in residents) * 100 // len(residents)
        # Public relief is paid from actual treasury cash to the most vulnerable.
        budget = st.treasury * st.policy.get("relief_pct", 5) // 100
        for c in sorted(residents, key=lambda c: (c.credits, c.id)):
            if c.credits + c.savings < 12 and budget:
                amount = min(12 - c.credits, budget)
                c.credits += amount
                st.treasury -= amount
                budget -= amount
                s.bump("public_spending", amount)
                c.loyalty = min(1000, c.loyalty + 10)
                sink.emit("public_relief", settlement_id=st.id, citizen_id=c.id, amount=amount)
            c.days_unemployed = c.days_unemployed + 1 if c.last_work_tick < s.tick - TICKS_PER_DAY else 0
            c.daily_earnings = 0
            if c.debt == 0 and c.credits > 35 and c.traits.thrift >= 40:
                amount = (c.credits - 35) * c.traits.thrift // 200
                if amount:
                    c.credits -= amount
                    c.savings += amount
                    sink.emit("savings_deposited", citizen_id=c.id, amount=amount)
            if c.ambition == "financial security" and c.savings >= c.savings_target:
                sink.emit("savings_goal_reached", citizen_id=c.id, amount=c.savings)
                c.savings_target += 25
            if c.role == Role.STUDENT and c.skill >= 400:
                schools = [p for p in s.places if p.kind == "school" and p.settlement_id == st.id]
                if schools:
                    c.role, c.workplace, c.career_goal = Role.TEACHER, schools[0].id, "teacher"
                    sink.emit("career_changed", citizen_id=c.id, role=c.role.value)
            # Grudges and loyalty respond to actual social history.
            if c.relations:
                sentiment = sum(r.affinity for r in c.relations.values()) // len(c.relations)
                c.loyalty = max(0, min(1000, c.loyalty + sentiment // 100))
        for place in s.places:
            if place.settlement_id != st.id or place.kind not in BUSINESS_KINDS:
                continue
            if place.owner_id is not None and s.citizens[place.owner_id].alive:
                continue
            operators = [c for c in residents if c.workplace == place.id and c.credits >= 20]
            if operators:
                owner = max(operators, key=lambda c: (c.traits.thrift, -c.id))
                owner.credits -= 20
                st.treasury += 20
                place.owner_id = owner.id
                sink.emit("business_opened", citizen_id=owner.id, place_id=place.id,
                          settlement_id=st.id, cost=20)
    # Shared scarcity strains relations; successful exchange restores them.
    for index, first in enumerate(s.settlements):
        for second in s.settlements[index + 1:]:
            scarcity = any(first.storage[r] < 30 and second.storage[r] < 30
                           for r in (Resource.FOOD, Resource.WATER))
            if scarcity:
                for a, b in ((first, second), (second, first)):
                    key = f"relation_{b.id}"
                    a.policy[key] = max(-100, a.policy.get(key, 0) - 10)
                sink.emit("settlement_rivalry", settlement_id=first.id, partner_id=second.id,
                          relation=first.policy[f"relation_{second.id}"])
    # Trade between settlements redistributes supplies, with payment conserving credits.
    for buyer in s.settlements:
        for resource in (Resource.FOOD, Resource.WATER):
            if buyer.storage[resource] >= 30:
                continue
            suppliers = [st for st in s.settlements if st.id != buyer.id and st.storage[resource] > 60]
            if not suppliers:
                continue
            seller = max(suppliers, key=lambda st: (st.storage[resource], -st.id))
            relation = buyer.policy.get(f"relation_{seller.id}", 0)
            price = max(1, seller.prices[resource] * (100 + max(0, -relation)) // 100)
            qty = min(10, buyer.treasury // max(1, price), seller.storage[resource] - 60)
            if qty <= 0:
                continue
            seller.storage[resource] -= qty
            buyer.storage[resource] += qty
            seller.treasury += qty * price
            buyer.treasury -= qty * price
            key = f"trade_{seller.id}"
            buyer.policy[key] = buyer.policy.get(key, 0) + qty
            for a, b in ((buyer, seller), (seller, buyer)):
                relation_key = f"relation_{b.id}"
                a.policy[relation_key] = min(100, a.policy.get(relation_key, 0) + qty)
            sink.emit("settlement_trade", settlement_id=buyer.id, partner_id=seller.id,
                      resource=resource.value, quantity=qty, credits=qty * price)
