import * as THREE from 'three';

/** Tileable procedural PBR texture synthesis. No image downloads: every biome / material slot gets
 * an albedo(+roughness in alpha) and a tangent-space normal map generated once at load. */

const smoothstep = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const mixn = (a: number, b: number, t: number) => a + (b - a) * t;
function hash(i: number, j: number, seed: number) {
  let h = Math.imul(i, 374761393) ^ Math.imul(j, 668265263) ^ Math.imul(seed + 1, 2246822519);
  h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}

/** periodic value noise: fu × fv lattice cells across the tile */
export function tileNoise(size: number, fu: number, fv: number, seed: number) {
  const out = new Float32Array(size * size);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const u = x / size * fu, v = y / size * fv, i = Math.floor(u), j = Math.floor(v), a = u - i, b = v - j;
    const s = a * a * (3 - 2 * a), t = b * b * (3 - 2 * b);
    const h = (ii: number, jj: number) => hash(((ii % fu) + fu) % fu, ((jj % fv) + fv) % fv, seed);
    out[y * size + x] = mixn(mixn(h(i, j), h(i + 1, j), s), mixn(h(i, j + 1), h(i + 1, j + 1), s), t);
  }
  return out;
}
export function fbm(size: number, fu: number, fv: number, octaves: number, seed: number) {
  const out = new Float32Array(size * size); let amp = 1, total = 0;
  for (let o = 0; o < octaves; o++) {
    const n = tileNoise(size, fu << o, fv << o, seed + o * 17);
    for (let i = 0; i < out.length; i++) out[i] += n[i] * amp; total += amp; amp *= .5;
  }
  for (let i = 0; i < out.length; i++) out[i] /= total; return out;
}
/** worley F1 distance field (cells × cells, periodic) → stone / cobble structure */
export function cellular(size: number, cells: number, seed: number) {
  const out = new Float32Array(size * size);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const u = x / size * cells, v = y / size * cells, i = Math.floor(u), j = Math.floor(v); let best = 9;
    for (let dj = -1; dj <= 1; dj++) for (let di = -1; di <= 1; di++) {
      const ci = i + di, cj = j + dj, wi = ((ci % cells) + cells) % cells, wj = ((cj % cells) + cells) % cells;
      const px = ci + hash(wi, wj, seed), py = cj + hash(wi, wj, seed + 99); best = Math.min(best, Math.hypot(px - u, py - v));
    }
    out[y * size + x] = Math.min(1, best);
  }
  return out;
}

export function heightToNormal(h: ArrayLike<number>, size: number, strength: number) {
  const data = new Uint8Array(size * size * 4), at = (x: number, y: number) => h[((y + size) % size) * size + ((x + size) % size)];
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const dx = (at(x + 1, y) - at(x - 1, y)) * strength, dy = (at(x, y + 1) - at(x, y - 1)) * strength, l = Math.hypot(dx, dy, 1), i = (y * size + x) * 4;
    data[i] = Math.round((-dx / l * .5 + .5) * 255); data[i + 1] = Math.round((-dy / l * .5 + .5) * 255); data[i + 2] = Math.round((1 / l * .5 + .5) * 255); data[i + 3] = 255;
  }
  return data;
}

