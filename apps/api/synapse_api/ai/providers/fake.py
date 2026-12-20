"""Deterministic in-process provider for tests and offline development.

Never calls a network. Lets the gateway/orchestrator pipeline (dedupe, rank,
reserve quota, invoke, validate, recheck, apply-or-fallback) be exercised and
tested end-to-end before any real provider key exists, per the guide's
"typed proposal pipeline and fake provider" milestone (§ "W7").
"""

from __future__ import annotations

from collections.abc import Callable

from ..contract import DecisionRequest, DecisionResponse
from .base import Provider


class FakeProvider(Provider):
    def __init__(
        self,
        name: str = "fake",
        respond: Callable[[DecisionRequest], DecisionResponse | None] | None = None,
    ) -> None:
        self.name = name
        self._respond = respond or self._default
        self.calls: list[DecisionRequest] = []

    @staticmethod
    def _default(request: DecisionRequest) -> DecisionResponse | None:
        if not request.allowed_actions:
            return None
        return DecisionResponse(
            action=request.allowed_actions[0],
            reason_summary="fake provider: first legal action",
        )

    async def propose(self, request: DecisionRequest) -> DecisionResponse | None:
        self.calls.append(request)
        return self._respond(request)
