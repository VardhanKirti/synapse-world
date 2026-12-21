"""Shared life-system rules and constants."""
from .model import SCALE, Role, WorldState

MEAL_PRICE = 7
SHOP_PRICE = 6
RESCUE_WINDOW = 120         # ticks (10 game hours) to get a wounded person to hospital
STARVE_DAYS = 2
WAGE = {Role.TEACHER: 5, Role.STUDENT: 1, Role.LAWYER: 6, Role.SHOPKEEPER: 4, Role.CHEF: 4, Role.BANKER: 7,
        Role.DOCTOR: 7, Role.POLICE: 7, Role.MEDIATOR: 4, Role.STEWARD: 4}
SENTENCE = {"theft": 72, "mugging": 144, "looting": 144, "murder": 576}
REP_HIT = {"theft": 80, "mugging": 150, "looting": 100, "murder": 400}
NEWS_MAX = 6
SERVICE_PLANS = ("respond", "pursue", "rescue_pickup", "rescue_deliver")


def manhattan(state: WorldState, a: int, b: int) -> int:
    w = state.map.width
    return abs(a % w - b % w) + abs(a // w - b // w)


def clamp(v: int, lo: int = 0, hi: int = SCALE) -> int:
    return lo if v < lo else hi if v > hi else v
