import { Html } from '@react-three/drei';
import { useFrame } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { CitizenDTO } from '../types';
import { useWorldStore } from '../store';
import { wasDrag } from './navigation';
import { type Assets, type ClipName, applyAppearance, hash01 } from './AssetLoader';
import { groundHeightAt, type HeightField } from './heightField';
import { livePose } from './livePose';
import { sky } from './DayNight';

/** Night-time foot ring colour per profession (also drawn in the legend). */
export const ROLE_RING: Record<string, string> = {
  gatherer: '#6fe35a', builder: '#ff9f1c', trader: '#d4ee3a', scout: '#22d3c5', mediator: '#b388ff', steward: '#ff6fb5', teacher: '#4d9dff',
  student: '#9ad7ff', lawyer: '#9b4dff', shopkeeper: '#ff7a45', chef: '#ff3b3b', banker: '#e6b422', doctor: '#f2ffff', police: '#2a5bff',
};


/** Strict three-tier LOD, decided per citizen from camera distance (with hysteresis):
 *  NEAR  (Follow / Inspect)  – articulated GLB human (idle/walk/work clips) + contact shadow
 *  MID   (Settlement view)   – instanced simplified human, matte, no emissive
 *  FAR   (Overview)          – flat ground markers, clustered; never tall glowing sticks            */
const NEAR = 9, MID = 40, POOL = 16, MAX = 192, TRAIL = 14;
const HYST = 1.15;

const blobTexture = (() => {
  let t: THREE.DataTexture | null = null;
  return () => t ??= (() => {
    const size = 64, data = new Uint8Array(size * size * 4);
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) { const d = Math.hypot((x + .5) / size * 2 - 1, (y + .5) / size * 2 - 1), i = (y * size + x) * 4; data[i] = data[i + 1] = data[i + 2] = 18; data[i + 3] = Math.round(Math.exp(-d * d * 3.6) * Math.max(0, 1 - d) * 200); }
    const tex = new THREE.DataTexture(data, size, size); tex.magFilter = THREE.LinearFilter; tex.needsUpdate = true; return tex;
  })();
})();

function bigBounds(m: THREE.InstancedMesh) { m.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1e5); m.frustumCulled = false; }
const dummy = new THREE.Object3D(), tmpColor = new THREE.Color();

interface Rig { rig: ReturnType<Assets['spawnHuman']>; id: number; speed: number; timeScale: number }

