"""Provider routing (guide §09/§10).

Each decision category has a primary provider and an ordered fallback list.
A fallback is only used if it has its own available scheduled slot and
budget right now — paid inference (Claude) is never substituted in for a
free-tier category, and Claude is only ever reached via the "audit"
category.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from .budget import BudgetLedger, provider_enabled
from .contract import Category, DecisionRequest, DecisionResponse, PROMPT_SYSTEM, build_user_payload
from .providers.base import Provider
from .providers.claude import ClaudeProvider
from .providers.gemini import GeminiProvider
from .providers.groq import GroqProvider

ROUTING: dict[Category, list[str]] = {
    "citizen_decision": ["groq_primary", "groq_secondary"],
    "negotiation": ["groq_primary", "groq_secondary"],
    "complex_case": ["groq_secondary", "groq_primary"],
    "policy_decision": ["gemini"],
    "evaluation": ["gemini"],
    "audit": ["claude"],
    "dialogue": ["gemini", "groq_primary", "groq_secondary"],
    "decision": ["gemini", "groq_primary", "groq_secondary"],
}

# "Use asyncio.Semaphore(2) globally and one in-flight request per provider
# initially" (guide §07 "Async design"). Module-level so it is shared across
# every gateway instance within this process, matching the one-process
# world-runner architecture (ADR-0001).
_COOLDOWN_UNTIL: dict[str, float] = {}
_FAILS: dict[str, int] = {}
_GLOBAL_SEMAPHORE = asyncio.Semaphore(2)
_PROVIDER_LOCKS: dict[str, asyncio.Lock] = {name: asyncio.Lock() for name in (
    "groq_primary", "groq_secondary", "gemini", "claude",
)}


def build_providers() -> dict[str, Provider]:
    """Construct the real adapters currently enabled by configuration.

    A provider with no key configured is simply left out — the gateway's
    ``ROUTING`` lookup then finds nothing for that slot and moves on to the
    next fallback (or no proposal at all), the same as if it had no budget.
    """
    providers: dict[str, Provider] = {}
    if settings.groq_api_key:
        providers["groq_primary"] = GroqProvider(settings.groq_api_key, settings.groq_primary_model)
        providers["groq_secondary"] = GroqProvider(settings.groq_api_key, settings.groq_secondary_model)
    if settings.gemini_api_key:
        providers["gemini"] = GeminiProvider(settings.gemini_api_key, settings.gemini_model)
    if provider_enabled("claude"):
        providers["claude"] = ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
    return providers


class AIGateway:
    def __init__(self, session: AsyncSession, providers: dict[str, Provider]) -> None:
        self.ledger = BudgetLedger(session)
        self.providers = providers

    async def propose(
        self, request: DecisionRequest, world_id: uuid.UUID, provider_order: list[str] | None = None,
    ) -> tuple[DecisionResponse, str] | None:
        """Try each routed provider in order; return (response, provider_name)
        for the first one that has budget and returns a legal proposal."""
        for name in (provider_order if provider_order is not None else ROUTING.get(request.category, [])):
            provider = self.providers.get(name)
            if provider is None:
                continue
            reservation = await self.ledger.reserve(name, request.category, world_id, reserved_tokens=len(PROMPT_SYSTEM.encode("utf-8")) + len(json.dumps(build_user_payload(request)).encode("utf-8")) + 1024)
            await self.ledger.session.commit()  # durable charge before external request
            if reservation is None:
                continue  # no slot/budget for this provider right now; try next
            lock = _PROVIDER_LOCKS[name]
            async with _GLOBAL_SEMAPHORE, lock:
                try:
                    response = await asyncio.wait_for(
                        provider.propose(request), timeout=request.deadline_seconds,
                    )
                except (TimeoutError, asyncio.TimeoutError):
                    response = None
                actual_tokens = provider.last_usage_tokens
            if response is None:
                await self.ledger.fail(reservation, actual_tokens=actual_tokens)
                await self.ledger.session.commit()
                continue  # on 429/timeout/invalid output, local policy handles it; never retry in a loop
            await self.ledger.commit(reservation, actual_tokens=actual_tokens)
            await self.ledger.session.commit()
            return response, name
        return None

    @staticmethod
    def _cooling(name: str) -> bool:
        return time.monotonic() < _COOLDOWN_UNTIL.get(name, 0.0)

    @staticmethod
    def _note(name: str, ok: bool) -> None:
        """Circuit breaker for the free-form layers: a provider that keeps failing (rate-limited, bad key) is skipped
        for 30 s, doubling up to 10 minutes, instead of burning a slot and a round of chat on every attempt."""
        if ok:
            _FAILS[name] = 0
            _COOLDOWN_UNTIL.pop(name, None)
        else:
            _FAILS[name] = _FAILS.get(name, 0) + 1
            _COOLDOWN_UNTIL[name] = time.monotonic() + min(600.0, 30.0 * 2 ** (_FAILS[name] - 1))

    async def complete(self, category: Category, system: str, user: str, world_id: uuid.UUID, max_tokens: int = 900,
                       timeout: float = 25.0) -> tuple[str, str] | None:
        """Raw JSON completion for the dialogue layer, with the same slot/budget gate as ``propose``."""
        for name in ROUTING.get(category, []):
            provider = self.providers.get(name)
            if provider is None or self._cooling(name):
                continue
            reservation = await self.ledger.reserve(name, category, world_id, reserved_tokens=len(system.encode("utf-8")) + len(user.encode("utf-8")) + max_tokens + 128)
            await self.ledger.session.commit()  # durable charge before external request
            if reservation is None:
                continue
            async with _GLOBAL_SEMAPHORE, _PROVIDER_LOCKS[name]:
                try:
                    raw = await asyncio.wait_for(provider.complete_json(system, user, max_tokens, timeout), timeout=timeout + 5)
                except (TimeoutError, asyncio.TimeoutError):
                    raw = None
                actual_tokens = provider.last_usage_tokens
            self._note(name, bool(raw))
            if not raw:
                await self.ledger.fail(reservation, actual_tokens=actual_tokens)
                await self.ledger.session.commit()
                continue
            await self.ledger.commit(reservation, actual_tokens=actual_tokens)
            await self.ledger.session.commit()
            return raw, name
        return None