type RGB = [number, number, number];
const hex = (c: string): RGB => { const n = parseInt(c.slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
const lerp3 = (a: RGB, b: RGB, t: number): RGB => [mixn(a[0], b[0], t), mixn(a[1], b[1], t), mixn(a[2], b[2], t)];

export interface Layer { albedo: Uint8Array; normal: Uint8Array }
/** albedo.rgb + roughness in alpha */
function paint(size: number, fn: (i: number, x: number, y: number) => [RGB, number]) {
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const i = y * size + x, [c, r] = fn(i, x, y); data[i * 4] = c[0]; data[i * 4 + 1] = c[1]; data[i * 4 + 2] = c[2]; data[i * 4 + 3] = Math.round(Math.min(1, r) * 255);
  }
  return data;
}

/** Order must match the splat channel order in heightField.splatAt:
 *  0 sea-bed silt · 1 grass · 2 forest floor · 3 rock · 4 fertile soil · 5 beach sand */
export const TERRAIN_LAYER_NAMES = ['bed', 'grass', 'forest', 'rock', 'fertile', 'sand'] as const;
export function buildTerrainLayers(size = 256): Layer[] {
  const layers: Layer[] = [];
  { // bed
    const n = fbm(size, 6, 6, 4, 1), fine = fbm(size, 40, 40, 2, 2);
    const h = n.map((v, i) => v * .6 + fine[i] * .4);
    layers.push({ albedo: paint(size, i => [lerp3(hex('#3f524e'), hex('#6b7a6d'), n[i]), .55 + fine[i] * .2]), normal: heightToNormal(h, size, 1.5) });
  }
  { // grass: broad patches + fine blade streaks
    const patch = fbm(size, 4, 4, 4, 11), blades = fbm(size, 90, 30, 2, 12), mid = fbm(size, 18, 18, 3, 13), dry = fbm(size, 7, 7, 3, 14);
    const h = blades.map((v, i) => v * .55 + mid[i] * .45);
    layers.push({
      albedo: paint(size, i => { let c = lerp3(hex('#3f5d2c'), hex('#82a04c'), patch[i] * .8 + mid[i] * .2); c = lerp3(c, hex('#9a9a52'), smoothstep(.55, .85, dry[i]) * .5); const s = .78 + blades[i] * .44; return [[c[0] * s, c[1] * s, c[2] * s], .9 + mid[i] * .08]; }),
      normal: heightToNormal(h, size, 3.4),
    });
  }
  { // forest floor: needles & leaf litter
    const base = fbm(size, 5, 5, 4, 21), litter = fbm(size, 70, 70, 2, 22), moss = fbm(size, 9, 9, 3, 23);
    const h = litter.map((v, i) => v * .7 + base[i] * .3);
    layers.push({
      albedo: paint(size, i => { let c = lerp3(hex('#2f2a20'), hex('#5a4a33'), base[i]); c = lerp3(c, hex('#3c5230'), smoothstep(.5, .8, moss[i]) * .65); c = lerp3(c, hex('#8a6a36'), smoothstep(.72, .9, litter[i]) * .6); return [c, .96]; }),
      normal: heightToNormal(h, size, 4.5),
    });
  }
  { // rock: strata + cracks
    const big = fbm(size, 4, 4, 5, 31), ridge = fbm(size, 6, 6, 4, 32), grit = fbm(size, 64, 64, 2, 33), strata = fbm(size, 2, 14, 3, 34);
    const crack = ridge.map(v => smoothstep(.9, 1, 1 - Math.abs(2 * v - 1)));
    const h = ridge.map((v, i) => (1 - Math.abs(2 * v - 1)) * .55 + grit[i] * .15 + strata[i] * .3 - crack[i] * .4);
    layers.push({
      albedo: paint(size, i => { let c = lerp3(hex('#5f6461'), hex('#a7a69c'), big[i] * .7 + strata[i] * .3); c = lerp3(c, hex('#8a7c68'), smoothstep(.55, .9, strata[i]) * .35); const s = (.85 + grit[i] * .3) * (1 - crack[i] * .5); return [[c[0] * s, c[1] * s, c[2] * s], .84 + grit[i] * .12]; }),
      normal: heightToNormal(h, size, 7),
    });
  }
  { // fertile: tilled furrows
    const warp = fbm(size, 4, 4, 3, 41), grain = fbm(size, 60, 60, 2, 42), tone = fbm(size, 6, 6, 3, 43);
    const furrow = new Float32Array(size * size);
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) furrow[y * size + x] = .5 + .5 * Math.sin(y / size * Math.PI * 2 * 16 + warp[y * size + x] * 3.5);
    const h = furrow.map((v, i) => v * .75 + grain[i] * .25);
    layers.push({
      albedo: paint(size, i => { const c = lerp3(lerp3(hex('#6a5733'), hex('#9a8450'), tone[i]), hex('#a99a5e'), furrow[i] * .35); const s = .85 + grain[i] * .3; return [[c[0] * s, c[1] * s, c[2] * s], .95]; }),
      normal: heightToNormal(h, size, 5.5),
    });
  }
  { // sand: wind ripples
    const warp = fbm(size, 5, 5, 3, 51), grain = fbm(size, 120, 120, 1, 52), tone = fbm(size, 8, 8, 3, 53);
    const rip = new Float32Array(size * size);
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) rip[y * size + x] = .5 + .5 * Math.sin((x * .7 + y * .45) / size * Math.PI * 2 * 9 + warp[y * size + x] * 4);
    const h = rip.map((v, i) => v * .45 + grain[i] * .4);
    layers.push({
      albedo: paint(size, i => { const c = lerp3(hex('#c2ae82'), hex('#e6d7aa'), tone[i] * .7 + grain[i] * .3); const s = .94 + rip[i] * .08; return [[c[0] * s, c[1] * s, c[2] * s], .97]; }),
      normal: heightToNormal(h, size, 2.4),
    });
  }
  return layers;
}

