"""Seeded procedural world generation."""

from __future__ import annotations

from collections import deque

from .model import (
    RESOURCES,
    SCALE,
    Citizen,
    Environment,
    Resource,
    Role,
    Settlement,
    Terrain,
    TileMap,
    Traits,
    WorldState,
)
from . import layout
from .rng import Rng
from .scenarios import ScenarioConfig

BASE_CAPACITY = {Terrain.FERTILE: 5, Terrain.WATER: 4, Terrain.FOREST: 6}
ROLE_PATTERN = (
    # the original 4/2/2/2/1/1 allocation ...
    Role.GATHERER, Role.GATHERER, Role.BUILDER, Role.TRADER, Role.SCOUT, Role.GATHERER,
    Role.BUILDER, Role.TRADER, Role.SCOUT, Role.GATHERER, Role.MEDIATOR, Role.STEWARD,
    # ... plus the civic roles; two doctors and two officers so a village always has cover
    Role.TEACHER, Role.STUDENT, Role.LAWYER, Role.SHOPKEEPER, Role.CHEF, Role.BANKER,
    Role.DOCTOR, Role.POLICE, Role.DOCTOR, Role.POLICE, Role.SHOPKEEPER, Role.CHEF,
)
WORKPLACE_KIND = {
    Role.TEACHER: "school", Role.STUDENT: "school", Role.LAWYER: "courthouse", Role.SHOPKEEPER: "shop",
    Role.CHEF: "restaurant", Role.BANKER: "bank", Role.DOCTOR: "hospital", Role.POLICE: "police",
    Role.MEDIATOR: "office", Role.STEWARD: "office",
}
_SYLLABLES = ("ka", "ri", "to", "mel", "sa", "vin", "or", "lu", "den", "ya", "ze", "mo", "ash", "ti", "ne", "bra")
INITIAL_KNOWLEDGE_RADIUS = 10


def _value_noise(rng: Rng, w: int, h: int, cell: int) -> list[int]:
    """Bilinear value noise in 0..100 using integer arithmetic only."""
    gw, gh = w // cell + 2, h // cell + 2
    grid = [rng.below(101) for _ in range(gw * gh)]
    out = [0] * (w * h)
    for y in range(h):
        gy, fy = divmod(y, cell)
        for x in range(w):
            gx, fx = divmod(x, cell)
            a = grid[gy * gw + gx]
            b = grid[gy * gw + gx + 1]
            c = grid[(gy + 1) * gw + gx]
            d = grid[(gy + 1) * gw + gx + 1]
            top = a * (cell - fx) + b * fx
            bottom = c * (cell - fx) + d * fx
            out[y * w + x] = (top * (cell - fy) + bottom * fy) // (cell * cell)
    return out


def _name(rng: Rng) -> str:
    parts = [_SYLLABLES[rng.below(len(_SYLLABLES))] for _ in range(2 + rng.below(2))]
    return "".join(parts).capitalize()


def roles_for(population: int) -> list[Role]:
    """Repeat the 4/2/2/2/1/1 (+6 civic) allocation, preserving proportions for larger worlds."""
    return [ROLE_PATTERN[i % len(ROLE_PATTERN)] for i in range(population)]


def _workplace(role: Role, home: int, places: list, tiles: TileMap, centers: list[int], load: dict[int, int]) -> int | None:
    kind = WORKPLACE_KIND.get(role)
    if kind is None:
        return None
    hx, hy = tiles.xy(centers[home])
    options = [p for p in places if p.kind == kind]
    if not options:
        return None
    # spread staff over same-kind buildings (least loaded first), then prefer the one nearest home
    best = min(options, key=lambda p: (load.get(p.id, 0), abs(tiles.xy(p.pos)[0] - hx) + abs(tiles.xy(p.pos)[1] - hy), p.id))
    load[best.id] = load.get(best.id, 0) + 1
    return best.id


def _largest_component(tiles: TileMap, seeds: list[int]) -> set[int]:
    seen: set[int] = set()
    queue = deque(s for s in seeds if tiles.walkable(s))
    seen.update(queue)
    while queue:
        cur = queue.popleft()
        for nb in tiles.neighbours(cur):
            if nb not in seen and tiles.walkable(nb):
                seen.add(nb)
                queue.append(nb)
    return seen


