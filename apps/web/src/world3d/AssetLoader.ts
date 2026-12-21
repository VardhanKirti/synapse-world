import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';
import { slotMapsFor } from './proceduralTextures';

export interface Manifest {
  version: number;
  units: { worldUnitsPerHuman: number; buildingScale: number };
  decoders: { draco: string; meshopt: boolean };
  environment: { hdr: string | null; intensity: number };
  packs: {
    settlement: { url: string; buildings: string[]; props: string[]; vegetation: { pine: string; oak: string; bush: string; rocks: string[] } };
    humanoid: { url: string; outfits: Record<string, Outfit>; clips: Record<'idle' | 'walk' | 'work', string>; lod1: string; walkSpeedRef: number; roleProps: Record<string, string>; workActions: string[] };
  };
  palette: { skin: string[]; hair: string[]; tunic: Record<string, string>; trim: Record<string, string>; pants: string[] };
}

export interface Outfit { top: string; bottom: string; garments: string[]; outer?: string; hat?: string; accent?: string; skirtOk?: boolean }
export type ClipName = 'idle' | 'walk' | 'work';
export interface HumanRig {
  /** add this to the scene; already scaled to world units (humanoid is 1.0 tall in the file) */
  root: THREE.Group;
  mixer: THREE.AnimationMixer;
  actions: Record<ClipName, THREE.AnimationAction>;
  slots: Record<string, THREE.MeshStandardMaterial>;
  /** gender-keyed, hairstyle- and garment-keyed meshes for look switching */
  parts: { mesh: THREE.Object3D; gender: 'm' | 'f' | null; key: string }[];
  props: Record<string, THREE.Object3D>;
  current: ClipName;
  dispose(): void;
}
export interface InstancePart { geometry: THREE.BufferGeometry; material: THREE.Material; slot: string }

export interface Assets {
  manifest: Manifest;
  /** a static prefab (shared geometry/materials). Origin on the ground, authored at human scale. */
  prefab(name: string): THREE.Object3D;
  /** flatten a prefab into instanceable parts (one per material slot) */
  parts(name: string): InstancePart[];
  has(name: string): boolean;
  /** SkeletonUtils.clone of the rigged humanoid with its own materials + mixer */
  spawnHuman(): HumanRig;
  lod1Parts(): InstancePart[];
  clips: Record<ClipName, THREE.AnimationClip>;
}

