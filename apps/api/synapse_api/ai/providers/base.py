"""Common provider interface.

A provider's ``propose`` either returns a schema-valid proposal or ``None``.
``None`` covers every failure mode (timeout, 429, invalid JSON, provider
error) uniformly: the gateway's fallback is always "use local policy",
never "try to fix the provider's output".
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..contract import DecisionRequest, DecisionResponse


class Provider(ABC):
    name: str
    last_usage_tokens: int | None = None

    @abstractmethod
    async def propose(self, request: DecisionRequest) -> DecisionResponse | None:
        ...

    async def complete_json(self, system: str, user: str, max_tokens: int = 900, timeout: float = 25.0) -> str | None:
        """Free-form JSON completion used by the dialogue layer. Returns the raw reply text or None on any failure."""
        return None
