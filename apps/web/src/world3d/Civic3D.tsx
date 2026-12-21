import { useFrame } from '@react-three/fiber';
import { memo, useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import type { PlaceDTO } from '../types';
import type { Assets } from './AssetLoader';
import { PowerGrid, disc, pavementTexture, ribbon } from './CityDistrict';
import { PLACE_COLOR, PLACE_LABEL, type CivicPlan, type Placed } from './civic';
import { sky } from './DayNight';
import { groundHeightAt, random } from './heightField';
import { InstancedKit, place } from './Settlements3D';

const CAR_COLORS = ['#b3392f', '#2f5f8f', '#e0b040', '#e8e6df', '#3f7a52', '#2a2c31'];

/** Asphalt roads laid along the domain's own road network, so the roads drawn are the roads people walk. */
function RoadNetwork({ plan }: { plan: CivicPlan }) {
  const { asphalt, curbMat, road, curb } = useMemo(() => {
    const asphalt = new THREE.MeshStandardMaterial({ map: pavementTexture('asphalt'), roughness: .92, emissive: new THREE.Color('#3b4f80'), emissiveIntensity: .14, polygonOffset: true, polygonOffsetFactor: -5, polygonOffsetUnits: -5 });
    const curbMat = new THREE.MeshStandardMaterial({ map: pavementTexture('cobble'), roughness: .95, emissive: new THREE.Color('#2c3a5c'), emissiveIntensity: .1, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 });
    const roadGeos: THREE.BufferGeometry[] = [], curbGeos: THREE.BufferGeometry[] = [];
    for (const c of plan.chains) if (c.pts.length > 1) { roadGeos.push(ribbon(c.pts, .9, .05, false, 1.2)); curbGeos.push(ribbon(c.pts, 1.3, .035, false, 1.6)); }
    for (const j of plan.junctions) { roadGeos.push(disc(j.x, j.z, .6, .052)); curbGeos.push(disc(j.x, j.z, .85, .037)); }
    for (const n of plan.nodes) { roadGeos.push(disc(n.x, n.z, .55, .051)); curbGeos.push(disc(n.x, n.z, .8, .036)); }
    const fix = (gs: THREE.BufferGeometry[]) => gs.map(g => { const h = g.index ? g.toNonIndexed() : g; return h; });
    return { asphalt, curbMat, road: mergeGeometries(fix(roadGeos)), curb: mergeGeometries(fix(curbGeos)) };
  }, [plan]);
  useEffect(() => () => { asphalt.map?.dispose(); curbMat.map?.dispose(); asphalt.dispose(); curbMat.dispose(); road?.dispose(); curb?.dispose(); }, [asphalt, curbMat, road, curb]);
  return <group>{curb && <mesh geometry={curb} material={curbMat} receiveShadow renderOrder={1} />}{road && <mesh geometry={road} material={asphalt} receiveShadow renderOrder={2} />}</group>;
}

function poolTexture() {
  const S = 64, d = new Uint8Array(S * S * 4);
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) { const r = Math.hypot((x + .5) / S * 2 - 1, (y + .5) / S * 2 - 1), a = Math.max(0, 1 - r) ** 1.8, i = (y * S + x) * 4; d[i] = 255; d[i + 1] = 214; d[i + 2] = 150; d[i + 3] = Math.round(a * 255); }
  const t = new THREE.DataTexture(d, S, S); t.magFilter = t.minFilter = THREE.LinearFilter; t.needsUpdate = true; return t;
}

