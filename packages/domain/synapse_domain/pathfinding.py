"""A* pathfinding over walkable tiles with a terrain-versioned route cache."""

from __future__ import annotations

import heapq
from collections import OrderedDict

from .model import MOVE_COST, Terrain, TileMap


def astar(tiles: TileMap, start: int, goal: int, max_expanded: int = 20_000) -> list[int] | None:
    """Return the tiles to step through (excluding ``start``) or ``None``.

    Ties are broken by (f, g, tile index) so results never depend on heap
    insertion history.
    """
    if start == goal:
        return []
    if not tiles.walkable(goal) or not tiles.walkable(start):
        return None
    w = tiles.width
    gx, gy = goal % w, goal // w

    def h(i: int) -> int:
        return 2 * (abs(i % w - gx) + abs(i // w - gy))  # cheapest step (road) costs 2

    open_heap: list[tuple[int, int, int]] = [(h(start), 0, start)]
    best = {start: 0}
    came: dict[int, int] = {}
    expanded = 0
    terrain = tiles.terrain
    road = tiles.road
    while open_heap:
        _, g, cur = heapq.heappop(open_heap)
        if cur == goal:
            path = [cur]
            while path[-1] in came:
                path.append(came[path[-1]])
            path.pop()  # drop start
            path.reverse()
            return path
        if g > best[cur]:
            continue
        expanded += 1
        if expanded > max_expanded:
            return None
        for nb in tiles.neighbours(cur):
            cost = MOVE_COST.get(Terrain(terrain[nb]))
            if cost is None:
                continue
            # grass costs 3, forest 6 and a paved road 2: people follow roads unless the shortcut is >1.5x shorter
            cost = 2 if (road and road[nb] == 1) else cost * 3
            ng = g + cost
            if ng < best.get(nb, 1 << 60):
                best[nb] = ng
                came[nb] = cur
                heapq.heappush(open_heap, (ng + h(nb), ng, nb))
    return None


def path_cost(tiles: TileMap, path: list[int]) -> int:
    return sum(MOVE_COST[Terrain(tiles.terrain[i])] for i in path)


class PathCache:
    """LRU cache keyed by terrain version; derived data, never part of state."""

    def __init__(self, max_entries: int = 8192) -> None:
        self.max_entries = max_entries
        self._data: OrderedDict[tuple[int, int, int], tuple[int, ...] | None] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def find(self, tiles: TileMap, start: int, goal: int) -> list[int] | None:
        key = (tiles.version, start, goal)
        if key in self._data:
            self._data.move_to_end(key)
            self.hits += 1
            cached = self._data[key]
            return None if cached is None else list(cached)
        self.misses += 1
        path = astar(tiles, start, goal)
        self._data[key] = None if path is None else tuple(path)
        if len(self._data) > self.max_entries:
            self._data.popitem(last=False)
        return path


def path_cache_route(cache: PathCache, tiles: TileMap, start: int, goal: int) -> list[int] | None:
    return cache.find(tiles, start, goal)
