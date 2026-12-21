import { useEffect, useMemo } from 'react';
import * as THREE from 'three';
import type { SettlementDTO } from '../types';
import type { Assets, InstancePart } from './AssetLoader';
import { occluders } from './livePose';
import { clamp, groundHeightAt, mix, random, type HeightField } from './heightField';

const dummy = new THREE.Object3D();

/** Instance every material slot of a kit prefab. All placements are grounded with groundHeightAt(). */
export function InstancedKit({ parts, transforms, jitterColor, shadow = true, occluder = false }: { occluder?: boolean; parts: InstancePart[]; transforms: THREE.Matrix4[]; jitterColor?: (slot: string, i: number, out: THREE.Color) => boolean; shadow?: boolean }) {
  const meshes = useMemo(() => parts.map(p => {
    const mesh = new THREE.InstancedMesh(p.geometry, p.material, Math.max(1, transforms.length));
    mesh.castShadow = shadow; mesh.receiveShadow = true; mesh.count = transforms.length;
    const c = new THREE.Color();
    transforms.forEach((m, i) => { mesh.setMatrixAt(i, m); if (jitterColor?.(p.slot, i, c)) mesh.setColorAt(i, c); });
    mesh.instanceMatrix.needsUpdate = true; if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere(); return mesh;
  }), [parts, transforms, jitterColor, shadow]);
  useEffect(() => { if (occluder) meshes.forEach(m => occluders.add(m)); return () => { meshes.forEach(m => { occluders.delete(m); m.dispose(); }); }; }, [meshes, occluder]);
  return <>{meshes.map((m, i) => <primitive key={i} object={m} />)}</>;
}

export function place(x: number, z: number, yaw: number, scale: number, sink = 0) {
  dummy.position.set(x, groundHeightAt(x, z) - sink, z); dummy.rotation.set(0, yaw, 0); dummy.scale.setScalar(scale); dummy.updateMatrix(); return dummy.matrix.clone();
}

interface Layout { building: THREE.Matrix4[][]; names: string[]; props: Record<string, THREE.Matrix4[]> }
/** Deterministic village plan around each settlement centre: well → inner ring of civic/work buildings →
 * outer ring of houses & farm props, everything facing the square. */
function layoutSettlements(settlements: SettlementDTO[], field: HeightField, assets: Assets): Layout {
  const bs = assets.manifest.units.buildingScale, names = assets.manifest.packs.settlement.buildings;
  const building = names.map(() => [] as THREE.Matrix4[]);
  const props: Record<string, THREE.Matrix4[]> = {}; const addProp = (n: string, m: THREE.Matrix4) => (props[n] ??= []).push(m);
  const put = (name: string, x: number, z: number, cx: number, cz: number, scale = bs, extraYaw = 0) => { const i = names.indexOf(name); if (i >= 0) building[i].push(place(x, z, Math.atan2(cx - x, cz - z) + extraYaw, scale)); };
  settlements.forEach(s => {
    const c = field.cellPosition(s.pos);
    put('well', c.x, c.z, c.x, c.z + 1);
    const inner = ['workshop', 'market_stall', 'granary', 'house_b', 'longhouse', 'house_a', 'market_stall', 'house_a'];
    inner.forEach((n, i) => { const a = i / inner.length * Math.PI * 2 + s.id * .7 + .3, r = 1.85 + (i % 2) * .22; put(n, c.x + Math.cos(a) * r, c.z + Math.sin(a) * r, c.x, c.z); });
    const outer = ['house_a', 'house_b', 'house_a', 'watchtower', 'house_a', 'longhouse', 'house_b', 'house_a', 'house_b', 'house_a'];
    outer.forEach((n, i) => { const a = i / outer.length * Math.PI * 2 + s.id * .7 + .55, r = 3.3 + (i % 3) * .28; put(n, c.x + Math.cos(a) * r, c.z + Math.sin(a) * r, c.x, c.z, bs * (n === 'watchtower' ? 1.05 : .96 + random(i, s.id) * .1)); });
    for (let i = 0; i < 14; i++) { // farm yard clutter between and just outside the ring
      const a = random(i, s.id + 3) * Math.PI * 2, r = 2.55 + random(i, s.id + 5) * 2.6, x = c.x + Math.cos(a) * r, z = c.z + Math.sin(a) * r;
      const kind = ['crate_stack', 'barrel', 'haystack', 'fence_segment', 'cart', 'haystack', 'barrel'][i % 7];
      addProp(kind, place(x, z, random(i, 9) * 6.28, bs * (kind === 'fence_segment' ? 1.05 : .9)));
    }
    for (let i = 0; i < 9; i++) { // fenced paddock arc
      const a = 4.9 + i * .14, r = 4.5, x = c.x + Math.cos(a) * r, z = c.z + Math.sin(a) * r; addProp('fence_segment', place(x, z, -a + Math.PI / 2, bs * 1.05));
    }
  });
  return { building, names, props };
}

