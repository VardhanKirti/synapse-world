import type { PlaceDTO, SettlementDTO, TileMapDTO } from '../types';
import { SEA, groundHeightAt } from './heightField';

/** Everything the scattered civic buildings and the road network need, derived from the *domain's* places and
 * road polylines (so what you see is exactly what the simulation uses: people really walk these roads). */
export interface Pt { x: number; z: number }
export interface Placed { name: string; x: number; z: number; yaw: number; scale: number; placeId?: number }
export interface Chain { pts: Pt[]; from: number; to: number }
export interface CivicPlan {
  buildings: Placed[]; extras: Placed[]; lamps: Placed[];
  chains: Chain[]; nodes: Pt[]; junctions: Pt[];
  pylonLines: { x: number; z: number; yaw: number }[][];
  pads: { x: number; z: number; r: number }[];
  clear(x: number, z: number): boolean;
}

const BUILDING_FOR: Record<string, string[]> = {
  hospital: ['hospital'], police: ['police_station'], school: ['school'], bank: ['bank'], courthouse: ['courthouse'],
  shop: ['shop'], restaurant: ['restaurant'], office: ['office_tower', 'office_low'], power: ['substation'],
};
export const PLACE_LABEL: Record<string, string> = { hospital: 'Hospital', police: 'Police', school: 'School', bank: 'Bank', courthouse: 'Court', shop: 'Shop', restaurant: 'Restaurant', office: 'Offices', power: 'Power' };
export const PLACE_COLOR: Record<string, string> = { hospital: '#ff5a5a', police: '#4a8dff', school: '#ffd25a', bank: '#d9b13b', courthouse: '#c8c0ff', shop: '#ff9a5a', restaurant: '#ff7ab0', office: '#8fd0ff', power: '#ffe14a' };

