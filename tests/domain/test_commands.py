import pytest

from synapse_domain import Command, Engine, PRESETS, generate_world
from synapse_domain.commands import CommandRejected, apply_command
from synapse_domain.events import EventSink


def new_engine():
    return Engine(generate_world(PRESETS["baseline"].with_overrides(seed=9)))


def test_set_regeneration_rejects_out_of_range():
    engine = new_engine()
    sink = EventSink(engine.state)
    ok = apply_command(engine.state, "set_regeneration", {"resource": "water", "amount": 9999}, sink, "test", 1)
    assert ok is False
    assert sink.events[-1].kind == "command_rejected"


def test_set_regeneration_applies_in_range():
    from synapse_domain.model import Resource

    engine = new_engine()
    sink = EventSink(engine.state)
    ok = apply_command(engine.state, "set_regeneration", {"resource": "water", "amount": 4}, sink, "test", 1)
    assert ok is True
    assert engine.state.env.regen[Resource.WATER] == 4


def test_unknown_command_kind_is_rejected_not_raised():
    engine = new_engine()
    sink = EventSink(engine.state)
    assert apply_command(engine.state, "delete_world", {}, sink, "test", 1) is False


def test_unknown_parameter_is_rejected():
    engine = new_engine()
    sink = EventSink(engine.state)
    ok = apply_command(engine.state, "set_trade_friction", {"pct": 5, "extra": 1}, sink, "test", 1)
    assert ok is False


def test_engine_step_sorts_commands_by_sequence_not_arrival_order():
    engine = new_engine()
    cmds = [
        Command(2, "set_trade_friction", {"pct": 50}),
        Command(1, "set_trade_friction", {"pct": 10}),
    ]
    engine.step(cmds)
    assert engine.state.env.trade_friction_pct == 50  # seq 2 applied last, wins
