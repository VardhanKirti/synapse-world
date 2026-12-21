import * as THREE from 'three';
import type { TileMapDTO } from '../types';

export interface FieldOptions { /** settlement terraces: ground is levelled to the centre height inside radius r (world units) */ pads?: { x: number; z: number; r: number }[]; /** metres of open sea added around the map */ pad?: number; /** amplitude of micro-relief */ detail?: number }

export const SEA = .11;
const ELEVATION = [-1.15, .72, 1.05, 3.8, .55];
const BIOMES = ['#496c79', '#788d59', '#526c53', '#888e8b', '#b9a875'].map(value => new THREE.Color(value));
const SAND = new THREE.Color('#d3bf91');
const STONE = new THREE.Color('#89918e');
export const AGENT_COLORS: Record<string, string> = {
  gatherer: '#f0c581', builder: '#f2aa83', trader: '#9ce1e3', scout: '#a8baf4', mediator: '#d1b5ef', steward: '#dce7ad',
};
export const clamp = THREE.MathUtils.clamp;
export const mix = THREE.MathUtils.lerp;
export const smooth = THREE.MathUtils.smoothstep;
export function random(index: number, salt = 0) {
  const value = Math.sin(index * 127.1 + salt * 311.7) * 43758.5453;
  return value - Math.floor(value);
}

export type HeightField = ReturnType<typeof createHeightField>;

/** The simulation snapshot stores terrain classes, not raw elevation. Reconstruct a
 * continuous display surface from those classes without changing world generation. */
