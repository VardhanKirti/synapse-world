import type { SettlementDTO, TileMapDTO } from '../types';
import { SEA, groundHeightAt } from './heightField';

/** Everything the "Meridian" civic district needs, derived deterministically from the tile map. */
export interface Placed { name: string; x: number; z: number; yaw: number; scale: number }
export interface Plan {
  site: { x: number; z: number; r: number };
  buildings: Placed[]; lamps: Placed[]; props: Placed[];
  ring: { x: number; z: number }[];            // closed asphalt loop
  connectors: { x: number; z: number }[][];    // asphalt roads out to settlements
  pylonLines: { x: number; z: number; yaw: number }[][];
  parked: { x: number; z: number; yaw: number; van: boolean }[];
  /** true when a tree / rock / windmill must not stand here */
  clear(x: number, z: number): boolean;
}

export const DISTRICT_R = 7.2;
const RING = 2.2, ROAD_W = .95;

/** Flat dry open land, away from the villages but near the middle of the island. */
export function pickDistrictSite(map: TileMapDTO, settlements: SettlementDTO[]): { x: number; z: number } | null {
  const W = map.width, H = map.height, T = map.terrain;
  const at = (i: number) => ({ x: i % W + .5 - W / 2, z: Math.floor(i / W) + .5 - H / 2 });
  const centers = settlements.map(s => at(s.pos));
  if (!centers.length) return null;
  const mid = { x: centers.reduce((a, c) => a + c.x, 0) / centers.length, z: centers.reduce((a, c) => a + c.z, 0) / centers.length };
  let best: { x: number; z: number } | null = null, bestScore = -Infinity;
  for (let y = 9; y < H - 9; y++) for (let x = 9; x < W - 9; x++) {
    const i = y * W + x; if (T[i] !== 1 && T[i] !== 4) continue;
    let water = 0, rock = 0, forest = 0;
    for (let dz = -7; dz <= 7; dz++) for (let dx = -7; dx <= 7; dx++) {
      if (dx * dx + dz * dz > 49) continue; const t = T[(y + dz) * W + x + dx];
      if (t === 0) water += dx * dx + dz * dz < 40 ? 3 : 1; else if (t === 3) rock++; else if (t === 2) forest++;
    }
    const p = at(i), dS = Math.min(...centers.map(c => Math.hypot(c.x - p.x, c.z - p.z)));
    if (dS < 9.5 || water > 6) continue;
    const score = -Math.hypot(p.x - mid.x, p.z - mid.z) * .4 + Math.min(dS, 15) * .5 - forest * .12 - rock * .5 - water * 2;
    if (score > bestScore) { bestScore = score; best = p; }
  }
  return best;
}

const loopPath = (cx: number, cz: number, half: number, rad: number, n = 96) => {
  const pts: { x: number; z: number }[] = [], side = 2 * (half - rad), arc = Math.PI * rad / 2, total = 4 * (side + arc);
  for (let k = 0; k < n; k++) {
    let s = k / n * total, x = 0, z = 0;
    const seg = [side, arc, side, arc, side, arc, side, arc]; let q = 0; while (s > seg[q]) { s -= seg[q]; q++; }
    const corner = (cxx: number, czz: number, a0: number) => { const a = a0 + s / rad; return { x: cxx + Math.cos(a) * rad, z: czz + Math.sin(a) * rad }; };
    const h = half - rad;
    if (q === 0) ({ x, z } = { x: cx - h + s, z: cz - half });
    else if (q === 1) ({ x, z } = corner(cx + h, cz - h, -Math.PI / 2));
    else if (q === 2) ({ x, z } = { x: cx + half, z: cz - h + s });
    else if (q === 3) ({ x, z } = corner(cx + h, cz + h, 0));
    else if (q === 4) ({ x, z } = { x: cx + h - s, z: cz + half });
    else if (q === 5) ({ x, z } = corner(cx - h, cz + h, Math.PI / 2));
    else if (q === 6) ({ x, z } = { x: cx - half, z: cz + h - s });
    else ({ x, z } = corner(cx - h, cz - h, Math.PI));
    pts.push({ x, z });
  }
  return pts;
};
export const ringPath = loopPath;