const base = (path: string) => (import.meta.env.BASE_URL ?? '/') + path.replace(/^\//, '');
let cache: Promise<Assets> | null = null;

export function loadAssets(): Promise<Assets> {
  return (cache ??= build().catch(err => { cache = null; throw err; }));
}

async function build(): Promise<Assets> {
  const res = await fetch(base('assets/manifest.json'));
  if (!res.ok) throw new Error(`assets/manifest.json: HTTP ${res.status}`);
  const manifest: Manifest = await res.json();

  const loader = new GLTFLoader();
  const draco = new DRACOLoader().setDecoderPath(base(manifest.decoders.draco));
  loader.setDRACOLoader(draco);
  if (manifest.decoders.meshopt) loader.setMeshoptDecoder(MeshoptDecoder);
  const load = (url: string) => loader.loadAsync(base(url));
  const [kitGltf, humanGltf] = await Promise.all([load(manifest.packs.settlement.url), load(manifest.packs.humanoid.url)]);
  draco.dispose();

  // ---- settlement kit: index nodes by name & upgrade material slots with PBR detail ----------------
  const kit = new Map<string, THREE.Object3D>();
  kitGltf.scene.children.forEach(n => kit.set(n.name, n));
  const seen = new Set<THREE.Material>();
  const upgrade = (root: THREE.Object3D) => root.traverse(o => {
    const mesh = o as THREE.Mesh; if (!mesh.isMesh) return;
    mesh.castShadow = mesh.receiveShadow = true;
    const m = mesh.material as THREE.MeshStandardMaterial; if (seen.has(m)) return; seen.add(m);
    const maps = slotMapsFor(m.name);
    if (maps) { m.map = maps.map; m.normalMap = maps.normalMap; m.normalScale.set(.9, .9); m.needsUpdate = true; }
  });
  kit.forEach(upgrade);
  const prefabOf = (name: string) => { const n = kit.get(name); if (!n) throw new Error(`settlement kit has no node "${name}"`); return n; };

  // ---- humanoid -----------------------------------------------------------------------------------
  const hp = manifest.packs.humanoid;
  const figure = humanGltf.scene.getObjectByName('humanoid');
  const lod1 = humanGltf.scene.getObjectByName(hp.lod1);
  if (!figure || !lod1) throw new Error('humanoid.glb must contain nodes "humanoid" and "' + hp.lod1 + '"');
  const clips = {} as Record<ClipName, THREE.AnimationClip>;
  (Object.keys(hp.clips) as ClipName[]).forEach(k => {
    const c = humanGltf.animations.find(a => a.name === hp.clips[k]);
    if (!c) throw new Error(`humanoid.glb is missing clip "${hp.clips[k]}"`); clips[k] = c;
  });
  function toParts(root: THREE.Object3D): InstancePart[] {
    const out: InstancePart[] = [];
    root.updateWorldMatrix(true, true);
    root.traverse(o => { const m = o as THREE.Mesh; if (m.isMesh) out.push({ geometry: m.geometry, material: m.material as THREE.Material, slot: (m.material as THREE.Material).name }); });
    return out;
  }

  return {
    manifest, clips,
    has: n => kit.has(n),
    prefab: name => prefabOf(name).clone(true),
    parts: name => toParts(prefabOf(name)),
    lod1Parts: () => toParts(lod1),
    spawnHuman() {
      const model = SkeletonUtils.clone(figure) as THREE.Group;
      const slots: HumanRig['slots'] = {}, cloned = new Map<THREE.Material, THREE.MeshStandardMaterial>(), parts: HumanRig['parts'] = [];
      model.traverse(o => {
        const mesh = o as THREE.SkinnedMesh; if (!mesh.isMesh) return;
        mesh.castShadow = true; mesh.receiveShadow = false; mesh.frustumCulled = false;
        const src = mesh.material as THREE.MeshStandardMaterial;
        let mat = cloned.get(src); if (!mat) { mat = src.clone(); cloned.set(src, mat); slots[src.name] = mat; } mesh.material = mat;
        const g = /^([mf])_(.+)$/.exec(mesh.name);
        if (g) parts.push({ mesh, gender: g[1] as 'm' | 'f', key: g[2] });
      });
      const props: Record<string, THREE.Object3D> = {};
      Object.values(hp.roleProps).forEach(n => { const p = model.getObjectByName(n); if (p) { props[n] = p; p.visible = false; } });
      parts.forEach(p => { p.mesh.visible = false; });
      const root = new THREE.Group(); root.add(model); root.scale.setScalar(manifest.units.worldUnitsPerHuman);
      const mixer = new THREE.AnimationMixer(model);
      const actions = {} as Record<ClipName, THREE.AnimationAction>;
      (Object.keys(clips) as ClipName[]).forEach(k => { const a = mixer.clipAction(clips[k]); a.enabled = true; actions[k] = a; });
      actions.idle.play();
      return { root, mixer, actions, slots, parts, props, current: 'idle', dispose() { mixer.stopAllAction(); cloned.forEach(m => m.dispose()); } };
    },
  };
}

/** deterministic hash → [0,1) for per-citizen appearance */
export function hash01(id: number, salt = 0) { const v = Math.sin(id * 127.1 + salt * 311.7) * 43758.5453; return v - Math.floor(v); }

export type Gender = 'm' | 'f';
export const genderOf = (id: number): Gender => (hash01(id, 20) < .5 ? 'f' : 'm');
const HAIR_M = ['hair_short', 'hair_side'], HAIR_F = ['hair_long', 'hair_pony', 'hair_bun', 'hair_short'];
const ALWAYS = new Set(['skin', 'top', 'eyes_white', 'eyes_dark', 'lips', 'shoe']);

/** per-citizen look: gender, hairstyle, skin/hair palette, profession outfit, prop. Never emissive. */
export function applyAppearance(rig: HumanRig, assets: Assets, id: number, role: string) {
  const { palette, packs } = assets.manifest, pick = <T,>(a: T[], salt: number) => a[Math.floor(hash01(id, salt) * a.length) % a.length];
  const outfit = packs.humanoid.outfits[role] ?? packs.humanoid.outfits.default;
  const gender = genderOf(id), garments = new Set(outfit.garments);
  const skirt = gender === 'f' && !!outfit.skirtOk && hash01(id, 31) < .6;
  const hair = pick(gender === 'f' ? HAIR_F : HAIR_M, 5), hairHidden = garments.has('hood');
  const jitter = (hex: string, amt = .06) => new THREE.Color(hex).offsetHSL((hash01(id, 9) - .5) * .02, (hash01(id, 10) - .5) * .08, (hash01(id, 11) - .5) * amt);
  const set = (slot: string, c: THREE.Color | string) => rig.slots[slot]?.color.set(c as THREE.ColorRepresentation);
  set('skin', pick(palette.skin, 1)); set('hair', pick(palette.hair, 2));
  set('top', jitter(outfit.top)); set('bottom', jitter(outfit.bottom, .08)); set('outer', jitter(outfit.outer ?? outfit.top, .05));
  set('hat', outfit.hat ?? outfit.outer ?? outfit.top); set('accent', outfit.accent ?? '#8b1f2e'); set('shoe', pick(['#3a2c22', '#2a2522', '#5a3b28'], 6));
  set('lips', gender === 'f' ? '#b0504f' : '#b4766a'); set('eye_dark', pick(['#1c1714', '#2b3a2e', '#2a3140', '#3a2a1c'], 7));
  for (const p of rig.parts) {
    const k = p.key; let on = p.gender === gender;
    if (on && !ALWAYS.has(k)) {
      if (k === 'pants') on = !skirt; else if (k === 'skirt') on = skirt;
      else if (k.startsWith('hair_')) on = k === hair && !hairHidden && !garments.has('hat_chef');
      else if (k.startsWith('acc_')) on = garments.has(k.slice(4));
      else on = false;
    }
    p.mesh.visible = on;
  }
  const want = packs.humanoid.roleProps[role];
  Object.entries(rig.props).forEach(([name, obj]) => { obj.visible = name === want; });
}
