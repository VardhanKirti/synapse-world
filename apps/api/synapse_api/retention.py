"""Automatic pruning of low-value historical data, so a long-running world
doesn't grow Postgres storage unbounded. Extends the guide §08 instruction
for episodic memory ("Delete or archive low-importance memories after
configurable retention") to the events/snapshots/commands tables too.

Tick-scoped, not wall-clock: "age" in this simulation is naturally measured
in simulated ticks, and every row here already carries one.

Crash-recovery safety (see ``runner.WorldRunner._catch_up``): on restart, a
runner only ever loads the single *latest* snapshot, then re-runs commands
from that snapshot's tick forward. It never reads the events table at all
for recovery (events are a pure history/audit log, read back only via
``GET /worlds/{id}/events``). So pruning only has to preserve:
  - the most recent ``snapshot_retention_count`` snapshots (more than the
    single latest one is a safety margin, not a strict requirement), and
  - every *applied* command at or after the oldest snapshot kept.
Events and (episodic) memories carry no such constraint and can be pruned
purely on their own retention/importance rules.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import Command, Event, Memory, Snapshot

# Events worth keeping noticeably longer because they matter for
# "civilization impact" history (deaths, trade negotiation, AI directives,
# command outcomes) rather than routine per-tick noise (gather/move/ate/
# plan_started/...). Mirrors apps/web's NOTABLE_EVENT_KINDS (App.tsx).
NOTABLE_EVENT_KINDS = frozenset({
    "leader_elected", "law_enacted", "career_changed", "business_opened", "settlement_trade", "settlement_rivalry", "savings_goal_reached",
    "citizen_died",
    "plan_failed",
    "trade_offered",
    "trade_accepted",
    "trade_rejected",
    "trade_countered",
    "command_applied",
    "command_rejected",
    "directive_issued",
})


async def prune_world(session: AsyncSession, world_id: uuid.UUID, current_tick: int) -> dict[str, int]:
    """Deletes rows past this world's configured retention windows. Safe to
    call repeatedly (e.g. every time a snapshot is taken) — a no-op once
    there's nothing past the cutoffs. Returns the number of rows deleted
    per table, for observability and tests."""
    deleted: dict[str, int] = {}

    # --- snapshots: keep only the newest N. WorldRunner.start() only ever
    # loads the single latest one, so this is a safety margin, not a
    # correctness requirement.
    keep_ticks = list((await session.execute(
        select(Snapshot.tick)
        .where(Snapshot.world_id == world_id)
        .order_by(Snapshot.tick.desc())
        .limit(settings.snapshot_retention_count)
    )).scalars())
    oldest_kept_snapshot_tick = min(keep_ticks) if keep_ticks else 0
    if keep_ticks:
        result = await session.execute(
            delete(Snapshot).where(Snapshot.world_id == world_id, Snapshot.tick.not_in(keep_ticks),
                                   Snapshot.state["checkpoint_label"].as_string().is_(None))
        )
        deleted["snapshots"] = result.rowcount or 0

    # --- commands: never needed earlier than the oldest snapshot still
    # kept (catch-up only ever replays forward from a snapshot's tick).
    # Only ever deletes commands that have already been resolved (tick is
    # set once applied/rejected) — a still-queued command (tick is NULL)
    # is never touched here.
    result = await session.execute(
        delete(Command).where(
            Command.world_id == world_id,
            Command.tick.is_not(None),
            Command.tick < oldest_kept_snapshot_tick,
        )
    )
    deleted["commands"] = result.rowcount or 0

    # --- events: routine kinds past the short window; notable kinds past
    # the longer window. Pure history/audit, never read by catch-up, so
    # this only ever affects how far back `GET /worlds/{id}/events` can
    # see, never correctness.
    routine_cutoff = current_tick - settings.event_retention_ticks
    notable_cutoff = current_tick - settings.notable_event_retention_ticks
    result = await session.execute(
        delete(Event).where(
            Event.world_id == world_id, Event.tick < routine_cutoff, Event.kind.not_in(NOTABLE_EVENT_KINDS),
        )
    )
    deleted["events_routine"] = result.rowcount or 0
    result = await session.execute(
        delete(Event).where(
            Event.world_id == world_id, Event.tick < notable_cutoff, Event.kind.in_(NOTABLE_EVENT_KINDS),
        )
    )
    deleted["events_notable"] = result.rowcount or 0

    # --- memories: guide §08's own instruction. Episodic only — semantic
    # facts ("trusted partner") are few in number and meant as standing
    # knowledge, so this job never touches them.
    memory_cutoff = current_tick - settings.memory_retention_ticks
    result = await session.execute(
        delete(Memory).where(
            Memory.world_id == world_id,
            Memory.kind == "episodic",
            Memory.tick < memory_cutoff,
            Memory.importance < settings.memory_importance_floor,
        )
    )
    deleted["memories"] = result.rowcount or 0

    return deleted
