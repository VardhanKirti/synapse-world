import { useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { SettlementDTO } from '../types';
import type { Assets } from './AssetLoader';
import { SEA, groundHeightAt, random, type HeightField } from './heightField';

/** Expansion content: windmills with turning sails, a coastal lighthouse, a standing-stone ring,
 * rowboats bobbing on open water and circling gulls. All sites are derived from the tile map. */
export function Landmarks({ field, settlements, assets, clear }: { field: HeightField; settlements: SettlementDTO[]; assets: Assets; clear?: (x: number, z: number) => boolean }) {
  const { width: W, height: H, terrain } = field, bs = assets.manifest.units.buildingScale;
  const key = settlements.map(s => s.pos).join(',');
  const sites = useMemo(() => {
    const at = (i: number) => ({ x: i % W + .5 - W / 2, z: Math.floor(i / W) + .5 - H / 2 });
    const centers = settlements.map(s => at(s.pos));
    const dCenter = (x: number, z: number) => centers.reduce((m, c) => Math.min(m, Math.hypot(c.x - x, c.z - z)), Infinity);
    const nb = (i: number, t: (v: number) => boolean) => { let n = 0; for (let dz = -1; dz <= 1; dz++) for (let dx = -1; dx <= 1; dx++) { const x = i % W + dx, z = Math.floor(i / W) + dz; if (x >= 0 && z >= 0 && x < W && z < H && t(terrain[z * W + x])) n++; } return n; };
    const best = (pred: (i: number) => boolean, score: (x: number, z: number, i: number) => number) => { let bi = -1, bs2 = -Infinity; terrain.forEach((_, i) => { if (!pred(i)) return; const p = at(i), sc = score(p.x, p.z, i) + random(i, 77) * .5; if (sc > bs2) { bs2 = sc; bi = i; } }); return bi < 0 ? null : at(bi); };
    const mills = settlements.flatMap((_s, k) => { const c = centers[k]; const p = best(i => terrain[i] === 4 || terrain[i] === 1, (x, z, i) => { const d = Math.hypot(x - c.x, z - c.z); return -Math.abs(d - 7.5) + (terrain[i] === 4 ? 2 : 0) - (dCenter(x, z) < 5.5 ? 50 : 0) - (nb(i, v => v === 0) ? 20 : 0); }); return p ? [{ ...p, yaw: Math.atan2(c.x - p.x, c.z - p.z) + .6 }] : []; });
    const light = best(i => terrain[i] !== 0 && nb(i, v => v === 0) >= 3 && nb(i, v => v === 0) <= 6, (x, z) => Math.min(dCenter(x, z), 28));
    const stones = best(i => terrain[i] === 3 || terrain[i] === 1, (x, z, i) => nb(i, v => v === 3) * 2 + Math.min(dCenter(x, z), 20) * .3 - (light && Math.hypot(light.x - x, light.z - z) < 12 ? 30 : 0) - nb(i, v => v === 0) * 5);
    const boats: { x: number; z: number; ph: number }[] = [];
    terrain.forEach((t, i) => { if (t === 0 && boats.length < 9 && random(i, 91) < .02 && nb(i, v => v === 0) === 9 && i % W > 3 && i % W < W - 4) { const p = at(i); if (groundHeightAt(p.x, p.z) < SEA - .4) boats.push({ ...p, ph: random(i, 5) * 6.28 }); } });
    const ok = (p: { x: number; z: number } | null) => (p && !clear?.(p.x, p.z) ? p : null);
    return { mills: mills.filter(m => !clear?.(m.x, m.z)), light: ok(light), stones: ok(stones), boats };
  }, [key, field, clear]); // eslint-disable-line react-hooks/exhaustive-deps

  const group = useMemo(() => {
    const root = new THREE.Group(), blades: THREE.Object3D[] = [], boats: { o: THREE.Object3D; x: number; z: number; ph: number }[] = [];
    const drop = (name: string, x: number, z: number, yaw: number, scale: number, sink = .02) => { const o = assets.prefab(name); o.position.set(x, groundHeightAt(x, z) - sink, z); o.rotation.y = yaw; o.scale.setScalar(scale); root.add(o); return o; };
    sites.mills.forEach(m => { const o = drop('windmill', m.x, m.z, m.yaw, bs * 1.1); const b = assets.prefab('windmill_blades'); b.position.set(0, 2.95, .95); o.add(b); blades.push(b); });
    if (sites.light) drop('lighthouse', sites.light.x, sites.light.z, 0, bs * 1.4, .1);
    if (sites.stones) drop('standing_stones', sites.stones.x, sites.stones.z, 0, bs * 1.3);
    sites.boats.forEach(b => { const o = assets.prefab('rowboat'); o.scale.setScalar(bs * 1.5); o.rotation.y = b.ph; root.add(o); boats.push({ o, ...b }); });
    return { root, blades, boats };
  }, [sites, assets, bs]);
  useEffect(() => () => { group.root.clear(); }, [group]);

  // gulls: two-triangle wings, flapping by roll, circling over coast & settlements
  const birds = useMemo(() => {
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, .12, -.5, .04, -.05, 0, 0, -.12, 0, 0, .12, 0, 0, -.12, .5, .04, -.05], 3)); g.computeVertexNormals();
    const m = new THREE.InstancedMesh(g, new THREE.MeshBasicMaterial({ color: '#f4f4ee', side: THREE.DoubleSide }), 16); m.frustumCulled = false; return m;
  }, []);
  const centres = useMemo(() => { const c = settlements.map(s => ({ x: s.pos % W + .5 - W / 2, z: Math.floor(s.pos / W) + .5 - H / 2 })); if (sites.light) c.push(sites.light); return c; }, [key, sites]); // eslint-disable-line react-hooks/exhaustive-deps
  const o = useMemo(() => new THREE.Object3D(), []);
  useEffect(() => () => { birds.geometry.dispose(); (birds.material as THREE.Material).dispose(); birds.dispose(); }, [birds]);
  const t0 = useRef(0);
  useFrame((_, dt) => {
    t0.current += dt; const t = t0.current;
    group.blades.forEach((b, i) => { b.rotation.z = t * (.5 + i * .08); });
    group.boats.forEach(({ o: boat, x, z, ph }) => { boat.position.set(x + Math.sin(t * .13 + ph) * .6, SEA + .03 + Math.sin(t * 1.3 + ph) * .025, z + Math.cos(t * .11 + ph) * .6); boat.rotation.z = Math.sin(t * 1.1 + ph) * .05; boat.rotation.x = Math.cos(t * .9 + ph) * .04; });
    for (let i = 0; i < 16; i++) {
      const c = centres[i % centres.length]; if (!c) break; const r = 3 + (i % 5) * 1.3, a = t * (.22 + (i % 4) * .03) * (i % 2 ? 1 : -1) + i * 1.7;
      o.position.set(c.x + Math.cos(a) * r, 5.5 + (i % 4) * .9 + Math.sin(t * .7 + i), c.z + Math.sin(a) * r); o.rotation.set(0, -a + (i % 2 ? 0 : Math.PI) , Math.sin(t * 7 + i) * .45); o.scale.setScalar(.5); o.updateMatrix(); birds.setMatrixAt(i, o.matrix);
    }
    birds.count = centres.length ? 16 : 0; birds.instanceMatrix.needsUpdate = true;
  });
  return <><primitive object={group.root} /><primitive object={birds} /></>;
}
