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


async def test_reserve_succeeds_then_blocks_until_slot_elapses(sessionmaker, monkeypatch):
    monkeypatch.setitem(budget_module.SCHEDULES, "groq_primary",
                        budget_module.ProviderSchedule("groq_primary", 60, 2, 10, 10))
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        first = await ledger.reserve("groq_primary", "citizen_decision", None)
        assert first is not None
        await session.commit()

        second = await ledger.reserve("groq_primary", "citizen_decision", None)
        assert second is None  # slot not yet elapsed (slot is deliberately longer than network latency)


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


async def test_concurrent_categories_share_one_slot(sessionmaker, monkeypatch):
    import asyncio

    monkeypatch.setitem(budget_module.SCHEDULES, "groq_primary",
                        budget_module.ProviderSchedule("groq_primary", 60, 6, 100, 100))
    async def reserve(category):
        async with sessionmaker() as session:
            row = await BudgetLedger(session).reserve("groq_primary", category, None, reserved_tokens=50)
            await session.commit()
            return row is not None

    assert sum(await asyncio.gather(reserve("dialogue"), reserve("decision"),
                                   reserve("citizen_decision"))) == 1


async def test_dialogue_token_share_and_global_token_ceiling(sessionmaker, monkeypatch):
    monkeypatch.setitem(budget_module.SCHEDULES, "groq_primary",
                        budget_module.ProviderSchedule("groq_primary", 0, 9, 100, 100))
    monkeypatch.setattr(settings, "provider_daily_token_caps", {"groq_primary": 300})
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        assert await ledger.reserve("groq_primary", "dialogue", None, 101) is None
        assert await ledger.reserve("groq_primary", "dialogue", None, 100)
        assert await ledger.reserve("groq_primary", "decision", None, 200)
        assert await ledger.reserve("groq_primary", "citizen_decision", None, 1) is None


async def test_configured_provider_call_cap_applies_to_all_categories(sessionmaker, monkeypatch):
    monkeypatch.setattr(settings, "provider_daily_call_caps", {"groq_primary": 0})
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        for category in ("dialogue", "decision", "citizen_decision"):
            assert await ledger.reserve("groq_primary", category, None) is None


async def test_actual_usage_above_reservation_counts_toward_ceiling(sessionmaker, monkeypatch):
    monkeypatch.setitem(budget_module.SCHEDULES, "groq_primary",
                        budget_module.ProviderSchedule("groq_primary", 0, 10, 10, 10))
    monkeypatch.setattr(settings, "provider_daily_token_caps", {"groq_primary": 100})
    async with sessionmaker() as session:
        ledger = BudgetLedger(session)
        row = await ledger.reserve("groq_primary", "decision", None, reserved_tokens=20)
        assert row
        await ledger.commit(row, actual_tokens=90)
        assert await ledger.reserve("groq_primary", "citizen_decision", None, reserved_tokens=11) is None