/** Warm light pools on the ground under every lamp (visible only at night) so roads read clearly in the dark. */
function LampPools({ lamps }: { lamps: Placed[] }) {
  const mesh = useRef<THREE.InstancedMesh>(null);
  const { geo, mat } = useMemo(() => ({
    geo: new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
    mat: new THREE.MeshBasicMaterial({ map: poolTexture(), transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false, polygonOffset: true, polygonOffsetFactor: -6 }),
  }), []);
  useEffect(() => { const m = mesh.current; if (!m) return; const d = new THREE.Object3D(); lamps.forEach((l, i) => { d.position.set(l.x, groundHeightAt(l.x, l.z) + .07, l.z); d.scale.setScalar(4.4); d.updateMatrix(); m.setMatrixAt(i, d.matrix); }); m.count = lamps.length; m.instanceMatrix.needsUpdate = true; m.computeBoundingSphere(); }, [lamps]);
  useEffect(() => () => { geo.dispose(); mat.map?.dispose(); mat.dispose(); }, [geo, mat]);
  useFrame(() => { mat.opacity = sky.night * .75; if (mesh.current) mesh.current.visible = sky.night > .02; });
  return <instancedMesh ref={mesh} args={[geo, mat, Math.max(1, lamps.length)]} renderOrder={3} frustumCulled={false} />;
}

/** Cars drive the real road graph, choosing a branch at every junction; fewer are out at night. */
function Traffic({ plan, assets, bs }: { plan: CivicPlan; assets: Assets; bs: number }) {
  const net = useMemo(() => {
    const chains = plan.chains.filter(c => c.pts.length > 1).map(c => { const len = c.pts.slice(1).map((p, i) => Math.hypot(p.x - c.pts[i].x, p.z - c.pts[i].z)); return { ...c, len, total: len.reduce((a, b) => a + b, 0) }; });
    const at = new Map<number, { ci: number; dir: 1 | -1 }[]>();
    chains.forEach((c, ci) => { (at.get(c.from) ?? at.set(c.from, []).get(c.from)!).push({ ci, dir: 1 }); (at.get(c.to) ?? at.set(c.to, []).get(c.to)!).push({ ci, dir: -1 }); });
    return { chains, at };
  }, [plan]);
  const cars = useMemo(() => {
    if (!net.chains.length) return [];
    const mk = (name: string, color: string) => { const o = assets.prefab(name); o.scale.setScalar(bs); o.traverse(n => { const m = n as THREE.Mesh; if (m.isMesh && (m.material as THREE.Material).name === 'car_paint') { m.material = (m.material as THREE.MeshStandardMaterial).clone(); (m.material as THREE.MeshStandardMaterial).color.set(color); } }); return o; };
    const total = net.chains.reduce((a, c) => a + c.total, 0), n = Math.min(14, Math.max(4, Math.round(total / 28)));
    return Array.from({ length: n }, (_, k) => { const ci = Math.floor(random(k, 3) * net.chains.length), c = net.chains[ci]; return { obj: mk(k % 4 === 3 ? 'car_van' : 'car_sedan', CAR_COLORS[k % CAR_COLORS.length]), ci, dir: (random(k, 9) > .5 ? 1 : -1) as 1 | -1, s: random(k, 5) * c.total, speed: .9 + random(k, 6) * .5, night: k % 2 === 0, rnd: k * 7 + 1 }; });
  }, [net, assets, bs]);
  const group = useRef<THREE.Group>(null);
  useEffect(() => { const g = group.current; if (!g) return; cars.forEach(c => g.add(c.obj)); return () => { g.clear(); }; }, [cars]);
  const tmp = useMemo(() => new THREE.Vector3(), []);
  useFrame((_, dt) => {
    const step = Math.min(dt, .1);
    for (const c of cars) {
      c.obj.visible = sky.night < .5 || c.night;
      const ch = net.chains[c.ci]; c.s += c.speed * step * c.dir;
      if (c.s > ch.total || c.s < 0) {
        const node = c.dir > 0 ? ch.to : ch.from, opts = net.at.get(node) ?? [], pool = opts.filter(o => !(o.ci === c.ci)), list = pool.length ? pool : opts;
        c.rnd = (c.rnd * 1103515245 + 12345) & 0x7fffffff; const pick = list[c.rnd % Math.max(1, list.length)];
        if (pick) { c.ci = pick.ci; c.dir = pick.dir; c.s = pick.dir > 0 ? 0 : net.chains[pick.ci].total; } else { c.dir = (-c.dir) as 1 | -1; c.s = Math.min(Math.max(c.s, 0), ch.total); }
        continue;
      }
      const cc = net.chains[c.ci]; let k = 0, acc = c.s; while (k < cc.len.length - 1 && acc > cc.len[k]) { acc -= cc.len[k]; k++; }
      const a = cc.pts[k], b = cc.pts[k + 1], t = cc.len[k] ? acc / cc.len[k] : 0, dx = (b.x - a.x) * c.dir, dz = (b.z - a.z) * c.dir, d = Math.hypot(dx, dz) || 1;
      const lane = .2, x = a.x + (b.x - a.x) * t - dz / d * lane, z = a.z + (b.z - a.z) * t + dx / d * lane;
      tmp.set(x, groundHeightAt(x, z) + .03, z); c.obj.position.lerp(tmp, c.obj.position.lengthSq() ? .5 : 1);
      const yaw = Math.atan2(dz, -dx); let dy = yaw - c.obj.rotation.y; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); c.obj.rotation.y += dy * .25;
    }
  });
  return <group ref={group} />;
}