export function planDistrict(site: { x: number; z: number }, settlements: SettlementDTO[], map: TileMapDTO, bs: number): Plan {
  const { x: cx, z: cz } = site, W = map.width, H = map.height;
  const face = (x: number, z: number) => Math.atan2(cx - x, cz - z);
  const b = (name: string, dx: number, dz: number, s = bs, yawExtra = 0): Placed => ({ name, x: cx + dx, z: cz + dz, yaw: face(cx + dx, cz + dz) + yawExtra, scale: s });
  const buildings: Placed[] = [
    b('plaza_fountain', 0, 0, bs * 1.5, 0),
    b('office_tower', -2.2, -3.75, bs * 1.05), b('office_low', .7, -3.6), b('office_tower', 3.1, -3.75, bs * .95),
    b('bank', -2.5, 3.6), b('courthouse', .05, 3.7), b('school', 2.75, 3.6),
    b('shop', -4.35, -1.35), b('restaurant', -4.45, 1.15), b('shop', 4.35, -1.4), b('restaurant', 4.4, 1.05),
    b('substation', 0, -5.9, bs * 1.1),
    b('solar_array', -3.4, -6.0, bs * 1.15), b('solar_array', 3.4, -6.0, bs * 1.15),
  ];
  const lamps: Placed[] = []; const L = RING + ROAD_W / 2 + .1;
  for (const [dx, dz] of [[-L, -L], [L, -L], [L, L], [-L, L], [0, -L], [0, L], [-L, 0], [L, 0]]) lamps.push({ name: 'street_lamp', x: cx + dx, z: cz + dz, yaw: face(cx + dx, cz + dz) + Math.PI / 2, scale: bs * 1.1 });
  const props: Placed[] = [b('bus_shelter', 3.35, -.1, bs * 1.1, Math.PI / 2), b('bus_shelter', -3.35, -.1, bs * 1.1, -Math.PI / 2)];
  const parked = [{ x: cx + 3.1, z: cz - .75, yaw: Math.PI / 2, van: false }, { x: cx + 3.1, z: cz + 1.9, yaw: Math.PI / 2 + .04, van: true }, { x: cx - 3.1, z: cz + .9, yaw: -Math.PI / 2, van: false }];

  const at = (i: number) => ({ x: i % W + .5 - W / 2, z: Math.floor(i / W) + .5 - H / 2 });
  const centers = settlements.map(s => at(s.pos)).sort((a, c) => Math.hypot(a.x - cx, a.z - cz) - Math.hypot(c.x - cx, c.z - cz));
  const connectors: Plan['connectors'] = [], pylonLines: Plan['pylonLines'] = [];
  const sub = { x: cx, z: cz - 5.9 };
  centers.forEach((c, k) => {
    const dx = c.x - cx, dz = c.z - cz, d = Math.hypot(dx, dz), ux = dx / d, uz = dz / d, nx = -uz, nz = ux;
    if (k < 2) { // paved link road, gently bowed
      const a = { x: cx + ux * (RING + ROAD_W / 2 - .1), z: cz + uz * (RING + ROAD_W / 2 - .1) }, len = d - 4.6 - (RING + ROAD_W / 2), pts: { x: number; z: number }[] = [];
      const n = Math.max(6, Math.ceil(len / .6));
      for (let s = 0; s <= n; s++) { const t = s / n, wob = Math.sin(t * Math.PI) * .5 * (k ? -1 : 1); pts.push({ x: a.x + ux * len * t + nx * wob, z: a.z + uz * len * t + nz * wob }); }
      connectors.push(pts);
    }
    // overhead line substation → settlement edge
    const sx = c.x - sub.x, sz = c.z - sub.z, sd = Math.hypot(sx, sz), tx = sx / sd, tz = sz / sd, run = sd - 5.8 - 1.4, n = Math.max(1, Math.round(run / 4.2));
    const yaw = Math.atan2(tx, tz), line: { x: number; z: number; yaw: number }[] = [];
    for (let s = 0; s <= n; s++) { const t = 1.4 + run * s / n; const x = sub.x + tx * t, z = sub.z + tz * t; if (groundHeightAt(x, z) > SEA + .08) line.push({ x, z, yaw }); else line.push({ x: NaN, z: NaN, yaw }); }
    pylonLines.push(line);
  });
  const segs = connectors.flatMap(p => p.slice(1).map((q, i) => [p[i], q] as const));
  const nearSeg = (x: number, z: number, w: number) => segs.some(([p, q]) => { const vx = q.x - p.x, vz = q.z - p.z, t = Math.max(0, Math.min(1, ((x - p.x) * vx + (z - p.z) * vz) / (vx * vx + vz * vz))); return Math.hypot(x - p.x - vx * t, z - p.z - vz * t) < w; });
  const pyl = pylonLines.flat().filter(p => !Number.isNaN(p.x));
  return {
    site: { x: cx, z: cz, r: DISTRICT_R }, buildings, lamps, props, ring: loopPath(cx, cz, RING, .6), connectors, pylonLines, parked,
    clear: (x, z) => Math.hypot(x - cx, z - cz) < DISTRICT_R + .4 || nearSeg(x, z, .75) || pyl.some(p => Math.hypot(p.x - x, p.z - z) < .8),
  };
}
