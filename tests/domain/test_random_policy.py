from synapse_domain import Engine, PRESETS, RandomPolicy, generate_world


def test_random_policy_runs_without_crashing_and_stays_deterministic():
    state_a = generate_world(PRESETS["baseline"].with_overrides(seed=42))
    state_b = generate_world(PRESETS["baseline"].with_overrides(seed=42))
    engine_a = Engine(state_a, policy_factory=RandomPolicy)
    engine_b = Engine(state_b, policy_factory=RandomPolicy)
    engine_a.run(200)
    engine_b.run(200)
    from synapse_domain.serialize import state_hash

    assert state_hash(engine_a.state) == state_hash(engine_b.state)


def test_random_policy_decisions_are_tagged_as_random():
    state = generate_world(PRESETS["baseline"].with_overrides(seed=1))
    engine = Engine(state, policy_factory=RandomPolicy)
    engine.run(5)
    tagged = [c for c in engine.state.citizens if c.decision is not None]
    assert tagged
    assert all(c.decision.source == "random" for c in tagged)
