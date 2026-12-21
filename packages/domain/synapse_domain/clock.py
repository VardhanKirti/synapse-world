"""Simulation clock. Tick 0 is 06:00 IST on day 1; one hour is 12 ticks, one day 288 ticks.

Only integer arithmetic is used so schedules are bit-for-bit reproducible.
"""

from __future__ import annotations

TICKS_PER_HOUR = 12
TICKS_PER_DAY = 24 * TICKS_PER_HOUR
START_HOUR = 6

# Outdoor temperature index (0..1000) for each clock hour: coldest ~03:00, warmest ~14:00.
OUTDOOR = (260, 250, 245, 245, 255, 275, 330, 400, 470, 540, 610, 670, 710, 735, 750, 740, 715, 670, 600, 520, 450, 390, 340, 300)


def minute_of_day(tick: int) -> int:
    return ((tick + START_HOUR * TICKS_PER_HOUR) % TICKS_PER_DAY) * 5  # 12 ticks/hour -> 5 minutes per tick


def hour_x10(tick: int) -> int:
    """Time of day in tenths of an hour (0..239)."""
    return minute_of_day(tick) // 6


def day_number(tick: int) -> int:
    return (tick + START_HOUR * TICKS_PER_HOUR) // TICKS_PER_DAY + 1


def is_day(tick: int) -> bool:
    return 60 <= hour_x10(tick) < 180


def phase(tick: int) -> str:
    """sleep | wake | work | lunch | commute | evening  (night = 18:00-06:00, nobody works)."""
    h = hour_x10(tick)
    if h >= 210 or h < 55:
        return "sleep"
    if h < 65:
        return "wake"
    if 125 <= h < 135:
        return "lunch"
    if h < 175:
        return "work"
    if h < 185:
        return "commute"
    return "evening"


def meal_window(tick: int) -> bool:
    h = hour_x10(tick)
    return 55 <= h < 70 or 125 <= h < 135 or 185 <= h < 200


def ticks_until(tick: int, hour_x10_target: int) -> int:
    """Ticks from now until the clock next reads the given time (tenths of an hour)."""
    now = minute_of_day(tick)
    want = hour_x10_target * 6
    delta = (want - now) % (24 * 60)
    return max(1, delta // 5)


def outdoor_temp(tick: int) -> int:
    return OUTDOOR[hour_x10(tick) // 10 % 24]


def clock_dict(tick: int) -> dict:
    m = minute_of_day(tick)
    return {"day": day_number(tick), "hour": m // 60, "minute": m % 60, "is_day": is_day(tick), "phase": phase(tick)}
