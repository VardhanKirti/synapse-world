"""Life mechanics: work."""
from __future__ import annotations

from .clock import phase
from .events import EventSink
from .model import Citizen, Plan, Resource, Role
from .life_common import MEAL_PRICE, SHOP_PRICE, WAGE, manhattan, clamp

class WorkLife:
    def work_step(self, c: Citizen, plan: Plan, sink: EventSink) -> None:
        s, tick = self.s, self.s.tick
        pl = self.place(plan.place_id)
        if pl is None or phase(tick) not in ("work", "wake") or plan.work_left <= 0:
            c.plan = None
            return
        plan.work_left -= 1
        if (tick + c.id) % 12 == 0:
            c.work_streak += 1
            mult = 1000 + min(400, c.work_streak * 4) + c.skill // 4
            home = s.settlements[pl.settlement_id]
            pay = min(WAGE.get(c.role, 0) * mult // 1000, home.treasury)
            if pay > 0:
                home.treasury -= pay
                c.credits += pay
                s.bump("wages_paid", pay)
                sink.emit("earned_wage", citizen_id=c.id, place_id=pl.id, amount=pay)
                from .society import record_income
                record_income(s, c, pay, sink)
            if c.reputation < 700:
                c.reputation += 1
        if (tick + c.id) % 6 == 0 and c.role is Role.STUDENT:
            taught = any(t.alive and t.role is Role.TEACHER and manhattan(s, t.pos, pl.pos) <= 3 for t in s.citizens)
            c.skill = clamp(c.skill + (6 if taught else 1))

    def service_step(self, c: Citizen, plan: Plan, sink: EventSink, fail) -> bool:  # noqa: ANN001
        """Use a place (meal, shop, loan, repay). Returns True when the service completed."""
        s = self.s
        pl = self.place(plan.place_id)
        if pl is None or not self.is_open(pl):
            fail(c, "closed", sink)
            return False
        home = s.settlements[pl.settlement_id]
        worker = min(self.staff_present(pl), key=lambda x: x.id)
        purpose = plan.purpose
        if purpose == "meal":
            if c.credits < MEAL_PRICE or home.storage[Resource.FOOD] < 1 or (s.society_version and home.storage[Resource.WATER] < 1):
                fail(c, "cannot_buy_meal", sink)
                return False
            home.storage[Resource.FOOD] -= 1
            s.consumed[Resource.FOOD] += 1
            if s.society_version:
                home.storage[Resource.WATER] -= 1
                s.consumed[Resource.WATER] += 1
                s.bump("meals_produced")
            c.credits -= MEAL_PRICE
            worker.credits += 4
            from .society import business_revenue
            business_revenue(s, pl, worker, 4, sink)
            home.treasury += MEAL_PRICE - 4
            c.hunger = max(0, c.hunger - 450)
            c.thirst = max(0, c.thirst - 200)
            c.stress = clamp(c.stress - 40)
            self.bump(c, worker, aff=6, fam=6, mutual=True)
            sink.emit("dined", citizen_id=c.id, place_id=pl.id)
        elif purpose == "shop":
            if (c.credits < SHOP_PRICE or home.storage[Resource.FOOD] < 1 or home.storage[Resource.WATER] < 1
                    or c.carried() + 2 > s.env.inventory_capacity):
                fail(c, "cannot_buy_goods", sink)
                return False
            for r in (Resource.FOOD, Resource.WATER):
                home.storage[r] -= 1
                c.inventory[r] += 1
            c.credits -= SHOP_PRICE
            worker.credits += 3
            from .society import business_revenue
            business_revenue(s, pl, worker, 3, sink)
            home.treasury += SHOP_PRICE - 3
            self.bump(c, worker, aff=4, fam=5, mutual=True)
            sink.emit("shopped", citizen_id=c.id, place_id=pl.id)
        elif purpose == "loan":
            if c.debt > 0 or c.reputation < 350 or home.treasury < 25:
                fail(c, "loan_refused", sink)
                return False
            home.treasury -= 25
            c.credits += 25
            c.debt = 30
            c.debt_tick = s.tick
            self.bump(c, worker, trust=30, fam=10, mutual=True)
            sink.emit("loan_granted", citizen_id=c.id, banker=worker.id, amount=25)
        elif purpose == "repay":
            if c.debt <= 0 or c.credits < c.debt:
                fail(c, "cannot_repay", sink)
                return False
            c.credits -= c.debt
            home.treasury += c.debt
            c.debt = 0
            c.reputation = clamp(c.reputation + 10)
            sink.emit("loan_repaid", citizen_id=c.id)
        return True

