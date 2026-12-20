from synapse_domain import Engine, PRESETS, generate_world, state_hash
from synapse_domain.serialize import from_dict, to_dict


def test_snapshot_roundtrip_preserves_hash():
    engine = Engine(generate_world(PRESETS["baseline"].with_overrides(seed=5)))
    engine.run(250)
    before = state_hash(engine.state)
    restored = from_dict(to_dict(engine.state))
    assert state_hash(restored) == before


def test_restored_snapshot_continues_deterministically():
    engine = Engine(generate_world(PRESETS["baseline"].with_overrides(seed=5)))
    engine.run(100)
    snap = to_dict(engine.state)

    a = Engine(from_dict(snap))
    a.run(50)
    b = Engine(from_dict(snap))
    b.run(50)
    assert state_hash(a.state) == state_hash(b.state)
