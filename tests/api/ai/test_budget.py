import uuid

import pytest

from synapse_api.ai import budget as budget_module
from synapse_api.ai.budget import BudgetLedger
from synapse_api.config import settings


@pytest.fixture(autouse=True)
def _enable_groq_primary(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    yield
    monkeypatch.setattr(settings, "groq_api_key", "")


@pytest.fixture(autouse=True)
def _fast_schedule(monkeypatch):
    """A tiny, fast schedule so pacing/cap tests don't need real wall-clock waits."""
    fast = budget_module.ProviderSchedule("groq_primary", slot_seconds=0.05, daily_cap=2,
                                           max_input_tokens=10, max_output_tokens=10)
    monkeypatch.setitem(budget_module.SCHEDULES, "groq_primary", fast)


async def test_disabled_provider_never_reserves(sessionmaker):
    from synapse_api.config import settings as s
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        row = await ledger.reserve("gemini", "citizen_decision", None)  # no GEMINI_API_KEY set
        assert row is None
        assert s.gemini_api_key == ""


async def test_reserve_succeeds_then_blocks_until_slot_elapses(sessionmaker):
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        first = await ledger.reserve("groq_primary", "citizen_decision", None)
        assert first is not None
        await session.commit()

        second = await ledger.reserve("groq_primary", "citizen_decision", None)
        assert second is None  # slot not yet elapsed (slot_seconds=0.05 but effectively instant here)


async def test_rolling_daily_cap_is_enforced(sessionmaker):
    import asyncio

    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        reserved = []
        for _ in range(3):  # daily_cap patched to 2
            await asyncio.sleep(0.06)  # clear the pacing slot each time
            row = await ledger.reserve("groq_primary", "citizen_decision", None)
            reserved.append(row)
            if row is not None:
                await ledger.commit(row, actual_tokens=5)
    assert reserved[0] is not None
    assert reserved[1] is not None
    assert reserved[2] is None  # third attempt exceeds the rolling 24h cap of 2


async def test_status_reports_enabled_and_counts(sessionmaker):
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        row = await ledger.reserve("groq_primary", "citizen_decision", None)
        await ledger.commit(row, actual_tokens=5)
        statuses = {s["provider"]: s for s in await ledger.status()}
    assert statuses["groq_primary"]["enabled"] is True
    assert statuses["groq_primary"]["attempts_today"] == 1
    assert statuses["gemini"]["enabled"] is False