export function terrainArrays(size = 256) {
  const layers = buildTerrainLayers(size), n = size * size * 4;
  const albedo = new Uint8Array(n * layers.length), normal = new Uint8Array(n * layers.length);
  layers.forEach((l, i) => { albedo.set(l.albedo, i * n); normal.set(l.normal, i * n); });
  const make = (data: Uint8Array, srgb: boolean) => {
    const t = new THREE.DataArrayTexture(data, size, size, layers.length);
    t.format = THREE.RGBAFormat; t.type = THREE.UnsignedByteType; t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.generateMipmaps = true; t.anisotropy = 8;
    t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace; t.needsUpdate = true; return t;
  };
  return { albedo: make(albedo, true), normal: make(normal, false), layerCount: layers.length };
}

// ---- material-slot detail for GLB assets (plaster, thatch, tile, timber, stone …) ---------------------
export interface SlotMaps { map: THREE.DataTexture; normalMap: THREE.DataTexture }
const slotCache = new Map<string, SlotMaps>();
export function slotMapsFor(slot: string): SlotMaps | null {
  const kind = /plaster/.test(slot) ? 'plaster' : /thatch|hay/.test(slot) ? 'thatch' : /tile/.test(slot) ? 'tile' : /timber|door|bark/.test(slot) ? 'wood' : /stone|rock/.test(slot) ? 'stone' : null;
  if (!kind) return null;
  const cached = slotCache.get(kind); if (cached) return cached;
  const size = 128; let h: Float32Array, tone: Float32Array;
  if (kind === 'plaster') { const a = fbm(size, 6, 6, 4, 61), b = fbm(size, 48, 48, 2, 62); h = a.map((v, i) => v * .5 + b[i] * .5); tone = a.map((v, i) => .78 + v * .22 - b[i] * .06); }
  else if (kind === 'thatch') { const s = fbm(size, 6, 64, 3, 63), c = fbm(size, 3, 3, 2, 64); h = s; tone = s.map((v, i) => .6 + v * .35 + c[i] * .15); }
  else if (kind === 'wood') { const g = fbm(size, 3, 40, 3, 65), k = fbm(size, 2, 5, 2, 66); h = g; tone = g.map((v, i) => .62 + v * .3 + k[i] * .16); }
  else if (kind === 'tile') { const n = fbm(size, 8, 8, 2, 67); h = new Float32Array(size * size); tone = new Float32Array(size * size); const rows = 8;
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) { const row = Math.floor(y / size * rows), fy = y / size * rows - row, off = row % 2 ? .5 : 0, fx = ((x / size * 6 + off) % 1); const edge = Math.min(smoothstep(0, .08, fx), smoothstep(0, .1, fy), 1 - smoothstep(.94, 1, fx)); const i = y * size + x; h[i] = edge * (.6 + fy * .4) * (.85 + n[i] * .3); tone[i] = (.62 + edge * .3) * (.85 + hash(Math.floor(x / size * 6 + off), row, 7) * .3); } }
  else { const c = cellular(size, 5, 68), n = fbm(size, 24, 24, 3, 69); h = c.map((v, i) => (1 - v) * .55 + n[i] * .3 - (v > .82 ? .35 : 0)); tone = c.map((v, i) => (.7 + (1 - v) * .2 + n[i] * .18) * (v > .85 ? .7 : 1)); }
  const albedo = new Uint8Array(size * size * 4); tone.forEach((v, i) => { const g = Math.round(Math.min(1, v) * 255); albedo[i * 4] = albedo[i * 4 + 1] = albedo[i * 4 + 2] = g; albedo[i * 4 + 3] = 255; });
  const mk = (d: Uint8Array, srgb: boolean) => { const t = new THREE.DataTexture(d, size, size, THREE.RGBAFormat); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.generateMipmaps = true; t.anisotropy = 4; t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace; t.needsUpdate = true; return t; };
  const result = { map: mk(albedo, true), normalMap: mk(heightToNormal(h, size, kind === 'tile' ? 5 : 3), false) };
  slotCache.set(kind, result); return result;
}
