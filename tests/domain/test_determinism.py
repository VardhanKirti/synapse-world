"""Core reproducibility guarantee: same seed + same commands => same hash."""

from synapse_domain import Command, Engine, PRESETS, generate_world, state_hash


def run(scenario: str, ticks: int, seed: int = 7) -> str:
    config = PRESETS[scenario].with_overrides(seed=seed)
    engine = Engine(generate_world(config))
    engine.run(ticks)
    return state_hash(engine.state)


def test_identical_seed_yields_identical_hash():
    assert run("baseline", 500) == run("baseline", 500)


def test_different_seed_yields_different_hash():
    assert run("baseline", 200, seed=1) != run("baseline", 200, seed=2)


def test_identical_commands_yield_identical_hash():
    def go() -> str:
        engine = Engine(generate_world(PRESETS["baseline"].with_overrides(seed=3)))
        for t in range(300):
            cmds = []
            if t == 50:
                cmds = [Command(1, "set_trade_friction", {"pct": 10})]
            engine.step(cmds)
        return state_hash(engine.state)

    assert go() == go()


def test_scenarios_are_reproducible_across_full_runs():
    for name in PRESETS:
        assert run(name, 400) == run(name, 400)
