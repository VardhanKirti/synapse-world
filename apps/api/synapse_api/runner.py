"""The world runner: the single writer for a given world (guide §03
"Ownership and concurrency"). Holds a dedicated connection with a Postgres
advisory lock for the world's whole lifetime, loads the latest snapshot (or
creates the world), then ticks the domain engine on a timer, persisting
events/snapshots and broadcasting to connected WebSocket clients.

API processes never mutate simulation state directly — they only enqueue
commands (``repo.enqueue_command``) and read snapshots/events. This module
is the only place ``Engine.step`` is called from.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from synapse_domain import Command as DomainCommand, Engine, from_dict, state_hash
from synapse_domain.clock import clock_dict
from synapse_domain.serialize import to_dict

from . import repo
from .ai.decisions import DecisionOrchestrator
from .ai.dialogue import DialogueOrchestrator
from .ai.gateway import build_providers
from .ai.orchestrator import DeliberationOrchestrator
from .config import settings
from .memory.embedder import build_embedder
from .memory.store import checkpoint_intelligence, embed_pending, generate_memories, generate_semantic_facts
from .retention import prune_world

logger = logging.getLogger("synapse.runner")

Broadcaster = Callable[[uuid.UUID, dict], Awaitable[None]]


class WorldRunner:
    """One instance per currently-live world. ``start()`` spawns the tick
    loop as a background asyncio task; cancel it with ``stop()``."""

    def __init__(self, world_id: uuid.UUID, sessionmaker: async_sessionmaker[AsyncSession], broadcast: Broadcaster) -> None:
        self.world_id = world_id
        self._sessionmaker = sessionmaker
        self._broadcast = broadcast
        self._task: asyncio.Task | None = None
        self._lock_session: AsyncSession | None = None
        self.engine: Engine | None = None
        self.running = False
        self.committed_snapshot: dict | None = None
        self.speed = 1
        self._ai = DeliberationOrchestrator(sessionmaker, build_providers)
        self.dialogue = DialogueOrchestrator(sessionmaker, build_providers)
        self.decisions = DecisionOrchestrator(sessionmaker, build_providers)
        self._ai_tasks: set[asyncio.Task] = set()

    async def start(self) -> bool:
        """Acquire the advisory lock and load state. Returns False if the
        lock is already held (another runner — e.g. a previous process that
        hasn't been reaped yet — owns this world)."""
        self._lock_session = self._sessionmaker()
        got = await repo.try_acquire_world_lock(self._lock_session, self.world_id)
        if not got:
            await self._lock_session.close()
            self._lock_session = None
            return False

        try:
            async with self._sessionmaker() as session:
                snap = await repo.latest_snapshot(session, self.world_id)
                if snap is None:
                    raise RuntimeError(f"world {self.world_id} has no snapshot to load")
                self.engine = Engine(from_dict(snap.state))
                world = await repo.get_world(session, self.world_id)
                if world is not None and world.tick > snap.tick:
                    await self._catch_up(session, snap.tick, world.tick)
        except BaseException:
            await self.stop()
            raise

        self.committed_snapshot = to_dict(self.engine.state)
        self.running = True
        self._task = asyncio.create_task(self._loop(), name=f"world-runner-{self.world_id}")
        return True

    async def stop(self) -> None:
        self.running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        for task in list(self._ai_tasks):
            task.cancel()
        for task in list(self._ai_tasks):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if self._lock_session is not None:
            await repo.release_world_lock(self._lock_session, self.world_id)
            await self._lock_session.close()
            self._lock_session = None

    async def _catch_up(self, session: AsyncSession, snapshot_tick: int, target_tick: int) -> None:
        """Re-tick the in-memory engine from a stale snapshot up to the
        world's last known tick, using the same commands (by outcome tick)
        that were applied the first time. Determinism (see
        ARCHITECTURE.md -> "Conservation invariant") guarantees this
        reproduces the identical event stream the first run already
        persisted, so the resulting events are discarded here rather than
        re-appended (``append_events`` would also tolerate it via
        ON CONFLICT DO NOTHING, but there is no reason to pay for it twice).
        This is what makes "kill the runner mid-run, restart, no duplicate
        or lost effects" hold even when a snapshot is behind the latest tick.
        """
        assert self.engine is not None
        by_tick = await repo.get_commands_in_tick_range(session, self.world_id, snapshot_tick, target_tick - 1)
        logger.info(
            "world %s: catching up from snapshot tick %d to %d (%d ticks with commands)",
            self.world_id, snapshot_tick, target_tick, len(by_tick),
        )
        for tick in range(snapshot_tick, target_tick):
            commands = [
                DomainCommand(seq=i, kind=c.kind, params=c.params)
                for i, c in enumerate(by_tick.get(tick, ()))
            ]
            self.engine.step(commands)

    async def _loop(self) -> None:
        try:
            while self.running:
                await self._tick_once()
                await asyncio.sleep(settings.tick_interval_seconds / self.speed)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("world runner for %s crashed", self.world_id)
            self.running = False

    async def _tick_once(self) -> None:
        assert self.engine is not None
        async with self._sessionmaker() as session:
            world = await repo.get_world(session, self.world_id)
            if world is None or world.status == "paused":
                return
            self.speed = world.config.get("speed", 1)
            memory_enabled = world.config.get("memory_enabled", True)
            hybrid = world.config.get("ai_mode", "hybrid") == "hybrid"
            due = await repo.claim_due_commands(session, self.world_id)
            domain_commands = [
                DomainCommand(seq=i, kind=c.kind, params=c.params) for i, c in enumerate(due)
            ]
            events = self.engine.step(domain_commands)
            await repo.append_events(session, self.world_id, events)
            if memory_enabled:
                for memory in generate_memories(self.world_id, events):
                    session.add(memory)
                await generate_semantic_facts(session, self.world_id, events)
                await embed_pending(session, build_embedder())

            # Correlate command_applied/command_rejected events back to the
            # originating DB row via the command_seq the engine stamped on.
            by_seq = {i: c for i, c in enumerate(due)}
            for ev in events:
                if ev.kind in ("command_applied", "command_rejected") and ev.payload.get("origin") == "user":
                    cmd = by_seq.get(ev.payload.get("command_seq"))
                    if cmd is not None:
                        await repo.mark_command_result(
                            session, cmd.id, applied=ev.kind == "command_applied", seq=ev.seq, tick=ev.tick,
                            error=None if ev.kind == "command_applied" else "rejected",
                        )

            state = self.engine.state
            await repo.update_world_progress(session, self.world_id, state.tick, state.version)
            if state.tick % settings.snapshot_every_ticks == 0:
                snap_dict = to_dict(state)
                snap_dict["checkpoint_intelligence"] = await checkpoint_intelligence(session, self.world_id)
                await repo.save_snapshot(session, self.world_id, state.tick, state.next_seq - 1, snap_dict, state_hash(state))
                await repo.upsert_citizens(session, self.world_id, state.tick, snap_dict["citizens"])
                # Pruning right after a fresh snapshot (not every tick) keeps
                # it cheap and ties it to the one moment old snapshots/
                # commands actually become safe to discard (retention.py).
                await prune_world(session, self.world_id, state.tick)
            await session.commit()
            self.committed_snapshot = to_dict(state)

        # Scheduling deliberation after the session commits (not inside it)
        # keeps this call strictly synchronous from the tick loop's point of
        # view: it only ever creates background tasks, never awaits a
        # provider round trip, so tick cadence never depends on AI latency.
        if not hybrid:
            ai_tasks = ()
        else:
            ai_tasks = (*self._ai.maybe_trigger(self.engine.state, self.world_id),
                     *self.dialogue.maybe_trigger(self.engine.state, self.world_id),
                     *self.decisions.maybe_trigger(self.engine.state, self.world_id))
        for task in ai_tasks:
            self._ai_tasks.add(task)
            task.add_done_callback(self._ai_tasks.discard)

        # "changed entities" per the guide's delta contract (§12): citizen
        # positions change every tick from plain movement, which emits no
        # domain event of its own (only semantic actions do) — so the
        # client needs this to animate anything at all, not just the event
        # log. Sending every citizen's position each tick is fine at 12
        # citizens; real diffing/compaction is a Phase 4 concern if this
        # becomes a bandwidth problem at higher populations.
        citizens = [
            {
                "id": c.id, "pos": c.pos, "alive": c.alive, "action": c.plan.action.value if c.plan else None,
                "purpose": c.plan.purpose if c.plan else None,
                "health": c.health, "hunger": c.hunger, "thirst": c.thirst, "energy": c.energy, "heat": c.heat,
                "stress": c.stress, "reputation": c.reputation, "credits": c.credits,
                "wounded": c.wound_until > 0, "wound_until": c.wound_until, "jailed": c.jailed_until > self.engine.state.tick,
                "wanted": c.wanted, "carried_by": c.carried_by,
            }
            for c in self.engine.state.citizens
        ]
        await self._broadcast(
            self.world_id,
            {
                "type": "delta",
                "tick": self.engine.state.tick,
                "version": self.engine.state.version,
                "events": [e.to_dict() for e in events],
                "clock": clock_dict(self.engine.state.tick),
                "citizens": citizens,
            },
        )


class RunnerRegistry:
    """Keeps at most one live ``WorldRunner`` per world in this process."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], broadcast: Broadcaster) -> None:
        self._sessionmaker = sessionmaker
        self._broadcast = broadcast
        self._runners: dict[uuid.UUID, WorldRunner] = {}
        self._start_locks: dict[uuid.UUID, asyncio.Lock] = {}

    async def ensure_running(self, world_id: uuid.UUID) -> WorldRunner:
        async with self._start_locks.setdefault(world_id, asyncio.Lock()):
            existing = self._runners.get(world_id)
            if existing is not None:
                if existing.running:
                    return existing
                # A crashed tick loop can still own its advisory lock.
                await existing.stop()
            runner = WorldRunner(world_id, self._sessionmaker, self._broadcast)
            ok = await runner.start()
            if not ok:
                raise RuntimeError(f"world {world_id} is already locked by another process")
            self._runners[world_id] = runner
            return runner

    def get(self, world_id: uuid.UUID) -> WorldRunner | None:
        return self._runners.get(world_id)

    async def stop_all(self) -> None:
        for runner in list(self._runners.values()):
            await runner.stop()
        self._runners.clear()
