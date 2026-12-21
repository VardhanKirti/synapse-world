"""Gemini adapter (guide §09 "secondary").

Uses the generateContent REST endpoint with a JSON response schema. Not
exercised against a live account from this sandbox — its network allowlist
does not include generativelanguage.googleapis.com — so this is correct to
the published API shape but unverified end-to-end until run with a real
GEMINI_API_KEY from an environment with real egress.
"""

from __future__ import annotations

import httpx

from ..contract import PROMPT_SYSTEM, DecisionRequest, DecisionResponse, build_user_payload, parse_response
from .base import Provider

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string"},
        "target_id": {"type": "integer", "nullable": True},
        "resource": {"type": "string", "nullable": True},
        "quantity": {"type": "integer"},
        "reason_summary": {"type": "string"},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["action", "reason_summary"],
}


class GeminiProvider(Provider):
    def __init__(self, api_key: str, model: str, timeout_seconds: float = 15.0) -> None:
        self.name = "gemini"
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    async def propose(self, request: DecisionRequest) -> DecisionResponse | None:
        self.last_usage_tokens = None
        import json

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": PROMPT_SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(build_user_payload(request))}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": RESPONSE_SCHEMA,
                "maxOutputTokens": 400,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(url, json=body, params={"key": self._api_key})
                resp.raise_for_status()
                data = resp.json()
            self.last_usage_tokens = data.get("usageMetadata", {}).get("totalTokenCount")
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError):
            return None
        return parse_response(raw, request)

    async def complete_json(self, system: str, user: str, max_tokens: int = 900, timeout: float = 25.0) -> str | None:
        self.last_usage_tokens = None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_tokens, "temperature": 0.9},
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, json=body, params={"key": self._api_key})
                resp.raise_for_status()
                data = resp.json()
                self.last_usage_tokens = data.get("usageMetadata", {}).get("totalTokenCount")
                return data["candidates"][0]["content"]["parts"][0]["text"]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return None
