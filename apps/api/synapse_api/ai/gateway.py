"""Provider routing (guide §09/§10).

Each decision category has a primary provider and an ordered fallback list.
A fallback is only used if it has its own available scheduled slot and
budget right now — paid inference (Claude) is never substituted in for a
free-tier category, and Claude is only ever reached via the "audit"
category.
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from .budget import BudgetLedger
from .contract import Category, DecisionRequest, DecisionResponse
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
}

# "Use asyncio.Semaphore(2) globally and one in-flight request per provider
# initially" (guide §07 "Async design"). Module-level so it is shared across
# every gateway instance within this process, matching the one-process
# world-runner architecture (ADR-0001).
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
    if settings.anthropic_api_key and settings.claude_monthly_usd_cap > 0:
        providers["claude"] = ClaudeProvider(settings.anthropic_api_key, settings.claude_model)
    return providers


class AIGateway:
    def __init__(self, session: AsyncSession, providers: dict[str, Provider]) -> None:
        self.ledger = BudgetLedger(session)
        self.providers = providers

    async def propose(
        self, request: DecisionRequest, world_id: uuid.UUID,
    ) -> tuple[DecisionResponse, str] | None:
        """Try each routed provider in order; return (response, provider_name)
        for the first one that has budget and returns a legal proposal."""
        for name in ROUTING.get(request.category, []):
            provider = self.providers.get(name)
            if provider is None:
                continue
            reservation = await self.ledger.reserve(name, request.category, world_id)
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
            if response is None:
                await self.ledger.fail(reservation)
                continue  # on 429/timeout/invalid output, local policy handles it; never retry in a loop
            await self.ledger.commit(reservation, actual_tokens=reservation.reserved_tokens)
            return response, name
        return None