export function Settlements3D({ settlements, field, assets }: { settlements: SettlementDTO[]; field: HeightField; assets: Assets }) {
  const key = settlements.map(s => `${s.id}:${s.pos}`).join(',');
  const layout = useMemo(() => layoutSettlements(settlements, field, assets), [key, field, assets]); // eslint-disable-line react-hooks/exhaustive-deps
  const buildingParts = useMemo(() => layout.names.map(n => assets.parts(n)), [layout, assets]);
  const propParts = useMemo(() => Object.keys(layout.props).map(n => ({ n, parts: assets.parts(n) })), [layout, assets]);
  return <group>
    {layout.names.map((n, i) => layout.building[i].length > 0 && <InstancedKit key={n} parts={buildingParts[i]} transforms={layout.building[i]} occluder />)}
    {propParts.map(({ n, parts }) => <InstancedKit key={n} parts={parts} transforms={layout.props[n]} />)}
  </group>;
}

/** Biome-aware vegetation from the GLB kit: dense pine forest, scattered oaks, shrubs, rock outcrops. */
export function Vegetation({ field, settlements, assets, clear }: { field: HeightField; settlements: SettlementDTO[]; assets: Assets; clear?: (x: number, z: number) => boolean }) {
  const key = settlements.map(s => s.pos).join(',');
  const data = useMemo(() => {
    const veg = assets.manifest.packs.settlement.vegetation;
    const centers = settlements.map(s => field.cellPosition(s.pos));
    const out: Record<string, THREE.Matrix4[]> = { [veg.pine]: [], [veg.oak]: [], [veg.bush]: [], [veg.rocks[0]]: [], [veg.rocks[1]]: [], flower_patch: [] };
    const free = (x: number, z: number, r = 4.9) => !centers.some(c => Math.hypot(c.x - x, c.z - z) < r) && !clear?.(x, z);
    field.terrain.forEach((type, index) => {
      const p = field.cellPosition(index);
      const jit = (salt: number) => (random(index, salt) - .5) * .92;
      const add = (name: string, n: number, base: number, salt: number, sink = .03) => { for (let i = 0; i < n; i++) { const x = p.x + jit(salt + i * 2), z = p.z + jit(salt + i * 2 + 1); if (!free(x, z) || groundHeightAt(x, z) < .2) continue; out[name].push(place(x, z, random(index, salt + i) * 6.28, base * (.7 + random(index, salt + i + 40) * .7), sink)); } };
      if (type === 2) { add(veg.pine, random(index, 20) < .6 ? 2 : 1, .62, 100); if (random(index, 21) < .12) add(veg.oak, 1, .62, 130); if (random(index, 22) < .25) add(veg.bush, 1, .5, 150); }
      else if (type === 1 && random(index, 28) < .16) add('flower_patch', 1, .75, 250, 0);
      else if (type === 1 && random(index, 23) < .085) add(veg.oak, 1, .6, 170);
      else if (type === 1 && random(index, 24) < .09) add(veg.bush, 1, .5, 190);
      else if (type === 4 && random(index, 25) < .05) add(veg.bush, 1, .45, 210);
      else if (type === 3 && random(index, 26) < .42) add(veg.rocks[index % 2], 1 + (random(index, 29) < .3 ? 1 : 0), .26 + random(index, 27) * .34, 230, .05);
    });
    return { out, veg };
  }, [key, field, assets, clear]); // eslint-disable-line react-hooks/exhaustive-deps
  const parts = useMemo(() => Object.fromEntries(Object.keys(data.out).map(n => [n, assets.parts(n)])), [data, assets]);
  const tint = useMemo(() => (slot: string, i: number, out: THREE.Color) => { if (!/leaf/.test(slot)) return false; out.setRGB(1, 1, 1).offsetHSL((random(i, 3) - .5) * .06, (random(i, 4) - .5) * .18, (random(i, 5) - .5) * .22); return true; }, []);
  return <group>{Object.entries(data.out).map(([n, m]) => m.length > 0 && <InstancedKit key={n} parts={parts[n]} transforms={m} jitterColor={/tree|bush/.test(n) ? tint : undefined} />)}</group>;
}

