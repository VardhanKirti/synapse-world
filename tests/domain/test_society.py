from synapse_domain import Engine, PRESETS, from_dict, generate_world, state_hash, to_dict
from synapse_domain.clock import TICKS_PER_DAY
from synapse_domain.events import EventSink
from synapse_domain.metrics import total_credits, resource_totals
from synapse_domain.model import Resource
from synapse_domain.society import daily_society, initialize_citizen


def test_profiles_are_distinct_and_persisted():
    state = generate_world(PRESETS["baseline"].with_overrides(population=32))
    Engine(state).step()
    assert len({c.ambition for c in state.citizens}) > 1
    assert all(c.savings_target > 0 and c.career_goal for c in state.citizens)
    assert state_hash(from_dict(to_dict(state))) == state_hash(state)


def test_elections_relief_and_business_preserve_credits():
    state = generate_world(PRESETS["baseline"].with_overrides(population=32))
    for c in state.citizens:
        initialize_citizen(c)
    state.tick = TICKS_PER_DAY
    citizen = state.citizens[0]
    state.settlements[citizen.home].treasury += citizen.credits
    citizen.credits = 0
    before = total_credits(state)
    events = EventSink(state)
    daily_society(state, events)
    assert any(e.kind == "leader_elected" for e in events.events)
    assert any(e.kind == "public_relief" for e in events.events)
    assert citizen.credits > 0
    assert total_credits(state) == before


def test_settlement_trade_moves_real_resources_and_payment():
    state = generate_world(PRESETS["baseline"])
    state.tick = TICKS_PER_DAY
    buyer,seller = state.settlements[:2]
    buyer.storage[Resource.FOOD] = 1
    seller.storage[Resource.FOOD] = 100
    before = resource_totals(state)
    credits = total_credits(state)
    events = EventSink(state)
    daily_society(state, events)
    assert any(e.kind == "settlement_trade" for e in events.events)
    assert buyer.storage[Resource.FOOD] > 1
    assert resource_totals(state) == before
    assert total_credits(state) == credits


def test_legacy_snapshot_keeps_legacy_rules():
    snapshot = to_dict(generate_world(PRESETS["baseline"]))
    del snapshot["society_version"]
    state = from_dict(snapshot)
    Engine(state).step()
    assert all(not c.ambition for c in state.citizens)


def test_shared_scarcity_creates_settlement_rivalry():
    state = generate_world(PRESETS["baseline"])
    state.tick = TICKS_PER_DAY
    for st in state.settlements:
        st.storage[Resource.FOOD] = 5
        st.storage[Resource.WATER] = 5
    events = EventSink(state)
    daily_society(state, events)
    assert any(e.kind == "settlement_rivalry" for e in events.events)
    assert state.settlements[0].policy["relation_1"] < 0
