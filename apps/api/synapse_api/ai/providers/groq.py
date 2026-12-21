"""Groq adapter (guide §09 "primary").

Uses the OpenAI-compatible chat completions endpoint with JSON-schema
structured output. Not exercised against a live account from this sandbox —
its network allowlist does not include api.groq.com — so this is correct
to the published API shape but unverified end-to-end until run from an
environment with real egress and a real GROQ_API_KEY. Flagged in ROADMAP,
not silently assumed to work.
"""

from __future__ import annotations

import httpx

from ..contract import PROMPT_SYSTEM, DecisionRequest, DecisionResponse, build_user_payload, parse_response
from .base import Provider

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string"},
        "target_id": {"type": ["integer", "null"]},
        "resource": {"type": ["string", "null"]},
        "quantity": {"type": "integer"},
        "reason_summary": {"type": "string"},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["action", "reason_summary"],
    "additionalProperties": False,
}


class GroqProvider(Provider):
    def __init__(self, api_key: str, model: str, max_output_tokens: int = 300, timeout_seconds: float = 15.0) -> None:
        self.name = "groq"
        self._api_key = api_key
        self._model = model
        self._max_output_tokens = max_output_tokens
        self._timeout = timeout_seconds

    async def propose(self, request: DecisionRequest) -> DecisionResponse | None:
        self.last_usage_tokens = None
        import json

        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": PROMPT_SYSTEM},
                {"role": "user", "content": json.dumps(build_user_payload(request))},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "citizen_decision", "schema": RESPONSE_SCHEMA},
            },
            "max_completion_tokens": self._max_output_tokens,
            "reasoning_effort": "low",
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(ENDPOINT, json=body, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            self.last_usage_tokens = data.get("usage", {}).get("total_tokens")
            raw = data["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError):
            return None
        return parse_response(raw, request)

    async def complete_json(self, system: str, user: str, max_tokens: int = 900, timeout: float = 25.0) -> str | None:
        self.last_usage_tokens = None
        body = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
            "max_completion_tokens": max_tokens,
            "temperature": 0.9,
            "reasoning_effort": "low",
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(ENDPOINT, json=body, headers={"Authorization": f"Bearer {self._api_key}"})
                resp.raise_for_status()
                data = resp.json()
                self.last_usage_tokens = data.get("usage", {}).get("total_tokens")
                return data["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return None