/** Dirt roads that connect every settlement to its nearest neighbour, draped on the terrain. */
export function Roads({ settlements, field }: { settlements: SettlementDTO[]; field: HeightField }) {
  const key = settlements.map(s => s.pos).join(',');
  const geometry = useMemo(() => {
    const pts = settlements.map(s => field.cellPosition(s.pos)), vertices: number[] = [], uvs: number[] = [], indices: number[] = [];
    const links = new Set<string>(); pts.forEach((a, i) => { let best = -1, bd = Infinity; pts.forEach((b, j) => { if (i !== j && a.distanceTo(b) < bd) { bd = a.distanceTo(b); best = j; } }); if (best >= 0) links.add([i, best].sort().join('-')); });
    for (const l of links) {
      const [i, j] = l.split('-').map(Number), a = pts[i], b = pts[j], len = a.distanceTo(b), seg = Math.ceil(len / .2), base = vertices.length / 3;
      const dir = new THREE.Vector3().subVectors(b, a).setY(0).normalize(), nx = -dir.z, nz = dir.x;
      for (let s = 0; s <= seg; s++) {
        const t = s / seg, wob = Math.sin(t * Math.PI * 2.4 + i) * .35 * Math.sin(t * Math.PI), x = mix(a.x, b.x, t) + nx * wob, z = mix(a.z, b.z, t) + nz * wob, w = .2 + .04 * Math.sin(t * 17);
        for (const side of [-1, 1]) { const xx = x + nx * w * side, zz = z + nz * w * side; vertices.push(xx, groundHeightAt(xx, zz) + .03, zz); uvs.push(side * .5 + .5, t * len * 1.6); }
        if (s < seg) { const n = base + s * 2; indices.push(n, n + 1, n + 2, n + 1, n + 3, n + 2); }
      }
    }
    if (!vertices.length) return null;
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2)); g.setIndex(indices); g.computeVertexNormals(); return g;
  }, [key, field]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => geometry?.dispose(), [geometry]);
  const material = useMemo(() => {
    const size = 64, d = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) { const i = (y * size + x) * 4, edge = clamp(Math.min(x, size - 1 - x) / 14, 0, 1), n = random(y * size + x, 2); const v = 150 + n * 40; d[i] = v; d[i + 1] = v * .86; d[i + 2] = v * .66; d[i + 3] = Math.round(edge * edge * 255 * (.85 + n * .15)); }
    const t = new THREE.DataTexture(d, size, size); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.needsUpdate = true;
    return new THREE.MeshStandardMaterial({ map: t, transparent: true, roughness: 1, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, side: THREE.DoubleSide });
  }, []);
  useEffect(() => () => { material.map?.dispose(); material.dispose(); }, [material]);
  return geometry ? <mesh geometry={geometry} material={material} receiveShadow renderOrder={1} /> : null;
}
