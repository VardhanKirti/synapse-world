"""Claude adapter (guide §09 "optional premium").

Disabled by default; the gateway never reserves a Claude slot unless
``ANTHROPIC_API_KEY`` is set *and* ``CLAUDE_MONTHLY_USD_CAP`` is above zero
(see ``synapse_api.ai.budget.provider_enabled``). Uses the Messages API and
asks for a single JSON object in the reply (no tool-use dependency, to keep
the same parsing path as the other two providers). Not exercised against a
live account from this sandbox — its network allowlist does not include
api.anthropic.com — so this is correct to the published API shape but
unverified end-to-end until run with a real key and a real cap.
"""

from __future__ import annotations

import httpx

from ..contract import PROMPT_SYSTEM, DecisionRequest, DecisionResponse, build_user_payload, parse_response
from .base import Provider

ENDPOINT = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


class ClaudeProvider(Provider):
    def __init__(self, api_key: str, model: str, timeout_seconds: float = 15.0) -> None:
        self.name = "claude"
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    async def propose(self, request: DecisionRequest) -> DecisionResponse | None:
        self.last_usage_tokens = None
        import json

        body = {
            "model": self._model,
            "max_tokens": 400,
            "system": PROMPT_SYSTEM + " Reply with the JSON object only, nothing else.",
            "messages": [{"role": "user", "content": json.dumps(build_user_payload(request))}],
        }
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(ENDPOINT, json=body, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            self.last_usage_tokens = sum(data["usage"].get(key, 0) for key in ("input_tokens", "output_tokens")) if "usage" in data else None
            raw = data["content"][0]["text"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError):
            return None
        return parse_response(raw, request)

    async def complete_json(self, system: str, user: str, max_tokens: int = 900, timeout: float = 25.0) -> str | None:
        self.last_usage_tokens = None
        body = {
            "model": self._model,
            "max_tokens": max_tokens,
            "system": system + " Reply with the JSON object only, nothing else.",
            "messages": [{"role": "user", "content": user}],
        }
        headers = {"x-api-key": self._api_key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(ENDPOINT, json=body, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                self.last_usage_tokens = sum(data["usage"].get(key, 0) for key in ("input_tokens", "output_tokens")) if "usage" in data else None
                return data["content"][0]["text"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return None
