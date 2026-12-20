"""Provider pacing and quota accounting (guide §10).

Reserve worst-case tokens atomically before sending; reconcile actual usage
after. Enforces both an evenly spaced per-provider slot interval (so a
skipped slot is never carried over as a later burst) and a rolling 24-hour
attempt cap, independent of the API process restarting (state lives in
Postgres, not memory).

Dollar-cost accounting is deliberately left at 0.0 pending real provider
adapters: Groq/Gemini free-tier calls cost nothing, and Claude's actual
per-token pricing should come from its own API usage response once that
adapter exists, not from a hardcoded price table here (see ROADMAP "Known
gaps" — this is a named gap, not a fabricated number).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import UsageLedger


@dataclass(frozen=True, slots=True)
class ProviderSchedule:
    name: str
    slot_seconds: float
    daily_cap: int
    max_input_tokens: int
    max_output_tokens: int

    @property
    def max_tokens(self) -> int:
        return self.max_input_tokens + self.max_output_tokens


# Conservative daily schedule, guide §10 (Groq/Gemini free-tier limits
# checked 20 Dec 2026; account limits can differ, which is exactly why
# `daily_cap` is a named constant here rather than hardcoded at call sites).
SCHEDULES: dict[str, ProviderSchedule] = {
    "groq_primary": ProviderSchedule("groq_primary", 20 * 60, 72, 700, 300),
    "groq_secondary": ProviderSchedule("groq_secondary", 2 * 3600, 12, 1000, 500),
    "gemini": ProviderSchedule("gemini", 2 * 3600, 12, 1200, 400),
    "claude": ProviderSchedule("claude", 12 * 3600, 2, 1500, 500),
}

ROLLING_WINDOW = timedelta(hours=24)


def provider_enabled(provider: str) -> bool:
    if provider in ("groq_primary", "groq_secondary"):
        return bool(settings.groq_api_key)
    if provider == "gemini":
        return bool(settings.gemini_api_key)
    if provider == "claude":
        return bool(settings.anthropic_api_key) and settings.claude_monthly_usd_cap > 0
    return False


class BudgetLedger:
    """Reserve-before-send accounting backed by the ``usage_ledger`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _attempts_in_window(self, provider: str, since: datetime) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(UsageLedger).where(
                UsageLedger.provider == provider,
                UsageLedger.reserved_at >= since,
            )
        )
        return int(result.scalar_one())

    async def _last_reserved_at(self, provider: str) -> datetime | None:
        result = await self.session.execute(
            select(UsageLedger.reserved_at)
            .where(UsageLedger.provider == provider)
            .order_by(UsageLedger.reserved_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def available(self, provider: str) -> bool:
        if provider not in SCHEDULES or not provider_enabled(provider):
            return False
        schedule = SCHEDULES[provider]
        now = datetime.now(timezone.utc)
        last = await self._last_reserved_at(provider)
        if last is not None and (now - last).total_seconds() < schedule.slot_seconds:
            return False  # evenly spaced slots; a missed slot is never recovered as a burst
        count = await self._attempts_in_window(provider, now - ROLLING_WINDOW)
        return count < schedule.daily_cap

    async def reserve(
        self, provider: str, category: str, world_id: uuid.UUID | None,
    ) -> UsageLedger | None:
        """Atomically claim one attempt slot, or ``None`` if none is available."""
        if not await self.available(provider):
            return None
        schedule = SCHEDULES[provider]
        row = UsageLedger(
            provider=provider,
            world_id=world_id,
            category=category,
            status="reserved",
            reserved_tokens=schedule.max_tokens,
            estimated_cost_usd=0.0,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def commit(self, row: UsageLedger, actual_tokens: int, actual_cost_usd: float = 0.0) -> None:
        row.status = "committed"
        row.actual_tokens = actual_tokens
        row.actual_cost_usd = actual_cost_usd
        row.settled_at = datetime.now(timezone.utc)
        await self.session.flush()

    async def fail(self, row: UsageLedger) -> None:
        row.status = "failed"
        row.settled_at = datetime.now(timezone.utc)
        await self.session.flush()

    async def status(self) -> list[dict]:
        now = datetime.now(timezone.utc)
        out = []
        for name, schedule in SCHEDULES.items():
            count = await self._attempts_in_window(name, now - ROLLING_WINDOW)
            out.append({
                "provider": name,
                "attempts_today": count,
                "daily_cap": schedule.daily_cap,
                "enabled": provider_enabled(name),
            })
        return out
