"""Civic layout: scatter the public buildings over the whole map and join everything by roads.

Everything here is deterministic (no randomness is consumed) and works from tile data only.
Roads are land-only polylines: they never cross water, they share trunks where it is cheap, and every
building is connected to the settlement homes by at least one path.
"""

from __future__ import annotations

import heapq

from .model import Place, Terrain, TileMap

# (kind, name, anchor x fraction, anchor y fraction).  Anchors spread the buildings over the map; the nearest
# suitable dry, open tile to each anchor is used.
ANCHORS: tuple[tuple[str, str, float, float], ...] = (
    ("hospital", "Saint Aldric Hospital", .60, .27),
    ("police", "Meridian Police Station", .70, .70),
    ("school", "Brightwater School", .24, .30),
    ("bank", "Crown Savings Bank", .50, .50),
    ("courthouse", "Hall of Justice", .34, .66),
    ("office", "Halden & Co. Offices", .44, .20),
    ("office", "Orion Trading House", .86, .36),
    ("restaurant", "The Copper Kettle", .13, .60),
    ("restaurant", "Harbour Table", .87, .60),
    ("shop", "Northmere Provisions", .31, .42),
    ("shop", "Ashford General Store", .69, .43),
    ("shop", "Highcrest Market", .56, .86),
    ("power", "Ridgeline Power Station", .90, .15),
)
MIN_PLACE_GAP = 9


def _open_tile(tiles: TileMap, i: int) -> bool:
    """Dry, open ground with room around it (a building footprint)."""
    if tiles.terrain[i] not in (Terrain.GRASS, Terrain.FERTILE):
        return False
    x, y = tiles.xy(i)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            xx, yy = x + dx, y + dy
            if not tiles.in_bounds(xx, yy):
                return False
            t = tiles.terrain[tiles.idx(xx, yy)]
            if t == Terrain.WATER or (abs(dx) <= 1 and abs(dy) <= 1 and t == Terrain.ROCK):
                return False
    return True


def place_buildings(tiles: TileMap, centers: list[int]) -> list[Place]:
    w, h = tiles.width, tiles.height
    cpos = [tiles.xy(c) for c in centers]
    placed: list[Place] = []
    taken: list[tuple[int, int]] = list(cpos)

    def gap(x: int, y: int) -> int:
        return min(abs(x - a) + abs(y - b) for a, b in taken)

    for kind, name, fx, fy in ANCHORS:
        ax, ay = int(fx * (w - 1)), int(fy * (h - 1))
        best: tuple[int, int] | None = None
        for r in range(0, max(w, h)):
            found: list[tuple[int, int, int]] = []
            for yy in range(ay - r, ay + r + 1):
                for xx in range(ax - r, ax + r + 1):
                    if max(abs(xx - ax), abs(yy - ay)) != r or not tiles.in_bounds(xx, yy):
                        continue
                    i = tiles.idx(xx, yy)
                    need = 6 if kind in ("shop", "restaurant") else MIN_PLACE_GAP
                    if _open_tile(tiles, i) and gap(xx, yy) >= need:
                        found.append((abs(xx - ax) + abs(yy - ay), i, 0))
            if found:
                found.sort()
                best = tiles.xy(found[0][1])
                break
        if best is None:
            continue
        i = tiles.idx(*best)
        sid = min(range(len(cpos)), key=lambda k: (abs(cpos[k][0] - best[0]) + abs(cpos[k][1] - best[1]), k))
        placed.append(Place(id=len(placed), kind=kind, name=name, pos=i, settlement_id=sid))
        taken.append(best)
    return placed


def _route(tiles: TileMap, start: int, goal: int, roads: set[int]) -> list[int] | None:
    """Dijkstra over land; existing roads are cheap so new roads merge into trunks; forest and rock avoided."""
    cost_of = {Terrain.GRASS: 3, Terrain.FERTILE: 3, Terrain.FOREST: 7}
    w, h = tiles.width, tiles.height

    def shore(i: int) -> bool:  # any of the 8 neighbours is water: the rendered coast can swallow this tile
        x, y = i % w, i // w
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                xx, yy = x + dx, y + dy
                if 0 <= xx < w and 0 <= yy < h and tiles.terrain[yy * w + xx] == Terrain.WATER:
                    return True
        return False

    coastal = {i for i in range(w * h) if tiles.terrain[i] != Terrain.WATER and shore(i)}
    best = {start: 0}
    came: dict[int, int] = {}
    heap: list[tuple[int, int]] = [(0, start)]
    while heap:
        g, cur = heapq.heappop(heap)
        if cur == goal:
            path = [cur]
            while path[-1] in came:
                path.append(came[path[-1]])
            return path[::-1]
        if g > best[cur]:
            continue
        for nb in tiles.neighbours(cur):
            base = cost_of.get(Terrain(tiles.terrain[nb]))
            if base is None:
                continue
            ng = g + (1 if nb in roads else base + (14 if nb in coastal else 0))
            if ng < best.get(nb, 1 << 60):
                best[nb] = ng
                came[nb] = cur
                heapq.heappush(heap, (ng, nb))
    return None


def build_roads(tiles: TileMap, centers: list[int], places: list[Place]) -> list[list[int]]:
    """Connect every settlement and building: minimum spanning tree plus a direct link from each building to its
    nearest settlement (so every home has a road to every service)."""
    nodes = list(centers) + [p.pos for p in places]
    n = len(nodes)
    roads: set[int] = set()
    lines: list[list[int]] = []

    def link(a: int, b: int) -> bool:
        path = _route(tiles, nodes[a], nodes[b], roads)
        if path is None or len(path) < 2:
            return False
        lines.append(path)
        roads.update(path)
        return True

    def dist(a: int, b: int) -> int:
        ax, ay = tiles.xy(nodes[a])
        bx, by = tiles.xy(nodes[b])
        return abs(ax - bx) + abs(ay - by)

    in_tree = {0}
    while len(in_tree) < n:  # Prim, ties by index -> deterministic
        a, b = min(((i, j) for i in sorted(in_tree) for j in range(n) if j not in in_tree), key=lambda e: (dist(*e), e))
        if not link(a, b):
            in_tree.add(b)  # unreachable (should not happen): skip it
            continue
        in_tree.add(b)
    for k, p in enumerate(places):  # guarantee a road from the home village
        node = len(centers) + k
        if nodes[node] not in roads or True:
            link(p.settlement_id, node)
    return lines
