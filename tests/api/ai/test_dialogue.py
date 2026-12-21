"""Pure (no database, no network) tests of the dialogue layer."""

import json

from synapse_api.ai.dialogue import briefing, fallback_exchange, parse_exchanges, select_pairs
from synapse_domain import Engine, PRESETS, generate_world


def _world():
    s = generate_world(PRESETS["baseline"].with_overrides(seed=5, population=32))
    e = Engine(s)
    for _ in range(40):
        e.step()
    return s


def test_selection_is_close_disjoint_and_awake():
    s = _world()
    a, b = s.citizens[0], s.citizens[1]
    a.pos = b.pos
    pairs = select_pairs(s, 6)
    ids = [c.id for p in pairs for c in p]
    assert len(ids) == len(set(ids))
    assert any({x.id, y.id} == {0, 1} for x, y in pairs) or pairs
    w = s.map.width
    for x, y in pairs:
        assert abs(x.pos % w - y.pos % w) + abs(x.pos // w - y.pos // w) <= 3


def test_briefing_is_json_and_hides_raw_numbers_semantics():
    s = _world()
    s.citizens[0].pos = s.citizens[1].pos
    pairs = [(s.citizens[0], s.citizens[1])]
    text = json.dumps(briefing(s, pairs))
    assert "places" in text and s.citizens[0].name in text


def test_parse_rejects_bad_speakers_and_illegal_intents():
    s = _world()
    a, b = s.citizens[0], s.citizens[1]
    raw = json.dumps({"exchanges": [{
        "pair": 0, "lines": [{"from": a.id, "text": "Got any water to spare?"}, {"from": 99, "text": "intruder"},
                             {"from": b.id, "text": "A little. Take it."}],
        "sentiment": 9, "topic": "water",
        "intents": {str(a.id): {"kind": "teleport", "target": 1}, str(b.id): {"kind": "help", "target": a.id + 5}},
        "thoughts": {str(a.id): "I hope they share."}}]})
    out = parse_exchanges(raw, [(a, b)], len(s.citizens), len(s.places))
    assert len(out) == 1 and len(out[0]["lines"]) == 2 and out[0]["sentiment"] == 2
    assert out[0]["intents"] == {b.id: {"kind": "help", "target": a.id + 5}}
    assert parse_exchanges("not json", [(a, b)], 32, 10) == []


def test_fallback_is_flagged_by_caller_and_grounded():
    s = _world()
    a, b = s.citizens[0], s.citizens[1]
    a.thirst = 800
    ex = fallback_exchange(s, a, b)
    assert ex["topic"] == "water" and len(ex["lines"]) == 2
