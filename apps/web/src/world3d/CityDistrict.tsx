import { useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { Assets } from './AssetLoader';
import type { Plan, Placed } from './district';
import { groundHeightAt, random } from './heightField';
import { InstancedKit, place } from './Settlements3D';

type Pt = { x: number; z: number };
const CAR_COLORS = ['#b3392f', '#2f5f8f', '#e0b040', '#e8e6df', '#3f7a52', '#2a2c31'];

/** a ribbon draped on the terrain along a polyline (closed optional) */
export function ribbon(pts: Pt[], width: number, lift: number, closed = false, uvLen = .8) {
  const v: number[] = [], uv: number[] = [], idx: number[] = []; let run = 0;
  const n = pts.length;
  for (let i = 0; i < n; i++) {
    const a = pts[closed ? (i + n - 1) % n : Math.max(0, i - 1)], b = pts[closed ? (i + 1) % n : Math.min(n - 1, i + 1)];
    const dx = b.x - a.x, dz = b.z - a.z, d = Math.hypot(dx, dz) || 1, nx = -dz / d, nz = dx / d;
    if (i) run += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z);
    for (const s of [-1, 1]) { const x = pts[i].x + nx * width / 2 * s, z = pts[i].z + nz * width / 2 * s; v.push(x, groundHeightAt(x, z) + lift, z); uv.push(s * .5 + .5, run / uvLen); }
    if (i < n - 1 || closed) { const j = (i + 1) % n, a0 = i * 2, b0 = j * 2; idx.push(a0, a0 + 1, b0, a0 + 1, b0 + 1, b0); }
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(v, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx); g.computeVertexNormals(); return g;
}
export function disc(cx: number, cz: number, r: number, lift: number) {
  const v = [cx, groundHeightAt(cx, cz) + lift, cz], uv = [.5, .5], idx: number[] = [], N = 40;
  for (let i = 0; i <= N; i++) { const a = i / N * Math.PI * 2, x = cx + Math.cos(a) * r, z = cz + Math.sin(a) * r; v.push(x, groundHeightAt(x, z) + lift, z); uv.push(.5 + Math.cos(a) * .5, .5 + Math.sin(a) * .5); if (i < N) idx.push(0, i + 2, i + 1); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(v, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx); g.computeVertexNormals(); return g;
}
export function pavementTexture(kind: 'asphalt' | 'cobble') {
  const S = 128, d = new Uint8Array(S * S * 4);
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    const i = (y * S + x) * 4, n = random(y * S + x, 7); let r: number, g: number, b: number, a = 255;
    if (kind === 'asphalt') {
      const u = x / S, edge = u < .06 || u > .94, dash = Math.abs(u - .5) < .018 && (y % 64) < 34;
      const base = 52 + n * 22; r = g = b = base; b += 3;
      if (edge) { r = g = b = 150 + n * 20; } if (dash) { r = 226; g = 214; b = 150; }
    } else {
      const row = Math.floor(y / 16), bx = (x + (row % 2) * 8) % 16, by = y % 16, mortar = bx < 1.5 || by < 1.5, tone = random(Math.floor((x + (row % 2) * 8) / 16) + row * 31, 5);
      const base = mortar ? 96 : 152 + tone * 38 + n * 10; r = base; g = base * .96; b = base * .88;
    }
    d[i] = r; d[i + 1] = g; d[i + 2] = b; d[i + 3] = a;
  }
  const t = new THREE.DataTexture(d, S, S); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.anisotropy = 8; t.needsUpdate = true;
  if (kind === 'cobble') t.repeat.set(1, 1); return t;
}

function Pavements({ plan }: { plan: Plan }) {
  const { asphalt, cobble, geos } = useMemo(() => {
    const asphalt = new THREE.MeshStandardMaterial({ map: pavementTexture('asphalt'), roughness: .92, polygonOffset: true, polygonOffsetFactor: -5, polygonOffsetUnits: -5 });
    const cobble = new THREE.MeshStandardMaterial({ map: pavementTexture('cobble'), roughness: .95, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 });
    const { x, z } = plan.site;
    const geos = {
      plaza: disc(x, z, 1.45, .035),
      walk: ribbon(plan.ring, 1.95, .03, true, 1.6),
      road: ribbon(plan.ring, .95, .045, true, 1.2),
      links: plan.connectors.map(c => ribbon(c, .72, .045, false, 1.2)),
      linkWalk: plan.connectors.map(c => ribbon(c, 1.0, .03, false, 1.6)),
    };
    return { asphalt, cobble, geos };
  }, [plan]);
  useEffect(() => () => { asphalt.map?.dispose(); cobble.map?.dispose(); asphalt.dispose(); cobble.dispose(); Object.values(geos).flat().forEach(g => g.dispose()); }, [asphalt, cobble, geos]);
  return <group>
    <mesh geometry={geos.plaza} material={cobble} receiveShadow renderOrder={1} />
    <mesh geometry={geos.walk} material={cobble} receiveShadow renderOrder={1} />
    {geos.linkWalk.map((g, i) => <mesh key={`w${i}`} geometry={g} material={cobble} receiveShadow renderOrder={1} />)}
    <mesh geometry={geos.road} material={asphalt} receiveShadow renderOrder={2} />
    {geos.links.map((g, i) => <mesh key={`l${i}`} geometry={g} material={asphalt} receiveShadow renderOrder={2} />)}
  </group>;
}

/** Overhead transmission lines: lattice pylons from the substation to every village, with sagging wires. */
export function PowerGrid({ plan, assets, bs }: { plan: Pick<Plan, 'pylonLines'>; assets: Assets; bs: number }) {
  const S = bs * 1.25;
  const { transforms, wires } = useMemo(() => {
    const transforms: THREE.Matrix4[] = [], pos: number[] = [];
    const arms: [number, number][] = [[-1.25, 4.3], [1.25, 4.3], [-.9, 3.6], [.9, 3.6]];
    plan.pylonLines.forEach(line => {
      line.forEach((p, i) => { if (!Number.isNaN(p.x)) transforms.push(place(p.x, p.z, p.yaw, S, .06)); const q = line[i + 1]; if (!q || Number.isNaN(p.x) || Number.isNaN(q.x)) return;
        const wp = (pp: typeof p, [ox, oy]: [number, number]) => new THREE.Vector3(pp.x + Math.cos(pp.yaw) * ox * S, groundHeightAt(pp.x, pp.z) - .06 + oy * S, pp.z - Math.sin(pp.yaw) * ox * S);
        arms.forEach(arm => { const a = wp(p, arm), b = wp(q, arm), N = 10; for (let k = 0; k < N; k++) { const t0 = k / N, t1 = (k + 1) / N, sag = (t: number) => -.5 * S * 1.1 * (1 - (2 * t - 1) ** 2); const pa = a.clone().lerp(b, t0), pb = a.clone().lerp(b, t1); pa.y += sag(t0); pb.y += sag(t1); pos.push(pa.x, pa.y, pa.z, pb.x, pb.y, pb.z); } });
      });
    });
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); return { transforms, wires: g };
  }, [plan, S]);
  const parts = useMemo(() => assets.parts('pylon'), [assets]);
  const mat = useMemo(() => new THREE.LineBasicMaterial({ color: '#25282b' }), []);
  useEffect(() => () => { wires.dispose(); mat.dispose(); }, [wires, mat]);
  return <group>{transforms.length > 0 && <InstancedKit parts={parts} transforms={transforms} />}<lineSegments geometry={wires} material={mat} frustumCulled={false} /></group>;
}

