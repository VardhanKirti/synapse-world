"""Trigger detection and cloud-deliberation dispatch (guide §06/§07).

Runs once per tick from the world runner. Never awaits provider I/O inline:
a triggered citizen's request is handed to a background task, and whatever
the task produces (if anything) is enqueued as an ordinary ``ai_directive``
command for a future tick to pick up — so tick cadence is unaffected by how
long a provider round trip takes, exactly as "on pause, proposals wait for
the next tick" requires.

Named gap, not silently assumed covered: the guide lists five trigger kinds
("repeated failure, scarcity threshold crossing, rejected trade, conflicting
goals or major policy change"). Only the first two are implemented here —
they're the two the domain engine already exposes a real signal for
(``Citizen.failures``, hunger/thirst). The other three would need new
domain-level signals (trade rejection and goal-conflict detection don't
exist yet) and are left for a later phase rather than faked.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from synapse_domain import WorldState
from synapse_domain.model import Citizen

from .. import repo
from ..memory.embedder import build_embedder
from ..memory.store import retrieve
from .contract import ALL_ACTIONS, DecisionRequest
from .gateway import AIGateway
from .providers.base import Provider

logger = logging.getLogger("synapse.ai.orchestrator")

FAILURE_THRESHOLD = 3       # consecutive failed plans counts as "repeated failure"
CRISIS_THRESHOLD = 700      # hunger/thirst (0..1000 scale) counts as a scarcity crossing
COOLDOWN_TICKS = 40         # per citizen, win or lose, before it can trigger again
MAX_TRIGGERS_PER_TICK = 1   # keeps dispatch well inside the daily quota (see budget.py SCHEDULES)
DIRECTIVE_EXPIRES_IN = 10   # ticks the resulting directive stays legal for


def _urgency(c: Citizen) -> int:
    """Higher = more deserving of a cloud decision this tick. 0 = not triggered."""
    score = 0
    if c.failures >= FAILURE_THRESHOLD:
        score = max(score, 500 + c.failures * 10)
    worst_need = max(c.hunger, c.thirst)
    if worst_need >= CRISIS_THRESHOLD:
        score = max(score, worst_need)
    return score


class DeliberationOrchestrator:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        provider_factory: Callable[[], dict[str, Provider]],
    ) -> None:
        self._sessionmaker = sessionmaker
        self._provider_factory = provider_factory
        self._cooldown_until: dict[int, int] = {}

    def _candidates(self, state: WorldState) -> list[Citizen]:
        out = [
            c for c in state.citizens
            if c.alive and c.directive is None
            and state.tick >= self._cooldown_until.get(c.id, 0)
            and _urgency(c) > 0
        ]
        out.sort(key=lambda c: -_urgency(c))
        return out[:MAX_TRIGGERS_PER_TICK]

    def maybe_trigger(self, state: WorldState, world_id: uuid.UUID) -> list[asyncio.Task]:
        """Called once per tick from the runner, synchronously. Schedules
        background tasks and returns immediately — never awaits network I/O."""
        tasks = []
        for c in self._candidates(state):
            self._cooldown_until[c.id] = state.tick + COOLDOWN_TICKS
            request = DecisionRequest(
                world_id=world_id,
                citizen_id=c.id,
                observed_tick=state.tick,
                state_version=state.version,
                role=c.role.value,
                needs={"hunger": c.hunger, "thirst": c.thirst, "energy": c.energy},
                allowed_actions=list(ALL_ACTIONS),
                category="citizen_decision",
            )
            tasks.append(asyncio.create_task(
                self._deliberate(request, world_id), name=f"ai-deliberate-{world_id}-{c.id}",
            ))
        return tasks

    async def _deliberate(self, request: DecisionRequest, world_id: uuid.UUID) -> None:
        try:
            async with self._sessionmaker() as session:
                embedder = build_embedder()
                query_text = (
                    f"{request.role} citizen, hunger {request.needs.get('hunger', 0)}, "
                    f"thirst {request.needs.get('thirst', 0)}, energy {request.needs.get('energy', 0)}"
                )
                memories = await retrieve(session, world_id, request.citizen_id, query_text, embedder)
                if memories:
                    request = request.model_copy(update={
                        "evidence_ids": [str(m.id) for m in memories],
                        "evidence": [m.text for m in memories],
                    })
                gateway = AIGateway(session, self._provider_factory())
                result = await gateway.propose(request, world_id)
                if result is None:
                    await session.commit()  # persists the budget ledger's reserve/fail bookkeeping
                    return
                response, provider_name = result
                await repo.enqueue_command(
                    session, world_id, "ai_directive",
                    {
                        "citizen_id": request.citizen_id,
                        "action": response.action,
                        "resource": response.resource,
                        "target_id": response.target_id,
                        "quantity": response.quantity,
                        "reason_summary": response.reason_summary,
                        "evidence_ids": response.evidence_ids,
                        "expires_in": DIRECTIVE_EXPIRES_IN,
                    },
                    idempotency_key=f"ai:{request.decision_id}",
                )
                logger.info(
                    "world %s citizen %d: %s proposed %s (queued as ai_directive)",
                    world_id, request.citizen_id, provider_name, response.action,
                )
        except Exception:
            # A deliberation failure must never surface as a world-runner
            # crash: the citizen simply keeps using local policy this tick,
            # same as a timeout or invalid response would.
            logger.exception(
                "deliberation failed for world %s citizen %d; falling back to local policy",
                world_id, request.citizen_id,
            )