/** Projects every building's label into screen space (DOM chips live outside the canvas: no drei <Html> unmount crashes). */
export function PlaceProjection({ plan, labels }: { plan: CivicPlan; labels: React.RefObject<Map<number, HTMLDivElement>> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    for (const b of plan.buildings) {
      const el = b.placeId !== undefined ? labels.current?.get(b.placeId) : undefined; if (!el) continue;
      v.set(b.x, groundHeightAt(b.x, b.z) + 2.7, b.z); const dist = camera.position.distanceTo(v); v.project(camera);
      const on = v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1 && dist < 170;
      el.style.opacity = on ? String(Math.min(1, (170 - dist) / 40)) : '0';
      if (on) el.style.transform = `translate(${(v.x * .5 + .5) * size.width}px, ${(-v.y * .5 + .5) * size.height}px) translate(-50%,-110%)`;
    }
  });
  return null;
}
export function PlaceChips({ plan, places, labels }: { plan: CivicPlan; places: PlaceDTO[]; labels: React.RefObject<Map<number, HTMLDivElement>> }) {
  return <>{plan.buildings.map(b => { const p = places.find(q => q.id === b.placeId); if (!p) return null;
    return <div key={p.id} ref={el => { if (el) labels.current?.set(p.id, el); else labels.current?.delete(p.id); }} className="place-label place-chip" style={{ ['--pc' as string]: PLACE_COLOR[p.kind] ?? '#fff', opacity: 0 }}><i />{PLACE_LABEL[p.kind] ?? p.kind}<small>{p.name}</small></div>; })}</>;
}

export const Civic3D = memo(function Civic3D({ plan, assets }: { plan: CivicPlan; assets: Assets }) {
  const bs = assets.manifest.units.buildingScale;
  const powerPlan = useMemo(() => ({ pylonLines: plan.pylonLines }), [plan]);
  const groups = useMemo(() => {
    const by = (list: Placed[], sink = 0) => { const m = new Map<string, THREE.Matrix4[]>(); list.forEach(p => { const a = m.get(p.name) ?? []; a.push(place(p.x, p.z, p.yaw, p.scale, p.name.includes('solar') || p.name === 'substation' ? .05 : sink)); m.set(p.name, a); }); return [...m].map(([name, transforms]) => ({ name, transforms, parts: assets.parts(name) })); };
    return { buildings: by([...plan.buildings, ...plan.extras.filter(e => e.name !== 'bus_shelter')], .06), furniture: by([...plan.lamps, ...plan.extras.filter(e => e.name === 'bus_shelter')]) };
  }, [plan, assets]);
  return <group>
    <RoadNetwork plan={plan} />
    {groups.buildings.map(g => <InstancedKit key={g.name} parts={g.parts} transforms={g.transforms} occluder />)}
    {groups.furniture.map(g => <InstancedKit key={g.name} parts={g.parts} transforms={g.transforms} />)}
    <LampPools lamps={plan.lamps} />
    <PowerGrid plan={powerPlan} assets={assets} bs={bs} />
    <Traffic plan={plan} assets={assets} bs={bs} />
  </group>;
});
