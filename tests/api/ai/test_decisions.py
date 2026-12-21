"""Pure tests of the model-chosen decision layer (no database, no network)."""

import json

from synapse_api.ai.decisions import open_requests, parse_decisions
from synapse_domain import Engine, PRESETS, generate_world
from synapse_domain.commands import apply_command
from synapse_domain.events import EventSink
from synapse_domain.model import Role


def _scene():
    s = generate_world(PRESETS["baseline"].with_overrides(seed=7, population=32))
    e = Engine(s)
    a, v = [c for c in s.citizens if c.role is Role.GATHERER][:2]
    for c in s.citizens:
        if c.id not in (a.id, v.id):
            c.alive = False
    a.pos = v.pos
    a.traits.compassion, a.traits.morality = 0, 100
    e.life.injure(v, "accident", EventSink(s))
    apply_command(s, "set_decision_mode", {"ttl": 30}, EventSink(s), "api", 1)
    e.step()
    return s


def test_open_dilemmas_become_briefings_once():
    s = _scene()
    seen: set[int] = set()
    reqs = open_requests(s, 6, seen)
    assert len(reqs) == 1 and set(reqs[0]["options"]) >= {"help", "ignore"}
    json.dumps(reqs)                                     # serialisable
    assert "id" in reqs[0]["you"] and reqs[0]["the_other_person"]["badly_hurt"]
    seen.add(reqs[0]["id"])
    assert open_requests(s, 6, seen) == []


def test_only_offered_options_for_known_dilemmas_are_accepted():
    s = _scene()
    reqs = open_requests(s, 6, set())
    did = reqs[0]["id"]
    dil = {d["id"]: d for d in s.dilemmas}
    good = json.dumps({"decisions": [{"id": did, "choice": "HELP", "reason": "x" * 400}]})
    out = parse_decisions(good, reqs, dil)
    assert out == [{"id": did, "choice": "help", "reason": "x" * 180}]
    for bad in ('{"decisions":[{"id":%d,"choice":"murder"}]}' % did, '{"decisions":[{"id":999,"choice":"help"}]}', "not json", '{"decisions":5}'):
        assert parse_decisions(bad, reqs, dil) == []