export function planCivic(map: TileMapDTO, settlements: SettlementDTO[], places: PlaceDTO[], roads: number[][], bs: number): CivicPlan {
  const W = map.width, H = map.height;
  const at = (i: number): Pt => ({ x: i % W + .5 - W / 2, z: Math.floor(i / W) + .5 - H / 2 });
  // ---- road graph: unique undirected edges between neighbouring tiles
  const adj = new Map<number, Set<number>>();
  const link = (a: number, b: number) => { (adj.get(a) ?? adj.set(a, new Set()).get(a)!).add(b); (adj.get(b) ?? adj.set(b, new Set()).get(b)!).add(a); };
  for (const line of roads) for (let i = 1; i < line.length; i++) if (line[i] !== line[i - 1]) link(line[i - 1], line[i]);
  const special = new Set<number>([...settlements.map(s => s.pos), ...places.map(p => p.pos)]);
  const isNode = (t: number) => (adj.get(t)?.size ?? 0) !== 2 || special.has(t);
  const nodeIds = new Map<number, number>(); const nodes: Pt[] = [];
  const nodeOf = (t: number) => { let id = nodeIds.get(t); if (id === undefined) { id = nodes.length; nodeIds.set(t, id); nodes.push(at(t)); } return id; };
  const seen = new Set<string>(); const key = (a: number, b: number) => a < b ? `${a}-${b}` : `${b}-${a}`;
  const chains: Chain[] = [];
  for (const [start, nbs] of adj) {
    if (!isNode(start)) continue;
    for (const first of nbs) {
      if (seen.has(key(start, first))) continue;
      const tiles = [start]; let prev = start, cur = first; seen.add(key(start, first));
      for (;;) {
        tiles.push(cur);
        if (isNode(cur)) break;
        const next = [...adj.get(cur)!].find(n => n !== prev); if (next === undefined) break;
        seen.add(key(cur, next)); prev = cur; cur = next;
      }
      chains.push({ pts: smooth(tiles.map(at)), from: nodeOf(tiles[0]), to: nodeOf(tiles[tiles.length - 1]) });
    }
  }
  const junctions = [...nodeIds.keys()].filter(t => (adj.get(t)?.size ?? 0) >= 3).map(at);

  // ---- buildings stand just beyond the end of the road that serves them, facing it
  const buildings: Placed[] = [], extras: Placed[] = [], pads: CivicPlan['pads'] = [];
  const counters: Record<string, number> = {};
  for (const p of places) {
    const p0 = at(p.pos), nb = [...(adj.get(p.pos) ?? [])][0];
    let dx = 0, dz = 1; if (nb !== undefined) { const q = at(nb); dx = p0.x - q.x; dz = p0.z - q.z; const d = Math.hypot(dx, dz) || 1; dx /= d; dz /= d; }
    const off = p.kind === 'power' ? 2.6 : 2.5, x = p0.x + dx * off, z = p0.z + dz * off;
    const names = BUILDING_FOR[p.kind] ?? ['office_low']; const k = counters[p.kind] = (counters[p.kind] ?? -1) + 1;
    const yaw = Math.atan2(-dx, -dz);
    buildings.push({ name: names[k % names.length], x, z, yaw, scale: bs * (p.kind === 'hospital' ? 1.05 : 1), placeId: p.id });
    pads.push({ x, z, r: p.kind === 'power' ? 3.6 : 3.1 });
    if (p.kind === 'power') { const nx = -dz, nz = dx; for (const s of [-1, 1]) { extras.push({ name: 'solar_array', x: x + nx * 3.1 * s + dx * .6, z: z + nz * 3.1 * s + dz * .6, yaw, scale: bs * 1.15 }); pads.push({ x: x + nx * 3.1 * s + dx * .6, z: z + nz * 3.1 * s + dz * .6, r: 2.0 }); } }
    if (p.kind === 'bank' || p.kind === 'restaurant' || p.kind === 'shop') extras.push({ name: 'bus_shelter', x: p0.x - dz * 1.3 - dx * .2, z: p0.z + dx * 1.3 - dz * .2, yaw: yaw + Math.PI / 2, scale: bs * 1.1 });
  }

  // ---- street lamps along every chain (alternating sides) and at each building entrance
  const lamps: Placed[] = []; let acc = 0, side = 1;
  for (const c of chains) for (let i = 1; i < c.pts.length; i++) {
    const a = c.pts[i - 1], b = c.pts[i], len = Math.hypot(b.x - a.x, b.z - a.z); acc += len;
    if (acc < 6.5) continue; acc = 0;
    const d = Math.hypot(b.x - a.x, b.z - a.z) || 1, nx = -(b.z - a.z) / d, nz = (b.x - a.x) / d; side = -side;
    const x = b.x + nx * .72 * side, z = b.z + nz * .72 * side;
    if (groundHeightAt(x, z) > SEA + .12) lamps.push({ name: 'street_lamp', x, z, yaw: Math.atan2(-nx * side, -nz * side) + Math.PI / 2, scale: bs * 1.1 });
  }
  for (const b of buildings) { const f = { x: Math.sin(b.yaw), z: Math.cos(b.yaw) }; for (const s of [-1, 1]) lamps.push({ name: 'street_lamp', x: b.x + f.x * 1.9 + f.z * 1.6 * s, z: b.z + f.z * 1.9 - f.x * 1.6 * s, yaw: b.yaw, scale: bs * 1.1 }); }

  // ---- overhead transmission lines from the power station to every village
  const pylonLines: CivicPlan['pylonLines'] = [];
  const station = buildings.find(b => b.name === 'substation');
  if (station) for (const s of settlements) {
    const c = at(s.pos), sx = c.x - station.x, sz = c.z - station.z, sd = Math.hypot(sx, sz), tx = sx / sd, tz = sz / sd, run = sd - 5.8 - 1.4, n = Math.max(1, Math.round(run / 4.4));
    const yaw = Math.atan2(tx, tz), line: { x: number; z: number; yaw: number }[] = [];
    for (let k = 0; k <= n; k++) { const t = 1.6 + run * k / n, x = station.x + tx * t, z = station.z + tz * t; line.push(groundHeightAt(x, z) > SEA + .08 ? { x, z, yaw } : { x: NaN, z: NaN, yaw }); }
    pylonLines.push(line);
  }

  const segs = chains.flatMap(c => c.pts.slice(1).map((q, i) => [c.pts[i], q] as const));
  const nearRoad = (x: number, z: number, w: number) => segs.some(([p, q]) => { const vx = q.x - p.x, vz = q.z - p.z, l2 = vx * vx + vz * vz || 1, t = Math.max(0, Math.min(1, ((x - p.x) * vx + (z - p.z) * vz) / l2)); return Math.hypot(x - p.x - vx * t, z - p.z - vz * t) < w; });
  const pyl = pylonLines.flat().filter(p => !Number.isNaN(p.x));
  return {
    buildings, extras, lamps, chains, nodes, junctions, pylonLines, pads,
    clear: (x, z) => nearRoad(x, z, 1.0) || buildings.some(b => Math.hypot(b.x - x, b.z - z) < 3.4) || extras.some(b => Math.hypot(b.x - x, b.z - z) < 2.2) || pyl.some(p => Math.hypot(p.x - x, p.z - z) < .8),
  };
}

/** Chaikin corner cutting that keeps both end points fixed (junctions stay exactly where roads meet). */
function smooth(pts: Pt[], rounds = 2): Pt[] {
  let p = pts;
  for (let r = 0; r < rounds && p.length > 2; r++) {
    const out: Pt[] = [p[0]];
    for (let i = 0; i < p.length - 1; i++) {
      const a = p[i], b = p[i + 1];
      out.push({ x: .75 * a.x + .25 * b.x, z: .75 * a.z + .25 * b.z }, { x: .25 * a.x + .75 * b.x, z: .25 * a.z + .75 * b.z });
    }
    out.push(p[p.length - 1]); p = out;
  }
  return p;
}
