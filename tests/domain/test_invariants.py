"""Property-based invariants that must hold over long, randomized runs."""

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from synapse_domain import Engine, PRESETS, generate_world
from synapse_domain.model import RESOURCES


def run_and_check(seed: int, ticks: int) -> None:
    config = PRESETS["baseline"].with_overrides(seed=seed, population=12)
    state = generate_world(config)
    engine = Engine(state)
    seen_ids = set()
    for _ in range(ticks):
        engine.step()
        s = engine.state
        for c in s.citizens:
            assert c.health >= 0 and c.energy >= 0 and c.hunger >= 0 and c.thirst >= 0
            for r in RESOURCES:
                assert c.inventory[r] >= 0
            assert s.map.in_bounds(*s.map.xy(c.pos))
            assert s.map.walkable(c.pos), "citizen standing on non-walkable tile"
        for st_ in s.settlements:
            for r in RESOURCES:
                assert st_.storage[r] >= 0
            assert st_.treasury >= 0
            assert 0 <= st_.integrity <= 1000
        for i, stock in enumerate(s.map.stock):
            assert 0 <= stock <= s.map.capacity[i]
        # Conservation: nothing is created or destroyed outside produced/consumed.
        from synapse_domain.metrics import resource_totals, total_credits

        totals = resource_totals(s)
        for r in RESOURCES:
            expected = s.initial_totals[r] + s.produced[r] - s.consumed[r]
            assert totals[r] == expected, (r, totals[r], expected)
        assert total_credits(s) == s.initial_credits
        seen_ids.add(len(s.citizens))
    assert seen_ids == {len(engine.state.citizens)}


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(seed=st.integers(min_value=0, max_value=2**31 - 1))
def test_invariants_hold_for_many_seeds(seed: int) -> None:
    run_and_check(seed, ticks=150)


def test_invariants_hold_over_a_long_run() -> None:
    run_and_check(seed=123, ticks=2000)


def test_invariants_survive_interleaved_scenario_commands() -> None:
    """A scenario's scheduled commands must never break conservation or ranges."""
    from synapse_domain.metrics import resource_totals, total_credits
    from synapse_domain.model import RESOURCES

    for name in ("water_crisis", "trade_boom"):
        state = generate_world(PRESETS[name].with_overrides(seed=17))
        engine = Engine(state)
        for _ in range(400):
            engine.step()
            s = engine.state
            totals = resource_totals(s)
            for r in RESOURCES:
                assert totals[r] == s.initial_totals[r] + s.produced[r] - s.consumed[r]
            assert total_credits(s) == s.initial_credits
