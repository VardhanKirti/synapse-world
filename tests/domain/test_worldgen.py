from collections import deque

from synapse_domain import PRESETS, generate_world
from synapse_domain.model import Role
from synapse_domain.worldgen import roles_for


def test_role_allocation_matches_spec_for_twelve():
    roles = roles_for(12)
    counts = {r: roles.count(r) for r in Role}
    assert counts[Role.GATHERER] == 4
    assert counts[Role.BUILDER] == 2
    assert counts[Role.TRADER] == 2
    assert counts[Role.SCOUT] == 2
    assert counts[Role.MEDIATOR] == 1
    assert counts[Role.STEWARD] == 1


def test_all_citizens_spawn_on_walkable_reachable_tiles():
    state = generate_world(PRESETS["baseline"].with_overrides(seed=11))
    tiles = state.map
    reachable = {state.settlements[0].pos}
    queue = deque(reachable)
    while queue:
        cur = queue.popleft()
        for nb in tiles.neighbours(cur):
            if tiles.walkable(nb) and nb not in reachable:
                reachable.add(nb)
                queue.append(nb)
    for c in state.citizens:
        assert tiles.walkable(c.pos)
        assert c.pos in reachable


def test_every_scenario_generates_without_error():
    for config in PRESETS.values():
        state = generate_world(config)
        assert len(state.citizens) == config.population
