from synapse_domain.model import TileMap
from synapse_domain.pathfinding import PathCache, astar


def straight_map() -> TileMap:
    w, h = 5, 1
    terrain = [1] * (w * h)  # all grass
    return TileMap(w, h, terrain, [0] * (w * h), [0] * (w * h))


def test_finds_straight_path():
    m = straight_map()
    path = astar(m, 0, 4)
    assert path == [1, 2, 3, 4]


def test_no_path_through_rock():
    m = straight_map()
    m.terrain[2] = 3  # rock blocks the only route
    assert astar(m, 0, 4) is None


def test_cache_invalidates_on_terrain_version_bump():
    m = straight_map()
    cache = PathCache()
    assert cache.find(m, 0, 4) == [1, 2, 3, 4]
    assert cache.misses == 1
    assert cache.find(m, 0, 4) == [1, 2, 3, 4]
    assert cache.hits == 1
    m.terrain[2] = 3
    m.version += 1
    assert cache.find(m, 0, 4) is None
    assert cache.misses == 2