export function createHeightField(map: TileMapDTO, opts: FieldOptions = {}) {
  const { width, height, terrain } = map;
  const original = Float32Array.from(terrain, (type, index) => {
    const x = index % width, z = Math.floor(index / width);
    const lowFrequency = Math.sin(x * .21 + 1.3) * Math.cos(z * .18) * .2 + Math.sin(x * .09 + z * .16) * .13;
    return ELEVATION[type] + lowFrequency;
  });
  let heights = original;
  for (let pass = 0; pass < 3; pass++) {
    const next = new Float32Array(heights.length);
    for (let z = 0; z < height; z++) for (let x = 0; x < width; x++) {
      const index = z * width + x;
      let sum = heights[index] * 4, weight = 4;
      for (const [dx, dz] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const xx = clamp(x + dx, 0, width - 1), zz = clamp(z + dz, 0, height - 1);
        sum += heights[zz * width + xx]; weight++;
      }
      const blended = mix(sum / weight, original[index], .3);
      // Maintain shallow shorelines and keep simulation-walkable regions dry.
      next[index] = terrain[index] === 0 ? Math.min(-.12, blended) : Math.max(.26, blended);
    }
    heights = next;
  }
  function sampleArray(values: ArrayLike<number>, x: number, z: number) {
    const gx = clamp(x + width / 2 - .5, 0, width - 1), gz = clamp(z + height / 2 - .5, 0, height - 1);
    const x0 = Math.floor(gx), z0 = Math.floor(gz), x1 = Math.min(width - 1, x0 + 1), z1 = Math.min(height - 1, z0 + 1);
    const u = gx - x0, v = gz - z0;
    return mix(mix(values[z0 * width + x0], values[z0 * width + x1], u), mix(values[z1 * width + x0], values[z1 * width + x1], u), v);
  }
  const baseHeightAt = (x: number, z: number) => sampleArray(heights, x, z);
  /** Fractal micro-relief (Asset3D only) – fades out toward the shoreline so water stays put. */
  const relief = (x: number, z: number) => {
    if (!opts.detail) return 0;
    const n = Math.sin(x * .9 + Math.cos(z * 1.3) * 1.7) * .5 + Math.sin(z * 1.1 - x * .7 + 2) * .35 + Math.sin((x + z) * 2.3) * .15 + Math.sin(x * 3.1 - z * 2.7) * .08;
    return n * opts.detail;
  };
  const pad = opts.pad ?? 0;
  const terraces = (opts.pads ?? []).map(p => ({ ...p, y: Math.max(.34, baseHeightAt(p.x, p.z)) }));
  const heightAt = (x: number, z: number) => {
    let h = baseHeightAt(x, z);
    for (const t of terraces) { const d = Math.hypot(x - t.x, z - t.z); if (d < t.r) h = mix(t.y + .0, h, smooth(d, t.r * .55, t.r)); }
    const land = smooth(h, .2, .75);
    let y = h + relief(x, z) * land * (terraces.length ? terraces.reduce((m, t) => Math.min(m, smooth(Math.hypot(x - t.x, z - t.z), t.r * .6, t.r * 1.25)), 1) : 1);
    if (pad > 0) { // continue the map as open sea instead of a cut-off diorama slab
      const d = Math.hypot(Math.max(Math.abs(x) - width / 2, 0), Math.max(Math.abs(z) - height / 2, 0));
      if (d > 0) y = mix(y, -1.5 - .15 * Math.sin(x * .3) * Math.cos(z * .27), smooth(d, 0, pad * .62));
    }
    return y;
  };
  const biomeWeights = BIOMES.map((_, type) => Float32Array.from(terrain, t => Number(t === type)));
  function cellPosition(index: number) {
    const x = index % width + .5 - width / 2, z = Math.floor(index / width) + .5 - height / 2;
    return new THREE.Vector3(x, heightAt(x, z), z);
  }
  /** [bed, grass, forest, rock, fertile, sand] weights for the PBR terrain splat. */
  function splatAt(x: number, z: number, out: Float32Array) {
    const w = (t: number) => sampleArray(biomeWeights[t], x, z);
    const y = heightAt(x, z);
    const slope = Math.hypot(heightAt(x + .3, z) - heightAt(x - .3, z), heightAt(x, z + .3) - heightAt(x, z - .3)) / .6;
    let bed = w(0), grass = w(1), forest = w(2), rock = w(3), fertile = w(4);
    const under = 1 - smooth(y, SEA - .22, SEA + .02);
    const rockMask = Math.max(smooth(y, 2.4, 3.8), smooth(slope, .55, 1.4));
    const sand = (1 - smooth(Math.abs(y - SEA - .04), .03, .36)) * (1 - rockMask * .8);
    bed = Math.max(bed * .5, under) ; const k = 1 - Math.max(under, 0);
    grass *= k; forest *= k; fertile *= k; rock = rock * k + rockMask * k * (1 - rock * k);
    const keep = 1 - sand;
    out[0] = bed; out[1] = grass * keep; out[2] = forest * keep; out[3] = rock * keep; out[4] = fertile * keep; out[5] = sand;
    const sum = out[0] + out[1] + out[2] + out[3] + out[4] + out[5] || 1;
    for (let i = 0; i < 6; i++) out[i] /= sum;
    return out;
  }
  /** cheap baked ambient occlusion: concave ground is darker, ridges slightly lighter */
  function occlusionAt(x: number, z: number) {
    const c = heightAt(x, z), avg = (heightAt(x + .6, z) + heightAt(x - .6, z) + heightAt(x, z + .6) + heightAt(x, z - .6)) / 4;
    return clamp(1 + (c - avg) * 1.6, .62, 1.12);
  }
  function colorAt(x: number, z: number, target: THREE.Color) {
    target.setRGB(0, 0, 0);
    for (let type = 0; type < BIOMES.length; type++) {
      const weight = sampleArray(biomeWeights[type], x, z); const color = BIOMES[type];
      target.r += color.r * weight; target.g += color.g * weight; target.b += color.b * weight;
    }
    const y = heightAt(x, z);
    const slope = Math.hypot(heightAt(x + .3, z) - heightAt(x - .3, z), heightAt(x, z + .3) - heightAt(x, z - .3)) / .6;
    target.lerp(SAND, (1 - smooth(Math.abs(y - SEA), .04, .75)) * .78);
    target.lerp(STONE, Math.max(smooth(y, 2.1, 3.9), smooth(slope, .46, 1.45)) * .76);
    target.multiplyScalar(.91 + .08 * Math.sin(x * .17 + z * .13) + .05 * Math.cos(z * .41 - x * .32));
    return target;
  }
  return { width, height, pad, heights, heightAt, colorAt, splatAt, occlusionAt, cellPosition, terrain };
}

// --- single source of truth for "where is the ground?" -------------------------------------------
// The active scene registers its field once; every placement (buildings, citizens, props) asks here.
let active: HeightField | null = null;
export function setActiveField(field: HeightField | null) { active = field; }
export function groundHeightAt(x: number, z: number): number { return active ? active.heightAt(x, z) : 0; }
export function groundNormalAt(x: number, z: number, out = new THREE.Vector3()) {
  const e = .18; return out.set(groundHeightAt(x - e, z) - groundHeightAt(x + e, z), 2 * e, groundHeightAt(x, z - e) - groundHeightAt(x, z + e)).normalize();
}
