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
        return bool(settings.anthropic_api_key) and settings.claude_monthly_usd_cap > 0 and settings.claude_usd_per_million_tokens_ceiling > 0
    return False


def daily_call_cap(provider: str) -> int:
    schedule = SCHEDULES[provider]
    return max(0, min(schedule.daily_cap, settings.provider_daily_call_caps.get(provider, schedule.daily_cap)))


def daily_token_cap(provider: str) -> int:
    schedule = SCHEDULES[provider]
    return max(0, settings.provider_daily_token_caps.get(provider, daily_call_cap(provider) * schedule.max_tokens))


class BudgetLedger:
    """Reserve-before-send accounting backed by the ``usage_ledger`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _attempts_in_window(self, provider: str, since: datetime, category: str | None = None) -> int:
        stmt = select(func.count()).select_from(UsageLedger).where(
            UsageLedger.provider == provider,
            UsageLedger.reserved_at >= since,
        )
        if category is not None:
            stmt = stmt.where(UsageLedger.category == category)
        result = await self.session.execute(stmt)
        return int(result.scalar_one())

    async def _last_reserved_at(self, provider: str, category: str | None = None) -> datetime | None:
        stmt = select(UsageLedger.reserved_at).where(UsageLedger.provider == provider)
        if category is not None:
            stmt = stmt.where(UsageLedger.category == category)
        result = await self.session.execute(stmt.order_by(UsageLedger.reserved_at.desc()).limit(1))
        return result.scalar_one_or_none()

    async def available(self, provider: str, category: str | None = None) -> bool:
        if provider not in SCHEDULES or not provider_enabled(provider):
            return False
        schedule = SCHEDULES[provider]
        now = datetime.now(timezone.utc)
        since = now - ROLLING_WINDOW
        last = await self._last_reserved_at(provider)
        cap = daily_call_cap(provider)
        if cap == 0:
            return False
        spacing = max(schedule.slot_seconds, 86400 / cap) if provider in settings.provider_daily_call_caps else schedule.slot_seconds
        if last is not None and (now - last).total_seconds() < spacing:
            return False
        if await self._attempts_in_window(provider, since) >= cap:
            return False
        if category == "dialogue":
            cap = min(settings.chat_daily_cap, max(1, cap // 3))
            if await self._attempts_in_window(provider, since, category) >= cap:
                return False
            last_chat = await self._last_reserved_at(provider, category)
            if last_chat and (now - last_chat).total_seconds() < settings.chat_slot_seconds:
                return False
        elif category == "decision":
            if await self._attempts_in_window(provider, since, category) >= settings.decision_daily_cap:
                return False
        return True

    async def reserve(
        self, provider: str, category: str, world_id: uuid.UUID | None, reserved_tokens: int | None = None,
    ) -> UsageLedger | None:
        """Atomically claim one attempt slot, or ``None`` if none is available."""
        if provider not in SCHEDULES:
            return None
        # Serialize the check and insert across processes until the transaction commits.
        await self.session.execute(select(func.pg_advisory_xact_lock(84521, list(SCHEDULES).index(provider))))
        if not await self.available(provider, category):
            return None
        schedule = SCHEDULES[provider]
        tokens = reserved_tokens if reserved_tokens is not None else schedule.max_tokens
        since = datetime.now(timezone.utc) - ROLLING_WINDOW
        used = await self.session.scalar(select(func.coalesce(func.sum(func.greatest(UsageLedger.reserved_tokens, func.coalesce(UsageLedger.actual_tokens, 0))), 0)).where(
            UsageLedger.provider == provider, UsageLedger.reserved_at >= since))
        ceiling = daily_token_cap(provider)
        if tokens <= 0 or used + tokens > ceiling:
            return None
        if category == "dialogue":
            chat_used = await self.session.scalar(select(func.coalesce(func.sum(func.greatest(UsageLedger.reserved_tokens, func.coalesce(UsageLedger.actual_tokens, 0))), 0)).where(
                UsageLedger.provider == provider, UsageLedger.category == "dialogue", UsageLedger.reserved_at >= since))
            if chat_used + tokens > ceiling // 3:
                return None
        estimated_cost = 0.0
        if provider == "claude":
            estimated_cost = tokens * settings.claude_usd_per_million_tokens_ceiling / 1_000_000
            month = datetime.now(timezone.utc) - timedelta(days=30)
            spend = await self.session.scalar(select(func.coalesce(func.sum(UsageLedger.estimated_cost_usd), 0)).where(UsageLedger.provider == provider, UsageLedger.reserved_at >= month))
            if spend + estimated_cost > settings.claude_monthly_usd_cap:
                return None
        row = UsageLedger(
            provider=provider,
            world_id=world_id,
            category=category,
            status="reserved",
            reserved_tokens=tokens,
            reserved_at=datetime.now(timezone.utc),
            estimated_cost_usd=estimated_cost,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def commit(self, row: UsageLedger, actual_tokens: int | None, actual_cost_usd: float | None = None) -> None:
        row.status = "committed"
        row.actual_tokens = actual_tokens if type(actual_tokens) is int and actual_tokens >= 0 else None
        row.actual_cost_usd = actual_cost_usd
        row.settled_at = datetime.now(timezone.utc)
        await self.session.flush()

    async def fail(self, row: UsageLedger, actual_tokens: int | None = None) -> None:
        row.status = "failed"
        row.actual_tokens = actual_tokens if type(actual_tokens) is int and actual_tokens >= 0 else None
        row.settled_at = datetime.now(timezone.utc)
        await self.session.flush()

    async def status(self) -> list[dict]:
        now = datetime.now(timezone.utc)
        out = []
        for name, schedule in SCHEDULES.items():
            count = await self._attempts_in_window(name, now - ROLLING_WINDOW)
            tokens = await self.session.scalar(select(func.coalesce(func.sum(func.greatest(UsageLedger.reserved_tokens, func.coalesce(UsageLedger.actual_tokens, 0))), 0)).where(
                UsageLedger.provider == name, UsageLedger.reserved_at >= now - ROLLING_WINDOW))
            out.append({
                "provider": name,
                "attempts_today": count,
                "daily_cap": daily_call_cap(name),
                "reserved_tokens_today": tokens,
                "daily_token_cap": daily_token_cap(name),
                "enabled": provider_enabled(name),
            })
        return out