export function CitizenLayer({ field, assets, snapshot, trails }: { field: HeightField; assets: Assets; /** a checkpoint's citizens when previewing history; live world otherwise */ snapshot?: CitizenDTO[]; trails: boolean }) {
  const historical = !!snapshot;
  const { manifest } = assets, hp = manifest.packs.humanoid;
  const snapshotRef = useRef(snapshot); snapshotRef.current = snapshot;
  const workSet = useMemo(() => new Set(hp.workActions), [hp]);
  const roleColor = useMemo(() => {
    const m = new Map<string, THREE.Color>(); Object.entries(manifest.palette.tunic).forEach(([k, v]) => m.set(k, new THREE.Color(v))); return m;
  }, [manifest]);

  // ---------- NEAR: pooled articulated rigs ----------
  const rigs = useMemo<Rig[]>(() => Array.from({ length: POOL }, () => ({ rig: assets.spawnHuman(), id: -1, speed: 0, timeScale: 1 })), [assets]);
  useEffect(() => () => rigs.forEach(r => r.rig.dispose()), [rigs]);

  // ---------- MID: instanced low-poly human (one InstancedMesh per material slot) ----------
  const mid = useMemo(() => assets.lod1Parts().map(p => {
    const material = (p.material as THREE.MeshStandardMaterial).clone();
    const mesh = new THREE.InstancedMesh(p.geometry, material, MAX); mesh.castShadow = true; mesh.count = 0; bigBounds(mesh);
    return { mesh, tint: p.slot === 'tunic' };
  }), [assets]);
  useEffect(() => () => mid.forEach(m => { (m.mesh.material as THREE.Material).dispose(); m.mesh.dispose(); }), [mid]);
  const midIds = useRef<number[]>([]), farIds = useRef<number[]>([]);

  // ---------- FAR: ground markers + contact blobs + trails ----------
  const far = useMemo(() => {
    const disc = new THREE.InstancedMesh(new THREE.CircleGeometry(1, 20).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ transparent: true, opacity: .95, polygonOffset: true, polygonOffsetFactor: -3 }), MAX);
    const ring = new THREE.InstancedMesh(new THREE.RingGeometry(1, 1.32, 24).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: '#1a1d1b', transparent: true, opacity: .55, polygonOffset: true, polygonOffsetFactor: -2 }), MAX);
    const blob = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: blobTexture(), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1 }), MAX);
    [disc, ring, blob].forEach(m => { m.count = 0; bigBounds(m); }); blob.renderOrder = 1; ring.renderOrder = 2; disc.renderOrder = 3;
    return { disc, ring, blob };
  }, []);
  useEffect(() => () => Object.values(far).forEach(m => { (m.material as THREE.Material).dispose(); m.geometry.dispose(); m.dispose(); }), [far]);

  const rings = useMemo(() => {
    const m = new THREE.InstancedMesh(new THREE.RingGeometry(.78, 1, 32).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false, toneMapped: false, polygonOffset: true, polygonOffsetFactor: -7, side: THREE.DoubleSide }), MAX);
    m.count = 0; m.renderOrder = 6; bigBounds(m); m.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(MAX * 3), 3); return m;
  }, []);
  useEffect(() => () => { (rings.material as THREE.Material).dispose(); rings.geometry.dispose(); rings.dispose(); }, [rings]);
  const ringColors = useMemo(() => new Map(Object.entries(ROLE_RING).map(([k, v]) => [k, new THREE.Color(v)])), []);
  const trailGeo = useMemo(() => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(MAX * TRAIL * 2 * 3), 3)); g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(MAX * TRAIL * 2 * 3), 3)); g.setDrawRange(0, 0); return g; }, []);
  useEffect(() => () => trailGeo.dispose(), [trailGeo]);

  const spot = useRef<THREE.Group>(null), spotTarget = useMemo(() => new THREE.Object3D(), []), beam = useMemo(() => {
    const g = new THREE.CylinderGeometry(.06, .55, 1, 28, 1, true); g.translate(0, .5, 0);
    const pos = g.attributes.position, col = new Float32Array(pos.count * 4);
    for (let i = 0; i < pos.count; i++) { const t = pos.getY(i); col.set([1, .93, .7, Math.pow(1 - t, 1.3) * Math.min(1, t * 3.2) * .2], i * 4); }
    g.setAttribute('color', new THREE.BufferAttribute(col, 4)); return g;
  }, []);
  useEffect(() => () => beam.dispose(), [beam]);
  const selRing = useRef<THREE.Mesh>(null), tag = useRef<THREE.Group>(null), lod = useRef(new Map<number, number>());
  const tagInfo = useRef({ id: -1 });
  const order = useRef<{ id: number; d: number }[]>([]);

  useEffect(() => { livePose.clear(); lod.current.clear(); }, [field]);
  useEffect(() => () => livePose.clear(), []);

  useFrame(({ camera }, rawDt) => {
    const dt = Math.min(rawDt, .1), W = field.width, H = field.height;
    const store = useWorldStore.getState(), selected = store.selectedCitizenId, list = snapshotRef.current ?? Object.values(store.citizens);
    const k = 1 - Math.exp(-dt * 6.5);
    const near: { c: CitizenDTO; d: number }[] = []; order.current.length = 0;
    // 1. integrate poses (smoothing toward the simulation's cell; grounded via groundHeightAt)
    for (const c of list) {
      if (!c.alive) { livePose.delete(c.id); continue; }
      const tx = c.pos % W + .5 - W / 2, tz = Math.floor(c.pos / W) + .5 - H / 2;
      let p = livePose.get(c.id);
      if (!p) { p = { pos: new THREE.Vector3(tx, groundHeightAt(tx, tz), tz), heading: hash01(c.id) * 6.28, speed: 0, trail: [], lastCell: c.pos }; livePose.set(c.id, p); }
      const px = p.pos.x, pz = p.pos.z;
      if (historical) { p.pos.set(tx, groundHeightAt(tx, tz), tz); p.speed = 0; }
      else {
        p.pos.x += (tx - px) * k; p.pos.z += (tz - pz) * k; p.pos.y = groundHeightAt(p.pos.x, p.pos.z);
        const vx = p.pos.x - px, vz = p.pos.z - pz, sp = Math.hypot(vx, vz) / Math.max(dt, 1e-3);
        p.speed += (sp - p.speed) * Math.min(1, dt * 8);
        if (sp > .25) { let dh = Math.atan2(vx, vz) - p.heading; dh = Math.atan2(Math.sin(dh), Math.cos(dh)); p.heading += dh * Math.min(1, dt * 9); }
      }
      if (trails && p.lastCell !== c.pos) { p.lastCell = c.pos; p.trail.push(p.pos.clone()); if (p.trail.length > TRAIL) p.trail.shift(); }
      const d = camera.position.distanceTo(p.pos);
      const prev = lod.current.get(c.id) ?? 2;
      const n = prev === 0 ? NEAR * HYST : NEAR, m = prev <= 1 ? MID * HYST : MID;
      const level = d < n ? 0 : d < m ? 1 : 2; lod.current.set(c.id, level);
      if (level === 0) near.push({ c, d }); else order.current.push({ id: c.id, d: level });
    }
    // 2. NEAR rigs (nearest POOL citizens); overflow degrades to MID
    near.sort((a, b) => a.d - b.d);
    const want = new Map<number, CitizenDTO>(); near.slice(0, POOL).forEach(n => want.set(n.c.id, n.c));
    near.slice(POOL).forEach(n => order.current.push({ id: n.c.id, d: 1 }));
    for (const r of rigs) if (r.id >= 0 && !want.has(r.id)) { r.id = -1; r.rig.root.visible = false; }
    for (const [id, c] of want) {
      let r = rigs.find(x => x.id === id);
      if (!r) { r = rigs.find(x => x.id < 0); if (!r) continue; r.id = id; applyAppearance(r.rig, assets, id, c.role); r.rig.actions.idle.time = hash01(id, 4) * 3; r.rig.root.visible = true; }
      const p = livePose.get(id)!, a = r.rig.actions;
      r.rig.root.position.copy(p.pos); r.rig.root.rotation.y = p.heading;
      const action = store.citizens[id]?.action ?? c.decision?.action ?? null;
      const next: ClipName = p.speed > .35 ? 'walk' : action && workSet.has(action) ? 'work' : 'idle';
      if (next !== r.rig.current) { const from = a[r.rig.current], to = a[next]; to.reset().play(); from.crossFadeTo(to, .28, false); r.rig.current = next; }
      if (next === 'walk') a.walk.timeScale = THREE.MathUtils.clamp(p.speed / (hp.walkSpeedRef * manifest.units.worldUnitsPerHuman), .7, 2.4);
      r.rig.mixer.update(dt);
    }
    // 3. MID + FAR instancing
    let nm = 0, nf = 0, nb = 0; midIds.current.length = 0; farIds.current.length = 0;
    const buckets = new Map<number, { id: number; n: number; x: number; z: number; color: THREE.Color }>();
    for (const o of order.current) {
      const c = store.citizens[o.id] ?? list.find(x => x.id === o.id); if (!c) continue; const p = livePose.get(o.id)!, col = roleColor.get(c.role) ?? roleColor.get('default')!;
      if (o.d === 1 && nm < MAX) {
        dummy.position.copy(p.pos); dummy.rotation.set(0, p.heading, 0); dummy.scale.setScalar(manifest.units.worldUnitsPerHuman); dummy.updateMatrix();
        for (const m of mid) { m.mesh.setMatrixAt(nm, dummy.matrix); if (m.tint) m.mesh.setColorAt(nm, tmpColor.copy(col).offsetHSL(0, 0, (hash01(o.id, 7) - .5) * .08)); }
        midIds.current[nm++] = o.id;
        if (nb < MAX) { dummy.position.copy(p.pos).y += .02; dummy.rotation.set(0, 0, 0); dummy.scale.set(.4, 1, .4); dummy.updateMatrix(); far.blob.setMatrixAt(nb++, dummy.matrix); }
      } else if (o.d === 2) {
        // cluster by 2×2 cells so a crowd reads as one marker whose size ∝ √count
        const key = Math.floor((p.pos.x + 512) / 2) * 4096 + Math.floor((p.pos.z + 512) / 2), b = buckets.get(key);
        if (b) { b.n++; b.x += p.pos.x; b.z += p.pos.z; } else buckets.set(key, { id: o.id, n: 1, x: p.pos.x, z: p.pos.z, color: col });
      }
    }
    const dist = camera.position; const unit = THREE.MathUtils.clamp(dist.length() * .0042, .16, 1.0);
    for (const b of buckets.values()) {
      if (nf >= MAX) break; const x = b.x / b.n, z = b.z / b.n, r = unit * Math.sqrt(b.n) * (b.n > 1 ? .9 : 1);
      dummy.position.set(x, groundHeightAt(x, z) + .05, z); dummy.rotation.set(0, 0, 0); dummy.scale.set(r, 1, r); dummy.updateMatrix();
      far.disc.setMatrixAt(nf, dummy.matrix); far.ring.setMatrixAt(nf, dummy.matrix); far.disc.setColorAt(nf, tmpColor.copy(b.color).lerp(new THREE.Color('#ffffff'), .12));
      farIds.current[nf++] = b.id;
    }
    // near/mid contact shadows
    for (const r of rigs) if (r.id >= 0 && nb < MAX) { const p = livePose.get(r.id)!; dummy.position.copy(p.pos).y += .02; dummy.rotation.set(0, 0, 0); dummy.scale.set(.42, 1, .42); dummy.updateMatrix(); far.blob.setMatrixAt(nb++, dummy.matrix); }
    for (const m of mid) { m.mesh.count = nm; m.mesh.instanceMatrix.needsUpdate = true; if (m.mesh.instanceColor) m.mesh.instanceColor.needsUpdate = true; }
    far.disc.count = far.ring.count = nf; far.blob.count = nb;
    for (const m of [far.disc, far.ring, far.blob]) { m.instanceMatrix.needsUpdate = true; }
    if (far.disc.instanceColor) far.disc.instanceColor.needsUpdate = true;

    // 3b. profession-coloured ring at every citizen's feet, fading in at dusk (red pulse when injured)
    { const night = sky.night, mat = rings.material as THREE.MeshBasicMaterial; mat.opacity = Math.min(.95, night * 1.1); rings.visible = night > .02;
      if (rings.visible) { let nr = 0;
        for (const c of list) { const p = livePose.get(c.id); if (!c.alive || !p || nr >= MAX) continue;
          const d = camera.position.distanceTo(p.pos), r = Math.max(manifest.units.worldUnitsPerHuman * .62, d * .0075);
          dummy.position.set(p.pos.x, p.pos.y + .06, p.pos.z); dummy.rotation.set(0, 0, 0); dummy.scale.set(r, 1, r); dummy.updateMatrix(); rings.setMatrixAt(nr, dummy.matrix);
          if (c.wounded) rings.setColorAt(nr, tmpColor.set('#ff2a2a').multiplyScalar(.6 + .4 * Math.sin(performance.now() * .008))); else rings.setColorAt(nr, ringColors.get(c.role) ?? tmpColor.set('#ffffff')); nr++; }
        rings.count = nr; rings.instanceMatrix.needsUpdate = true; if (rings.instanceColor) rings.instanceColor.needsUpdate = true; } }
    // 4. selection ring + name tag
    const sp = selected !== null ? livePose.get(selected) : undefined;
    if (selRing.current) { selRing.current.visible = !!sp; if (sp) { selRing.current.position.set(sp.pos.x, sp.pos.y + .045, sp.pos.z); const s = Math.max(.3, camera.position.distanceTo(sp.pos) * .035); selRing.current.scale.set(s, 1, s); } }
    if (tag.current) { tag.current.visible = !!sp; if (sp) tag.current.position.set(sp.pos.x, sp.pos.y + manifest.units.worldUnitsPerHuman * 1.22 + Math.max(0, camera.position.distanceTo(sp.pos) * .02), sp.pos.z); tagInfo.current.id = selected ?? -1; }

    if (spot.current) {
      spot.current.visible = !!sp;
      if (sp) { const d = camera.position.distanceTo(sp.pos), k = THREE.MathUtils.clamp(d * .07, .55, 6), pulse = 1 + .06 * Math.sin(performance.now() * .004); spot.current.position.set(sp.pos.x, sp.pos.y, sp.pos.z); spot.current.scale.setScalar(k * pulse); }
    }
    // 5. trajectories layer
    if (trails) {
      const pos = trailGeo.attributes.position as THREE.BufferAttribute, col = trailGeo.attributes.color as THREE.BufferAttribute; let v = 0;
      for (const [id, p] of livePose) {
        const pts = p.trail.length ? [...p.trail, p.pos] : []; if (pts.length < 2) continue;
        const c = roleColor.get(store.citizens[id]?.role ?? '') ?? roleColor.get('default')!;
        for (let i = 0; i < pts.length - 1 && v + 2 <= MAX * TRAIL * 2; i++) {
          const fade = (i + 1) / pts.length;
          pos.setXYZ(v, pts[i].x, pts[i].y + .08, pts[i].z); col.setXYZ(v, c.r * fade, c.g * fade, c.b * fade); v++;
          pos.setXYZ(v, pts[i + 1].x, pts[i + 1].y + .08, pts[i + 1].z); col.setXYZ(v, c.r * (fade + .07), c.g * (fade + .07), c.b * (fade + .07)); v++;
        }
      }
      pos.needsUpdate = col.needsUpdate = true; trailGeo.setDrawRange(0, v);
    } else trailGeo.setDrawRange(0, 0);
  });

  const pick = (ids: React.RefObject<number[]>) => (e: { instanceId?: number; stopPropagation(): void }) => { e.stopPropagation(); if (wasDrag()) return; const id = e.instanceId !== undefined ? ids.current[e.instanceId] : undefined; if (id !== undefined) useWorldStore.getState().selectCitizen(id); };
  const midPick = pick(midIds), farPick = pick(farIds);

  return <>
    <primitive object={rings} />
    <primitive object={far.blob} /><primitive object={far.ring} /><primitive object={far.disc} onClick={farPick} />
    {mid.map((m, i) => <primitive key={i} object={m.mesh} onClick={midPick} />)}
    {rigs.map((r, i) => <primitive key={i} object={r.rig.root} visible={false} onClick={(e: { stopPropagation(): void }) => { e.stopPropagation(); if (wasDrag()) return; if (r.id >= 0) useWorldStore.getState().selectCitizen(r.id); }} />)}
    <mesh ref={selRing} visible={false} renderOrder={4}><ringGeometry args={[.5, .62, 40]} /><meshBasicMaterial color="#f7e7a8" transparent opacity={.95} depthWrite={false} polygonOffset polygonOffsetFactor={-4} side={THREE.DoubleSide} /></mesh>
    <group ref={spot} visible={false}>
      <mesh geometry={beam} scale={[1, 6, 1]} renderOrder={5}><meshBasicMaterial vertexColors transparent depthWrite={false} blending={THREE.AdditiveBlending} side={THREE.DoubleSide} toneMapped={false} /></mesh>
      <primitive object={spotTarget} /><spotLight target={spotTarget} position={[0, 5.5, 0]} angle={.28} penumbra={.9} intensity={26} distance={14} decay={1.6} color="#fff0c4" />
      <mesh position={[0, .05, 0]} rotation={[-Math.PI / 2, 0, 0]}><ringGeometry args={[.34, .72, 40]} /><meshBasicMaterial color="#ffe9a8" transparent opacity={.28} depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} /></mesh>
    </group>
    <group ref={tag} visible={false}><Html center zIndexRange={[20, 0]} style={{ pointerEvents: 'none' }}><SelectedTag /></Html></group>
    {trails && <lineSegments geometry={trailGeo} frustumCulled={false}><lineBasicMaterial vertexColors transparent opacity={.9} depthWrite={false} /></lineSegments>}
  </>;
}

function SelectedTag() {
  const id = useWorldStore(s => s.selectedCitizenId), c = useWorldStore(s => (s.selectedCitizenId !== null ? s.citizens[s.selectedCitizenId] : undefined));
  if (id === null || !c) return null;
  return <div className="citizen-tag"><b>{c.name || `Agent ${id}`}</b><span>{c.role}{c.action ? ` · ${c.action}` : ''}</span></div>;
}
