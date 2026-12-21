import { Canvas, useFrame } from '@react-three/fiber';
import { Bloom, EffectComposer, ToneMapping } from '@react-three/postprocessing';
import { ToneMappingMode, type BloomEffect } from 'postprocessing';
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { LabelProjection, ResourceMarkers, CivicHeatmap } from './SceneOverlays';
import { useWorldStore } from '../store';
import type { WorldStateDTO } from '../types';
import type { Assets } from './AssetLoader';
import { Environment, FOG_COLOR, Ocean, Sun } from './Atmosphere';
import { CameraRig3D, type CamHandle } from './CameraRig3D';
import { LayerNavigator, type Layer } from '../LayerNavigator';
import { NavPad } from './NavPad';
import { wasDrag } from './navigation';
import { CitizenLayer, ROLE_RING } from './CitizenLayer';
import { Landmarks } from './Landmarks';
import { Civic3D, PlaceChips, PlaceProjection } from './Civic3D';
import { planCivic } from './civic';
import { DayNight, sky } from './DayNight';
import { clockAt } from '../clock';
import { Minimap } from './Minimap';
import { Roads, Settlements3D, Vegetation } from './Settlements3D';
import { SEA, createHeightField, setActiveField, type HeightField } from './heightField';
import { createTerrainMaterial } from './terrainMaterial';
import { cycleCitizen, useViewStore, type CameraMode } from './viewStore';

const SEA_PAD = 18;

