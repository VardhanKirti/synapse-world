import pytest

from synapse_domain import Engine, PRESETS, generate_world
from synapse_domain.commands import CommandRejected, apply_command
from synapse_domain.events import EventSink
from synapse_domain.model import Resource


def new_engine():
    return Engine(generate_world(PRESETS["baseline"].with_overrides(seed=7)))


def _give(engine, citizen_id, resource, qty):
    engine.state.citizens[citizen_id].inventory[resource] = qty


def test_propose_trade_rejects_without_enough_inventory():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 0)
    sink = EventSink(engine.state)
    ok = apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 1, "give_resource": "food", "give_qty": 3,
         "want_resource": "water", "want_qty": 2}, sink, "test", 1,
    )
    assert ok is False
    assert engine.state.citizens[1].pending_offer is None


def test_propose_trade_rejects_self_trade():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 5)
    sink = EventSink(engine.state)
    ok = apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 0, "give_resource": "food", "give_qty": 3,
         "want_resource": "water", "want_qty": 2}, sink, "test", 1,
    )
    assert ok is False


def test_accept_trade_atomically_swaps_inventory():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 5)
    _give(engine, 1, Resource.WATER, 5)
    sink = EventSink(engine.state)
    apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 1, "give_resource": "food", "give_qty": 3,
         "want_resource": "water", "want_qty": 2}, sink, "test", 1,
    )
    ok = apply_command(engine.state, "respond_trade", {"citizen_id": 1, "response": "accept"}, sink, "test", 2)
    assert ok is True
    c0, c1 = engine.state.citizens[0], engine.state.citizens[1]
    assert c0.inventory[Resource.FOOD] == 2
    assert c0.inventory[Resource.WATER] == 2
    assert c1.inventory[Resource.FOOD] == 3
    assert c1.inventory[Resource.WATER] == 3
    assert c1.pending_offer is None


def test_accept_rechecks_preconditions_and_rejects_if_stale():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 5)
    _give(engine, 1, Resource.WATER, 5)
    sink = EventSink(engine.state)
    apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 1, "give_resource": "food", "give_qty": 3,
         "want_resource": "water", "want_qty": 2}, sink, "test", 1,
    )
    engine.state.citizens[0].inventory[Resource.FOOD] = 0  # proposer spent it on something else meanwhile
    ok = apply_command(engine.state, "respond_trade", {"citizen_id": 1, "response": "accept"}, sink, "test", 2)
    assert ok is False
    assert engine.state.citizens[1].pending_offer is None  # one-shot: cleared even though it failed


def test_reject_clears_offer_with_no_transfer():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 5)
    sink = EventSink(engine.state)
    apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 1, "give_resource": "food", "give_qty": 3,
         "want_resource": "water", "want_qty": 2}, sink, "test", 1,
    )
    ok = apply_command(engine.state, "respond_trade", {"citizen_id": 1, "response": "reject"}, sink, "test", 2)
    assert ok is True
    assert engine.state.citizens[0].inventory[Resource.FOOD] == 5  # untouched
    assert engine.state.citizens[1].pending_offer is None


def test_counteroffer_flips_roles_and_is_capped_at_two():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 5)
    _give(engine, 1, Resource.WATER, 5)
    sink = EventSink(engine.state)
    apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 1, "give_resource": "food", "give_qty": 3,
         "want_resource": "water", "want_qty": 2}, sink, "test", 1,
    )
    # First counter: citizen 1 proposes back to citizen 0.
    ok = apply_command(
        engine.state, "respond_trade",
        {"citizen_id": 1, "response": "counter",
         "counter_give_resource": "water", "counter_give_qty": 1,
         "counter_want_resource": "food", "counter_want_qty": 1}, sink, "test", 2,
    )
    assert ok is True
    offer = engine.state.citizens[0].pending_offer
    assert offer is not None
    assert offer.from_id == 1 and offer.to_id == 0
    assert offer.counter_count == 1

    # Second counter: citizen 0 counters back.
    ok = apply_command(
        engine.state, "respond_trade",
        {"citizen_id": 0, "response": "counter",
         "counter_give_resource": "food", "counter_give_qty": 1,
         "counter_want_resource": "water", "counter_want_qty": 1}, sink, "test", 3,
    )
    assert ok is True
    offer2 = engine.state.citizens[1].pending_offer
    assert offer2.counter_count == 2

    # A third counter would exceed the limit of two.
    ok = apply_command(
        engine.state, "respond_trade",
        {"citizen_id": 1, "response": "counter",
         "counter_give_resource": "water", "counter_give_qty": 1,
         "counter_want_resource": "food", "counter_want_qty": 1}, sink, "test", 4,
    )
    assert ok is False
    assert engine.state.citizens[1].pending_offer is None


def test_offer_expires_by_tick():
    engine = new_engine()
    _give(engine, 0, Resource.FOOD, 5)
    sink = EventSink(engine.state)
    apply_command(
        engine.state, "propose_trade",
        {"from_id": 0, "to_id": 1, "give_resource": "food", "give_qty": 1,
         "want_resource": "water", "want_qty": 1, "expires_in": 1}, sink, "test", 1,
    )
    engine.state.tick += 5
    ok = apply_command(engine.state, "respond_trade", {"citizen_id": 1, "response": "accept"}, sink, "test", 2)
    assert ok is False
    assert engine.state.citizens[1].pending_offer is None
