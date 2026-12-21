import httpx
import pytest

from synapse_api.ai.providers.groq import GroqProvider
from synapse_api.ai.providers.gemini import GeminiProvider


@pytest.mark.parametrize("provider,body", [
    (GroqProvider("test","model"), {"choices":[{"message":{"content":"{}"}}], "usage":{"total_tokens":123}}),
    (GeminiProvider("test","model"), {"candidates":[{"content":{"parts":[{"text":"{}"}]}}], "usageMetadata":{"totalTokenCount":123}}),
])
async def test_actual_provider_usage_is_read_without_live_request(monkeypatch, provider, body):
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))
    assert await provider.complete_json("system","prompt") == "{}"
    assert provider.last_usage_tokens == 123