/** Traffic: sedans circle the ring road in both lanes; vans shuttle along the paved links; a few cars are parked. */
function Traffic({ plan, assets, bs }: { plan: Plan; assets: Assets; bs: number }) {
  const cars = useMemo(() => {
    const mk = (name: string, color: string) => { const o = assets.prefab(name); o.scale.setScalar(bs); o.traverse(n => { const m = n as THREE.Mesh; if (m.isMesh && (m.material as THREE.Material).name === 'car_paint') { m.material = (m.material as THREE.MeshStandardMaterial).clone(); (m.material as THREE.MeshStandardMaterial).color.set(color); } }); return o; };
    const ring = plan.ring, len = ring.map((p, i) => Math.hypot(ring[(i + 1) % ring.length].x - p.x, ring[(i + 1) % ring.length].z - p.z)), total = len.reduce((a, c) => a + c, 0);
    const loop = [0, 1, 2, 3].map(k => ({ obj: mk(k % 3 === 2 ? 'car_van' : 'car_sedan', CAR_COLORS[(k * 2 + 1) % CAR_COLORS.length]), kind: 'loop' as const, s: total * (k / 4 + .05), dir: k % 2 ? -1 : 1, speed: .7 + k * .08, path: ring, len, total }));
    const links = plan.connectors.map((c, i) => { const l = c.slice(1).map((p, j) => Math.hypot(p.x - c[j].x, p.z - c[j].z)); return { obj: mk(i ? 'car_van' : 'car_sedan', CAR_COLORS[(i * 3 + 2) % CAR_COLORS.length]), kind: 'link' as const, s: 0, dir: 1, speed: .9 + i * .15, path: c, len: l, total: l.reduce((a, b) => a + b, 0) }; });
    const parked = plan.parked.map((p, i) => { const o = mk(p.van ? 'car_van' : 'car_sedan', CAR_COLORS[(i + 3) % CAR_COLORS.length]); o.position.set(p.x, groundHeightAt(p.x, p.z) + .02, p.z); o.rotation.y = p.yaw; return o; });
    return { moving: [...loop, ...links], parked };
  }, [plan, assets, bs]);
  const group = useRef<THREE.Group>(null);
  useEffect(() => { const g = group.current; if (!g) return; cars.moving.forEach(c => g.add(c.obj)); cars.parked.forEach(o => g.add(o)); return () => { g.clear(); }; }, [cars]);
  const tmp = useMemo(() => ({ a: new THREE.Vector3(), b: new THREE.Vector3() }), []);
  useFrame((_, dt) => {
    const step = Math.min(dt, .1);
    for (const c of cars.moving) {
      const closed = c.kind === 'loop', n = c.path.length;
      c.s += c.dir * c.speed * step;
      if (closed) c.s = ((c.s % c.total) + c.total) % c.total; else if (c.s > c.total) { c.s = c.total; c.dir = -1; } else if (c.s < 0) { c.s = 0; c.dir = 1; }
      let k = 0, acc = c.s; while (k < n - (closed ? 0 : 1) && acc > c.len[k]) { acc -= c.len[k]; k++; } k = Math.min(k, c.len.length - 1);
      const a = c.path[k], b = c.path[(k + 1) % n], t = c.len[k] ? acc / c.len[k] : 0, dx = b.x - a.x, dz = b.z - a.z, d = Math.hypot(dx, dz) || 1;
      const lane = (closed ? (c.dir > 0 ? -1 : 1) : c.dir > 0 ? 1 : -1) * .24, nx = -dz / d, nz = dx / d;
      const x = a.x + dx * t + nx * lane, z = a.z + dz * t + nz * lane;
      const fx = dx * c.dir, fz = dz * c.dir; tmp.a.set(x, groundHeightAt(x, z) + .02, z);
      c.obj.position.lerp(tmp.a, c.obj.position.lengthSq() ? .5 : 1);
      const yaw = Math.atan2(fz, -fx); let dy = yaw - c.obj.rotation.y; dy = Math.atan2(Math.sin(dy), Math.cos(dy)); c.obj.rotation.y += dy * .25;
    }
  });
  return <group ref={group} />;
}

export function CityDistrict({ plan, assets }: { plan: Plan; assets: Assets }) {
  const bs = assets.manifest.units.buildingScale;
  const groups = useMemo(() => {
    const by = (list: Placed[], sink = 0) => { const m = new Map<string, THREE.Matrix4[]>(); list.forEach(p => { const a = m.get(p.name) ?? []; a.push(place(p.x, p.z, p.yaw, p.scale, p.name.includes('solar') || p.name === 'substation' ? .05 : sink)); m.set(p.name, a); }); return [...m].map(([name, transforms]) => ({ name, transforms, parts: assets.parts(name) })); };
    return { buildings: by(plan.buildings, .06), furniture: by([...plan.lamps, ...plan.props]) };
  }, [plan, assets]);
  return <group>
    <Pavements plan={plan} />
    {groups.buildings.map(g => <InstancedKit key={g.name} parts={g.parts} transforms={g.transforms} occluder />)}
    {groups.furniture.map(g => <InstancedKit key={g.name} parts={g.parts} transforms={g.transforms} />)}
    <PowerGrid plan={plan} assets={assets} bs={bs} />
    <Traffic plan={plan} assets={assets} bs={bs} />
  </group>;
}
