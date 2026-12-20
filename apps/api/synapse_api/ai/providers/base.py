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

    @abstractmethod
    async def propose(self, request: DecisionRequest) -> DecisionResponse | None:
        ...
