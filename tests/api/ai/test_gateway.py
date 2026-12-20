import uuid

import pytest

from synapse_api.ai.contract import DecisionRequest, DecisionResponse
from synapse_api.ai.gateway import AIGateway
from synapse_api.ai.providers.fake import FakeProvider
from synapse_api.config import settings


@pytest.fixture(autouse=True)
def _enable_groq(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    yield
    monkeypatch.setattr(settings, "groq_api_key", "")


def _request(**overrides):
    defaults = dict(
        world_id=uuid.uuid4(),
        citizen_id=0,
        observed_tick=1,
        state_version=1,
        role="gatherer",
        needs={"hunger": 800, "thirst": 100, "energy": 900},
        allowed_actions=["eat", "rest", "gather"],
        category="citizen_decision",
    )
    defaults.update(overrides)
    return DecisionRequest(**defaults)


async def test_gateway_returns_response_and_provider_name(sessionmaker):
    async with sessionmaker() as session:
        gateway = AIGateway(session, {"groq_primary": FakeProvider("groq_primary")})
        result = await gateway.propose(_request(), uuid.uuid4())
    assert result is not None
    response, provider_name = result
    assert provider_name == "groq_primary"
    assert isinstance(response, DecisionResponse)


async def test_gateway_falls_back_to_next_provider_on_none_response(sessionmaker):
    broken = FakeProvider("groq_primary", respond=lambda req: None)
    async with sessionmaker() as session:
        gateway = AIGateway(session, {
            "groq_primary": broken,
            "groq_secondary": FakeProvider("groq_secondary"),
        })
        result = await gateway.propose(_request(), uuid.uuid4())
    assert result is not None
    _, provider_name = result
    assert provider_name == "groq_secondary"
    assert len(broken.calls) == 1  # the broken provider was tried, then abandoned


async def test_gateway_returns_none_when_no_provider_available(sessionmaker, monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "")
    async with sessionmaker() as session:
        gateway = AIGateway(session, {"groq_primary": FakeProvider("groq_primary")})
        result = await gateway.propose(_request(), uuid.uuid4())
    assert result is None
