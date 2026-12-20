import uuid

import pytest

from synapse_api.ai.contract import DecisionRequest, DecisionResponse, parse_response


def _request(**overrides):
    defaults = dict(
        world_id=uuid.uuid4(),
        citizen_id=0,
        observed_tick=10,
        state_version=10,
        role="gatherer",
        needs={"hunger": 800, "thirst": 100, "energy": 900},
        allowed_actions=["eat", "rest", "gather"],
    )
    defaults.update(overrides)
    return DecisionRequest(**defaults)


def test_decision_response_rejects_overlong_reason_summary():
    with pytest.raises(Exception):
        DecisionResponse(action="eat", reason_summary="x" * 161)


def test_decision_response_rejects_illegal_quantity():
    with pytest.raises(Exception):
        DecisionResponse(action="gather", quantity=999)


def test_parse_response_accepts_valid_json():
    req = _request()
    raw = '{"action": "eat", "reason_summary": "hungry"}'
    result = parse_response(raw, req)
    assert result is not None
    assert result.action == "eat"


def test_parse_response_rejects_malformed_json():
    req = _request()
    assert parse_response("not json", req) is None


def test_parse_response_rejects_action_outside_allowed_set():
    req = _request()
    raw = '{"action": "explore", "reason_summary": "wander off"}'  # not in allowed_actions
    assert parse_response(raw, req) is None
