"""Model-chosen decisions for the moments that define a character: help or walk past a hurt person, resist or
commit a crime when the chance is in front of them.

How it fits the architecture
  * The engine opens a *dilemma* (state.dilemmas) when a real choice arises and then carries on without
    blocking. It lists the legal options; it never calls a model.
  * This orchestrator runs on the API side once per tick, picks the open dilemmas, writes a first-person briefing for
    each person and asks one provider for all the answers in a single batched call (own budget category,
    ``decision_*`` in config.py).
  * Each answer becomes a ``resolve_dilemma`` command. The engine rejects anything that is not one of the offered
    options, anything for a closed dilemma, and (for crimes) re-checks motive, so replay stays deterministic and a bad
    reply can only be ignored.
  * If no provider answers before the dilemma expires, the engine applies its own trait-and-need rule, so a budget
    outage degrades to the old behaviour instead of stalling the town.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from synapse_domain import WorldState

from .. import repo
from ..config import settings
from .contract import PERSONA_PREAMBLE
from .dialogue import card, where
from .gateway import AIGateway
from .providers.base import Provider

logger = logging.getLogger("synapse.ai.decisions")

OPTION_TEXT = {
    "wounded": {
        "help": "stop and carry them to the hospital yourself (it costs time and effort, but you may save a life)",
        "ignore": "walk on and leave them to someone else",
        "loot": "take the money they carry while they lie helpless (a crime; they may die)",
    },
    "opportunity": {
        "refrain": "do nothing, keep your hands to yourself",
        "theft": "quietly pick their pocket for a small share (they may not notice)",
        "mugging": "take most of what they carry by force (they may be hurt, people may see)",
        "murder": "kill them and take everything (if anyone sees, the police will hunt you; if no one does, you keep it)",
    },
}

SYSTEM = PERSONA_PREAMBLE + (
    "You decide, as each person described, what they do in a moment of real choice. Reply with exactly one JSON "
    'object: {"decisions":[{"id":<dilemma id>,"choice":"<one of that dilemma\'s option keys>",'
    '"reason":"<one first-person sentence, under 140 characters, why you do this>"}]}. '
    "Choose as that person truly would, given their temperament, how hungry, thirsty, broke, cold or stressed they "
    "are, how they feel about the other person, what they have heard, and what could happen to them. Kind, "
    "well-off people usually help; desperate or bitter people sometimes do not, and a few do harm. Nobody is forced "
    "either way, and harm has consequences (witnesses, police, reputation, guilt). Never mention a simulation, "
    "game, AI, scores or options by number. Answer every dilemma."
)


def open_requests(state: WorldState, limit: int, seen: set[int]) -> list[dict]:
    out = []
    for d in state.dilemmas:
        if d["status"] != "open" or d["id"] in seen or state.tick >= d["expires"]:
            continue
        a, v = state.citizens[d["citizen"]], state.citizens[d["target"]]
        if not a.alive:
            continue
        item = {
            "id": d["id"], "situation": ("you come across a badly hurt person" if d["kind"] == "wounded"
                                         else "you are close to a person and no one is stopping you"),
            "setting": where(state, a.pos),
            "you": card(state, a, v),
            "the_other_person": {"name": v.name, "role": v.role.value, "looks_wealthy": v.credits > a.credits * 1.5 + 10,
                                 "badly_hurt": bool(v.wound_until), "hours_left_if_hurt": max(0, (v.wound_until - state.tick) // 12) if v.wound_until else None},
            "options": {k: OPTION_TEXT[d["kind"]].get(k, k) for k in d["options"]},
        }
        out.append(item)
        if len(out) >= limit:
            break
    return out


def parse_decisions(raw: str, requests: list[dict], dilemmas: dict[int, dict]) -> list[dict]:
    try:
        rows = json.loads(raw)["decisions"]
    except (TypeError, ValueError, KeyError):
        return []
    ids = {r["id"] for r in requests}
    out = []
    for row in rows if isinstance(rows, list) else []:
        try:
            did, choice = int(row["id"]), str(row["choice"]).strip().lower()
        except (KeyError, TypeError, ValueError):
            continue
        d = dilemmas.get(did)
        if did in ids and d is not None and choice in d["options"]:
            out.append({"id": did, "choice": choice, "reason": str(row.get("reason", "")).strip()[:180]})
    return out


class DecisionOrchestrator:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], provider_factory: Callable[[], dict[str, Provider]]) -> None:
        self._sessionmaker = sessionmaker
        self._provider_factory = provider_factory
        self._busy = False
        self._last_attempt = 0.0
        self._seen: set[int] = set()
        self._mode_sent = False
        self.status: dict = {"enabled": settings.decision_enabled, "asked": 0, "answered": 0, "last_provider": None, "last_error": None}

    def maybe_trigger(self, state: WorldState, world_id: uuid.UUID) -> list[asyncio.Task]:
        if not settings.decision_enabled:
            return []
        tasks: list[asyncio.Task] = []
        if state.decision_ttl != settings.decision_ttl_ticks and not self._mode_sent:
            self._mode_sent = True
            tasks.append(asyncio.create_task(self._enable(world_id), name=f"decision-mode-{world_id}"))
        if self._busy or time.monotonic() - self._last_attempt < settings.decision_slot_seconds + 1:
            return tasks
        requests = open_requests(state, settings.decision_max_batch, self._seen)
        if not requests:
            return tasks
        self._last_attempt = time.monotonic()
        self._busy = True
        self._seen.update(r["id"] for r in requests)
        if len(self._seen) > 500:
            self._seen = set(sorted(self._seen)[-200:])
        payload = json.dumps({"time": {"tick": state.tick}, "dilemmas": requests}, ensure_ascii=False)
        dil = {d["id"]: dict(d) for d in state.dilemmas}
        tasks.append(asyncio.create_task(self._run(world_id, requests, payload, dil), name=f"decide-{world_id}-{state.tick}"))
        return tasks

    async def _enable(self, world_id: uuid.UUID) -> None:
        try:
            async with self._sessionmaker() as session:
                await repo.enqueue_command(session, world_id, "set_decision_mode", {"ttl": settings.decision_ttl_ticks},
                                           idempotency_key=f"decmode:{world_id}")
        except Exception as exc:  # noqa: BLE001
            self._mode_sent = False
            self.status["last_error"] = repr(exc)[:160]

    async def _run(self, world_id, requests, payload, dil) -> None:  # noqa: ANN001
        try:
            self.status["asked"] += len(requests)
            async with self._sessionmaker() as session:
                gateway = AIGateway(session, self._provider_factory())
                result = await gateway.complete("decision", SYSTEM, payload, world_id, max_tokens=900, timeout=9.0)
                await session.commit()
            if result is None:
                self.status["last_error"] = "no provider had budget; engine rules apply"
                return
            raw, provider = result
            answers = parse_decisions(raw, requests, dil)
            if not answers:
                self.status["last_error"] = "model reply had no usable decisions"
                return
            self.status.update(last_provider=provider, last_error=None)
            self.status["answered"] += len(answers)
            for ans in answers:
                async with self._sessionmaker() as session:
                    await repo.enqueue_command(session, world_id, "resolve_dilemma", ans, idempotency_key=f"dilemma:{world_id}:{ans['id']}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001  a decision failure must never touch the world loop
            self.status["last_error"] = repr(exc)[:160]
            logger.exception("decision round failed for world %s", world_id)
        finally:
            self._busy = False