def generate_world(config: ScenarioConfig) -> WorldState:
    rng = Rng(config.seed)
    w, h = config.width, config.height
    height = _value_noise(rng, w, h, 8)
    moisture = _value_noise(rng, w, h, 6)
    terrain = [0] * (w * h)
    for i in range(w * h):
        hv, mv = height[i], moisture[i]
        if hv < 28:
            t = Terrain.WATER
        elif hv > 80:
            t = Terrain.ROCK
        elif mv > 64:
            t = Terrain.FOREST
        elif 48 <= mv <= 55:
            t = Terrain.FERTILE
        else:
            t = Terrain.GRASS
        terrain[i] = int(t)

    tiles = TileMap(w, h, terrain, [0] * (w * h), [0] * (w * h))

    # Two settlements on a carved road so the world is always connected.
    sy = h // 2
    centers = [tiles.idx(w // 4, sy), tiles.idx(3 * w // 4, sy), tiles.idx(w // 2, 3 * h // 4)]
    for x in range(w // 4, 3 * w // 4 + 1):
        tiles.terrain[tiles.idx(x, sy)] = int(Terrain.GRASS)
    # Third (southern) settlement joins the trunk road by a spur from the middle.
    for y in range(sy, 3 * h // 4 + 1):
        tiles.terrain[tiles.idx(w // 2, y)] = int(Terrain.GRASS)
    for c in centers:
        cx, cy = tiles.xy(c)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                if tiles.in_bounds(cx + dx, cy + dy):
                    tiles.terrain[tiles.idx(cx + dx, cy + dy)] = int(Terrain.GRASS)
        # Guarantee a pond, a field and a grove near every settlement.
        for (ox, oy, t) in ((4, -4, Terrain.WATER), (-5, 3, Terrain.FERTILE), (3, 5, Terrain.FOREST)):
            for dy in range(2):
                for dx in range(2):
                    x, y = cx + ox + dx, cy + oy + dy
                    if tiles.in_bounds(x, y):
                        tiles.terrain[tiles.idx(x, y)] = int(t)

    # Make every walkable tile reachable: isolated pockets become rock.
    reachable = _largest_component(tiles, centers)
    for i in range(w * h):
        if tiles.walkable(i) and i not in reachable:
            tiles.terrain[i] = int(Terrain.ROCK)

    places = layout.place_buildings(tiles, centers)
    roads = layout.build_roads(tiles, centers, places)

    for i in range(w * h):
        base = BASE_CAPACITY.get(Terrain(tiles.terrain[i]))
        if base is None:
            continue
        if not tiles.access_tiles(i):
            continue  # unreachable water carries no stock
        cap = base * config.resource_density // 100
        tiles.capacity[i] = cap
        tiles.stock[i] = cap // 2 + rng.below(cap // 2 + 1)

    env = Environment(
        regen={
            Resource.FOOD: config.regen_food,
            Resource.WATER: config.regen_water,
            Resource.WOOD: config.regen_wood,
        },
        regen_period=config.regen_period,
        trade_friction_pct=config.trade_friction_pct,
    )

    settlements = []
    for sid, c in enumerate(centers):
        s = Settlement(
            id=sid,
            name=("Northmere", "Ashford", "Highcrest")[sid],
            pos=c,
            storage={Resource.FOOD: 60, Resource.WATER: 60, Resource.WOOD: 30},
            prices={Resource.FOOD: 6, Resource.WATER: 4, Resource.WOOD: 5},
            treasury=2000,
            policy={"ration_limit": 3, "ration_threshold": 600, "stockpile_target": 100},
        )
        cx, cy = tiles.xy(c)
        r = INITIAL_KNOWLEDGE_RADIUS
        for y in range(max(0, cy - r), min(h, cy + r + 1)):
            for x in range(max(0, cx - r), min(w, cx + r + 1)):
                i = tiles.idx(x, y)
                if tiles.capacity[i] > 0:
                    s.known.add(i)
        settlements.append(s)

    citizens = []
    load: dict[int, int] = {}
    for cid, role in enumerate(roles_for(config.population)):
        home = cid % len(centers)
        center = centers[home]
        cx, cy = tiles.xy(center)
        # Spawn on a walkable tile inside the settlement square.
        while True:
            x, y = cx + rng.between(-2, 2), cy + rng.between(-2, 2)
            if tiles.in_bounds(x, y) and tiles.walkable(tiles.idx(x, y)):
                break
        citizens.append(
            Citizen(
                id=cid,
                name=_name(rng),
                role=role,
                traits=Traits(*(rng.between(20, 80) for _ in range(4)), rng.between(25, 90), rng.between(20, 85), rng.between(10, 80)),
                gender="f" if rng.below(2) else "m",
                workplace=_workplace(role, home, places, tiles, centers, load),
                home=home,
                pos=tiles.idx(x, y),
                hunger=rng.between(100, 300),
                thirst=rng.between(100, 300),
                energy=rng.between(700, SCALE),
                credits=50,
            )
        )

    state = WorldState(society_version=1, 
        seed=config.seed,
        scenario_id=config.id,
        tick=0,
        version=0,
        map=tiles,
        citizens=citizens,
        settlements=settlements,
        env=env,
        rng=rng.derive(0x51),
        places=places,
        roads=roads,
        scheduled=[
            {"tick": s.tick, "kind": s.kind, "params": dict(s.params)} for s in config.scheduled
        ],
    )
    from .serialize import mark_roads
    from .metrics import resource_totals, total_credits  # local import avoids cycle

    mark_roads(state)

    state.initial_totals = resource_totals(state)
    state.initial_credits = total_credits(state)
    for r in RESOURCES:
        state.produced[r] = 0
        state.consumed[r] = 0
    return state