const Terrain = memo(function Terrain({ field }: { field: HeightField }) {
  const { material, dispose } = useMemo(createTerrainMaterial, []);
  useEffect(() => dispose, [dispose]);
  const geometry = useMemo(() => {
    const w = field.width + field.pad * 2, h = field.height + field.pad * 2, per = 3;
    const g = new THREE.PlaneGeometry(w, h, Math.round(w * per), Math.round(h * per)); g.rotateX(-Math.PI / 2);
    const pos = g.attributes.position, n = pos.count, colors = new Float32Array(n * 3), splatA = new Float32Array(n * 4), splatB = new Float32Array(n * 2), s = new Float32Array(6);
    for (let i = 0; i < n; i++) {
      const x = pos.getX(i), z = pos.getZ(i); pos.setY(i, field.heightAt(x, z));
      field.splatAt(x, z, s); splatA.set([s[0], s[1], s[2], s[3]], i * 4); splatB.set([s[4], s[5]], i * 2);
      const ao = field.occlusionAt(x, z) * (.94 + .1 * Math.sin(x * .41 + Math.cos(z * .33) * 2) * Math.cos(z * .37));
      colors[i * 3] = ao * 1.02; colors[i * 3 + 1] = ao; colors[i * 3 + 2] = ao * .97;
    }
    g.setAttribute('color', new THREE.BufferAttribute(colors, 3)); g.setAttribute('splatA', new THREE.BufferAttribute(splatA, 4)); g.setAttribute('splatB', new THREE.BufferAttribute(splatB, 2));
    g.computeVertexNormals(); return g;
  }, [field]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return <mesh geometry={geometry} material={material} receiveShadow castShadow onDoubleClick={(e) => { if (e.delta > 6 || wasDrag()) return; e.stopPropagation(); useViewStore.getState().focusAt(e.point.x, e.point.z); }} />;
});

function OceanLayer({ field }: { field: HeightField }) {
  const data = useMemo(() => {
    const w = field.width + field.pad * 2, h = field.height + field.pad * 2, res = 2, nx = w * res, nz = h * res, arr = new Float32Array(nx * nz);
    for (let j = 0; j < nz; j++) for (let i = 0; i < nx; i++) arr[j * nx + i] = field.heightAt(-w / 2 + (i + .5) / res, -h / 2 + (j + .5) / res);
    return { arr, origin: new THREE.Vector2(-w / 2, -h / 2), size: new THREE.Vector2(w, h) };
  }, [field]);
  return <Ocean heights={data.arr} origin={data.origin} size={data.size} sea={SEA} />;
}

const bar = (v: number, invert = false) => `${Math.max(0, Math.min(100, (invert ? 1000 - v : v) / 10))}%`;
/** Click-a-citizen information card with prev/next switching (also [ and ] keys). */
function CitizenCard() {
  const id = useWorldStore(s => s.selectedCitizenId), c = useWorldStore(s => (s.selectedCitizenId !== null ? s.citizens[s.selectedCitizenId] : undefined));
  const select = useWorldStore(s => s.selectCitizen);
  if (id === null || !c) return null;
  const rows: [string, number, boolean][] = [['Vitality', c.health, false], ['Energy', c.energy, false], ['Hunger', c.hunger, true], ['Thirst', c.thirst, true], ['Warmth', c.heat ?? 600, false], ['Stress', c.stress ?? 0, true], ['Standing', c.reputation ?? 500, false]];
  return <div className="citizen-card">
    <div className="cc-head"><button aria-label="Previous citizen" onClick={() => cycleCitizen(-1)}>‹</button>
      <div><b>{c.name || `Agent ${id}`}</b><small>#{String(id).padStart(3, '0')} · {c.role}</small></div>
      <button aria-label="Next citizen" onClick={() => cycleCitizen(1)}>›</button><button className="cc-x" aria-label="Clear selection" onClick={() => select(null)}>×</button></div>
    <div className="cc-act">{c.action ?? c.decision?.action ?? 'idle'}{c.decision?.purpose ? <span> · {c.decision.purpose}</span> : null}</div>
    {rows.map(([n, v, inv]) => <div key={n} className="cc-row"><span>{n}</span><i><u style={{ width: bar(v, inv) }} /></i></div>)}
    {c.wounded && <div className="cc-alert">Injured — needs the hospital{c.wound_until ? ` before ${clockAt(c.wound_until).label}` : ''}</div>}
    {c.jailed && <div className="cc-alert">In custody</div>}
    {c.thought && <div className="cc-thought">“{c.thought}”</div>}
    <div className="cc-foot">{c.credits} credits{c.decision?.reason ? ` · ${c.decision.reason}` : ''}</div>
  </div>;
}

function BloomDriver({ bloom }: { bloom: React.RefObject<BloomEffect | null> }) {
  useFrame(() => { if (bloom.current) bloom.current.intensity = .18 + .5 * sky.night; });
  return null;
}

function RoleLegend() {
  const tick = useWorldStore(s => s.tick), night = clockAt(tick).daylight < .5;
  return <div className="role-legend" style={{ opacity: night ? 1 : 0 }} aria-hidden={!night}>{Object.entries(ROLE_RING).map(([r, c]) => <span key={r} style={{ ['--rc' as string]: c }}><i />{r}</span>)}</div>;
}

function FrameStats({ onFps }: { onFps: (fps: number) => void }) {
  const acc = useRef({ t: 0, n: 0 });
  useFrame((state, dt) => { if (location.search.includes('debug')) (window as unknown as { __r3f: unknown }).__r3f = state; const a = acc.current; a.t += dt; a.n++; if (a.t > 1) { onFps(Math.round(a.n / a.t)); a.t = 0; a.n = 0; } });
  return null;
}

const MODES: [CameraMode, string, string][] = [['overview', 'Survey', '1'], ['follow', 'Follow', '2'], ['center', 'Inspect', '3']];

export function Asset3DScene({ assets, historical, visible = true }: { assets: Assets; historical?: WorldStateDTO; visible?: boolean }) {
  const liveMap = useWorldStore(s => s.map), liveSettlements = useWorldStore(s => s.settlements);
  const map = historical?.map ?? liveMap, settlements = historical?.settlements ?? liveSettlements;
  const mode = useViewStore(s => s.cameraMode), setMode = useViewStore(s => s.setCameraMode);
  const selected = useWorldStore(s => s.selectedCitizenId), livePlaces = useWorldStore(s => s.places), liveRoads = useWorldStore(s => s.roads);
  const places = historical?.places ?? livePlaces, roads = historical?.roads ?? liveRoads;
  const signature = useMemo(() => map ? JSON.stringify([map.width, map.height, map.terrain, settlements.map(s => [s.id, s.pos]), places.map(p => [p.id, p.pos, p.kind]), roads]) : '', [map, settlements, places, roads]);
  const built = useMemo(() => {
    if (!map) return null;
    const pads: { x: number; z: number; r: number }[] = settlements.map(s => ({ x: s.pos % map.width + .5 - map.width / 2, z: Math.floor(s.pos / map.width) + .5 - map.height / 2, r: 4.6 }));
    // Civic planning samples terrain for lamps and power lines. Register this
    // world's terrain before planning, including on a fresh mount.
    setActiveField(createHeightField(map, { pad: SEA_PAD, detail: .2, pads }));
    const civic = places.length ? planCivic(map, settlements, places, roads, assets.manifest.units.buildingScale) : null;
    if (civic) pads.push(...civic.pads);
    const f = createHeightField(map, { pad: SEA_PAD, detail: .2, pads }); setActiveField(f);
    return { field: f, plan: civic };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);
  const field = built?.field ?? null, plan = built?.plan ?? null;
  // React StrictMode replays effects during mounting. Clearing the singleton
  // during that replay made roads and buildings sample height zero while the
  // terrain itself kept its real elevations. Re-register on each setup.
  useLayoutEffect(() => { if (field) setActiveField(field); }, [field]);
  const [layer, setLayer] = useState<Layer>('terrain'), [fps, setFps] = useState(0);
  const [landmark, setLandmark] = useState('');
  useEffect(() => { setLayer('terrain'); setLandmark(''); }, [historical?.tick, signature]);
  const bloom = useRef<BloomEffect | null>(null), placeLabels = useRef(new Map<number, HTMLDivElement>()), controls = useRef<CamHandle | null>(null), labels = useRef(new Map<number, HTMLDivElement>()), host = useRef<HTMLDivElement>(null);
  if (!map || !field) return <div className="map-wrap scene-loading">Connecting to the civilization…</div>;
  const span = Math.max(map.width, map.height);

  const env = assets.manifest.environment;
  return <div className="world-explorer" ref={host}>
    <div className="map-wrap scene-3d scene-asset">
    <Canvas frameloop={visible ? 'always' : 'never'} shadows={{ type: THREE.PCFShadowMap }} camera={{ fov: 42, near: .05, far: 3000, position: [span * .6, span * .8, span * .8] }} dpr={[1, 1.75]} gl={{ antialias: true, alpha: false, powerPreference: 'high-performance', toneMapping: THREE.ACESFilmicToneMapping, toneMappingExposure: .95 }}>
      <fogExp2 attach="fog" args={[FOG_COLOR, .0030]} />
      <Environment hdr={env.hdr} intensity={env.intensity} />
      <DayNight envIntensity={env.intensity} />
      <Sun span={span} controls={controls} />
      <Terrain field={field} />
      <OceanLayer field={field} />
      {!plan && <Roads settlements={settlements} field={field} />}
      <Vegetation field={field} settlements={settlements} assets={assets} clear={plan?.clear} />
      {plan && <Civic3D plan={plan} assets={assets} />}
      <Settlements3D settlements={settlements} field={field} assets={assets} />
      <Landmarks field={field} settlements={settlements} assets={assets} clear={plan?.clear} />
      <CitizenLayer field={field} assets={assets} snapshot={historical?.citizens} trails={layer === 'paths'} />
      {layer === 'resources' && <ResourceMarkers map={map} field={field} />}
      {['wealth','crime','density','happiness'].includes(layer) && <CivicHeatmap field={field} layer={layer} historicalCitizens={historical?.citizens} historicalReports={historical?.reports}/>}
      <CameraRig3D span={span} controls={controls} visible={visible} />
      <LabelProjection field={field} settlements={settlements} labels={labels} />
      {plan && <PlaceProjection plan={plan} labels={placeLabels} />}
      <FrameStats onFps={setFps} />
      <BloomDriver bloom={bloom} />
      <EffectComposer multisampling={2}>
        <Bloom ref={bloom} luminanceThreshold={1.0} luminanceSmoothing={.3} intensity={.18} mipmapBlur radius={.55} />
        <ToneMapping mode={ToneMappingMode.ACES_FILMIC} />
      </EffectComposer>
    </Canvas>
    <div className="scene-vignette" aria-hidden="true" />
    <div className="scene-label-layer">{plan && landmark.startsWith('place:') &&
      <PlaceChips plan={plan} places={places.filter(p => landmark === 'place:' + p.id)} labels={placeLabels} />}
      {settlements.filter(s => landmark === 'settlement:' + s.id).map(s => <div key={s.id}
        ref={el => { if (el) labels.current.set(s.id, el); else labels.current.delete(s.id); }}
        className="settlement-label"><span className="settlement-label-dot" />{s.name}<small>SETTLEMENT</small></div>)}
    </div>
    <Minimap map={map} settlements={settlements} controls={controls} />
    </div>
    <aside className="explorer-rail" aria-label="World explorer">
    <LayerNavigator key={historical?.tick ?? 'live'} map={map} snapshot={historical} layer={layer}
      onLayer={next => { setLandmark(''); setLayer(next); }}/>
    <label className="landmark-picker">Find a place
      <select value={landmark} onChange={event => {
        const id = event.target.value;
        setLandmark(id);
        const place = settlements.find(s => id === 'settlement:' + s.id) ?? places.find(p => id === 'place:' + p.id);
        if (place) {
          const point = field.cellPosition(place.pos);
          const building = plan?.buildings.find(b => id === 'place:' + b.placeId);
          useViewStore.getState().focusAt(building?.x ?? point.x, building?.z ?? point.z);
          if (window.matchMedia('(max-width: 760px)').matches) host.current?.scrollIntoView({block: 'start'});
        }
      }}>
        <option value="">Select a location</option>
        <optgroup label="Settlements">{settlements.map(s => <option key={s.id} value={'settlement:' + s.id}>{s.name}</option>)}</optgroup>
        <optgroup label="Buildings">{places.map(p => <option key={p.id} value={'place:' + p.id}>{p.name}</option>)}</optgroup>
      </select>
    </label>
    <CitizenCard />
    <section className="explorer-section" aria-labelledby="camera-controls-title">
    <h3 id="camera-controls-title">Camera controls</h3>
    <div className="scene-camera" role="group" aria-label="Camera mode">
      {MODES.map(([id, label, key]) => <button key={id} className={mode === id ? 'active' : ''} onClick={() => setMode(id)} title={`${label} (${key})`}>{label}<kbd>{key}</kbd></button>)}
      <div className="cam-cycle"><button onClick={() => cycleCitizen(-1)} title="Previous citizen ( [ )">‹ Prev</button><button onClick={() => cycleCitizen(1)} title="Next citizen ( ] )">Next ›</button></div>
      <small>{mode === 'follow' ? (selected !== null ? 'Following selected citizen' : 'Following nearest citizen') : mode === 'center' ? 'Pick a citizen or tap the island chart' : 'Click a citizen to select'} · {fps} fps</small>
    </div>
    <NavPad />
    <button onClick={() => document.fullscreenElement ? void document.exitFullscreen() : void host.current?.requestFullscreen()}>Toggle fullscreen</button>
    </section>
    <section className="explorer-section" aria-labelledby="map-key-title">
    <h3 id="map-key-title">Map key</h3>
    <RoleLegend />
    <div className="map-legend scene-legend"><span><i style={{ background: '#6f8f4c' }} />Grassland</span><span><i style={{ background: '#3f6244' }} />Forest</span><span><i style={{ background: '#3d6f7d' }} />Water</span><span><i style={{ background: '#b3a15f' }} />Fertile</span><span><i style={{ background: '#8a8e8a' }} />Rock</span></div>
    </section>
    </aside>
  </div>;
}
