/**
 * Generates the two GLB packs the Asset3D renderer loads:
 *   public/assets/models/settlement_kit.glb  – villages + civic district (offices, bank, shops, power grid, cars)
 *   public/assets/models/humanoid.glb        – skinned rig, clips: idle / walk / work, role props, LOD1 mesh
 *
 * Authoring contract (matches what assets/manifest.json declares):
 *   - Y-up, metres, humanoid is exactly 1.0 unit tall, feet on y = 0
 *   - every part is named; materials are named "slots" (skin, tunic, hair, wall_plaster, roof_thatch ...)
 *     so the runtime can recolour / re-texture them per citizen or per biome
 *
 * These are procedurally authored placeholders so the pipeline is runnable offline with zero downloads.
 * Any CC0 pack (Kenney, Quaternius, KayKit …) can replace them: export to .glb with the same node /
 * material / clip names, optionally `gltf-transform optimize --compress draco|meshopt`, and point
 * the manifest at the file. The loader already handles Draco and Meshopt streams.
 *
 *   npm run assets:build
 */
import { mkdir, writeFile, copyFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

// --- minimal browser shims for GLTFExporter ------------------------------------------------
globalThis.FileReader = class {
  readAsArrayBuffer(blob) { blob.arrayBuffer().then(b => { this.result = b; this.onloadend?.(); }); }
  readAsDataURL(blob) { blob.arrayBuffer().then(b => { this.result = 'data:application/octet-stream;base64,' + Buffer.from(b).toString('base64'); this.onloadend?.(); }); }
};

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const outDir = join(root, 'public', 'assets', 'models');

// --- material slots -------------------------------------------------------------------------
const mats = {};
function mat(name, color, roughness = .9, metalness = 0, extra = {}) {
  return (mats[name] ??= new THREE.MeshStandardMaterial({ name, color: new THREE.Color(color), roughness, metalness, ...extra }));
}
const M = {
  plinth: () => mat('stone', '#8d8f88', .95), plaster: () => mat('wall_plaster', '#d6c7a6', .92), plaster2: () => mat('wall_plaster_b', '#c3b190', .92),
  timber: () => mat('timber', '#6f5640', .85), thatch: () => mat('roof_thatch', '#b59a5c', 1), tile: () => mat('roof_tile', '#9a5f48', .8),
  stoneDark: () => mat('stone_dark', '#555a58', .96), glass: () => mat('window_glass', '#2c3b43', .25, .1, { emissive: new THREE.Color('#7a5a2a'), emissiveIntensity: .35 }),
  door: () => mat('door', '#5b4331', .88), iron: () => mat('iron', '#33373a', .55, .8), hay: () => mat('hay', '#c9ad5e', 1), cloth1: () => mat('cloth_a', '#b2493c', .95),
  cloth2: () => mat('cloth_b', '#e4d9bd', .95), bark: () => mat('bark', '#5d4733', .95), pine: () => mat('leaf_pine', '#3f6a4a', .9), oak: () => mat('leaf_oak', '#5f8a44', .9),
  rock: () => mat('rock', '#6c706a', .96), water: () => mat('water_well', '#1f4b55', .15, .1),
  skin: () => mat('skin', '#c99a78', .62), tunic: () => mat('tunic', '#8d7a5a', .88), pants: () => mat('pants', '#4b4338', .9), hair: () => mat('hair', '#3a2a1e', .8),
  trim: () => mat('trim', '#c9b27a', .7), boot: () => mat('boot', '#3a2c22', .85),
};

// --- geometry helpers -------------------------------------------------------------------------
const box = (w, h, d, x, y, z, m, ry = 0) => { const g = new THREE.BoxGeometry(w, h, d); if (ry) g.rotateY(ry); g.translate(x, y, z); return [g, m]; };
const cyl = (rt, rb, h, x, y, z, m, seg = 12) => { const g = new THREE.CylinderGeometry(rt, rb, h, seg); g.translate(x, y, z); return [g, m]; };
function gable(w, d, rise, overhang, y, m, lift = .0) {
  const s = new THREE.Shape(); const hw = w / 2 + overhang;
  s.moveTo(-hw, 0); s.lineTo(hw, 0); s.lineTo(0, rise); s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: d + overhang * 2, bevelEnabled: false });
  g.translate(0, y + lift, -(d / 2 + overhang)); return [g, m];
}
function build(name, parts) {
  const group = new THREE.Group(); group.name = name;
  for (const [g, m] of parts) { const mesh = new THREE.Mesh(g, m()); mesh.name = `${name}_${m().name}`; group.add(mesh); }
  return group;
}
/** merge all parts sharing a material into one mesh each → few draw calls per prefab */
function buildMerged(name, parts) {
  const byMat = new Map();
  for (const [g, m] of parts) { const k = m().name; (byMat.get(k) ?? byMat.set(k, { m: m(), gs: [] }).get(k)).gs.push(g.index ? g.toNonIndexed() : g); }
  const group = new THREE.Group(); group.name = name;
  for (const [k, { m, gs }] of byMat) {
    for (const g of gs) { if (!g.attributes.uv) g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(g.attributes.position.count * 2), 2)); }
    const mesh = new THREE.Mesh(mergeGeometries(gs), m); mesh.name = `${name}_${k}`; group.add(mesh);
  }
  return group;
}
const door = (x, z, ry = 0, h = 1.2) => [
  box(.62, h, .06, 0, h / 2 + .3, 0, M.door), box(.76, .08, .1, 0, h + .34, 0, M.timber), box(.08, h + .1, .1, -.36, (h + .1) / 2 + .27, 0, M.timber), box(.08, h + .1, .1, .36, (h + .1) / 2 + .27, 0, M.timber),
].map(([g, m]) => { g.rotateY(ry); g.translate(x, 0, z); return [g, m]; });
const windowAt = (x, y, z, ry = 0) => [
  box(.44, .4, .05, 0, 0, 0, M.glass), box(.54, .06, .09, 0, .23, 0, M.timber), box(.54, .06, .09, 0, -.23, 0, M.timber), box(.06, .5, .09, 0, 0, 0, M.timber),
].map(([g, m]) => { g.rotateY(ry); g.translate(x, y, z); return [g, m]; });
function halfTimber(w, d, y0, h) {
  const p = [];
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) p.push(box(.12, h, .12, sx * w / 2, y0 + h / 2, sz * d / 2, M.timber));
  p.push(box(w + .1, .1, d + .1, 0, y0 + h * .55, 0, M.timber));
  return p;
}

// --- buildings (authored at human scale: door ≈ 1.2 for a 1.0 human) -------------------------------
const kit = [];
function house(name, { w = 2.4, d = 2.0, h = 1.5, roof = M.thatch, wall = M.plaster, rise = 1.0, chimney = true, wing = false }) {
  const parts = [box(w + .3, .55, d + .3, 0, -.02, 0, M.plinth), box(w, h, d, 0, .25 + h / 2, 0, wall), ...halfTimber(w, d, .25, h), gable(w, d, rise, .22, .25 + h, roof)];
  parts.push(...door(.0, d / 2 + .02), ...windowAt(-w * .32, .25 + h * .62, d / 2 + .02), ...windowAt(w * .32, .25 + h * .62, d / 2 + .02), ...windowAt(w / 2 + .02, .25 + h * .62, 0, Math.PI / 2));
  if (chimney) parts.push(box(.34, 1.0, .34, -w * .32, .25 + h + rise * .6, -d * .22, M.stoneDark));
  if (wing) { parts.push(box(1.2, h * .8, d * .6, w / 2 + .55, .25 + h * .4, -d * .1, wall), gable(1.2 * 1.0, d * .6, rise * .55, .15, .25 + h * .8, roof)); }
  kit.push(buildMerged(name, parts));
}
house('house_a', {});
house('house_b', { w: 2.8, d: 2.2, h: 1.6, roof: M.tile, wall: M.plaster2, rise: 1.05, wing: true });
house('longhouse', { w: 4.4, d: 2.0, h: 1.45, roof: M.tile, wall: M.plaster, rise: .95 });
kit.push(buildMerged('workshop', [
  box(3.0, .4, 2.4, 0, -.1, 0, M.plinth), box(2.9, 1.5, .14, 0, 1.0, -1.1, M.plaster2), box(.14, 1.5, 2.2, -1.4, 1.0, 0, M.plaster2),
  box(.14, 1.5, 2.2, 1.4, 1.0, 0, M.plaster2), ...halfTimber(2.9, 2.2, .25, 1.55),
  [(() => { const g = new THREE.BoxGeometry(3.3, .12, 2.9); g.rotateX(-.28); g.translate(0, 2.1, .1); return g; })(), M.tile],
  box(1.4, .7, .6, .2, .55, .1, M.timber), box(.34, .5, .3, -.8, .45, .5, M.iron), box(.5, 1.6, .5, 1.0, 1.0, -.85, M.stoneDark), box(.3, .3, .3, -.6, .45, -.5, M.timber),
]));
kit.push(buildMerged('granary', [
  ...[-1, 1].flatMap(sx => [-1, 1].map(sz => cyl(.1, .12, .8, sx * .9, .2, sz * .75, M.timber, 8))),
  box(2.2, 1.3, 1.9, 0, 1.25, 0, M.timber), box(2.3, .1, 2.0, 0, .62, 0, M.timber), gable(2.2, 1.9, .95, .25, 1.9, M.thatch),
  box(.5, .8, .06, 0, 1.0, .97, M.door), box(.08, 1.2, .08, -.2, .3, 1.2, M.timber), box(.08, 1.2, .08, .2, .3, 1.2, M.timber),
]));
kit.push(buildMerged('well', [
  cyl(.62, .66, .7, 0, .1, 0, M.plinth, 16), cyl(.48, .48, .72, 0, .12, 0, M.water, 16), box(.1, 1.5, .1, -.55, 1.0, 0, M.timber), box(.1, 1.5, .1, .55, 1.0, 0, M.timber),
  box(1.3, .08, .1, 0, 1.55, 0, M.timber), gable(.9, 1.0, .45, .15, 1.6, M.thatch), cyl(.2, .17, .24, .0, .62, 0, M.timber, 10),
]));
kit.push(buildMerged('market_stall', [
  ...[-1, 1].flatMap(sx => [-1, 1].map(sz => box(.09, 1.5, .09, sx * .9, .75, sz * .55, M.timber))), box(1.9, .55, .7, 0, .45, .18, M.timber), box(2.1, .06, 1.3, 0, 1.52, 0, M.timber),
  ...[0, 1, 2, 3, 4, 5].map(i => box(.35, .04, 1.4, -.88 + i * .35, 1.55 + (i % 2) * .005, -.02, i % 2 ? M.cloth2 : M.cloth1)),
  box(.4, .22, .4, -.5, .86, .1, M.hay), box(.4, .22, .4, .1, .86, .2, M.hay), box(.45, .3, .4, .6, .9, .2, M.timber), box(.5, .4, .5, 1.2, .2, .8, M.timber),
]));
kit.push(buildMerged('watchtower', [
  box(1.5, .5, 1.5, 0, -.05, 0, M.plinth), ...[-1, 1].flatMap(sx => [-1, 1].map(sz => box(.14, 3.4, .14, sx * .55, 1.9, sz * .55, M.timber))),
  box(1.35, .12, 1.35, 0, 2.2, 0, M.timber), box(1.5, .1, 1.5, 0, 3.55, 0, M.timber), ...[-1, 1].flatMap(s => [box(1.5, .5, .06, 0, 3.85, s * .72, M.timber), box(.06, .5, 1.5, s * .72, 3.85, 0, M.timber)]),
  gable(1.2, 1.5, .8, .3, 4.3, M.tile), ...[-.3, .3].map(x => box(.06, 3.0, .06, x, 1.7, .56, M.timber)),
]));
// props & vegetation
kit.push(buildMerged('fence_segment', [box(.1, .7, .1, -.55, .35, 0, M.timber), box(.1, .7, .1, .55, .35, 0, M.timber), box(1.2, .08, .06, 0, .5, 0, M.timber), box(1.2, .08, .06, 0, .28, 0, M.timber)]));
kit.push(buildMerged('crate_stack', [box(.5, .5, .5, 0, .25, 0, M.timber), box(.45, .45, .45, .55, .225, .1, M.timber, .3), box(.42, .42, .42, .1, .71, .0, M.timber, .5)]));
kit.push(buildMerged('barrel', [cyl(.26, .22, .7, 0, .35, 0, M.timber, 12), cyl(.275, .275, .05, 0, .2, 0, M.iron, 12), cyl(.275, .275, .05, 0, .5, 0, M.iron, 12)]));
kit.push(buildMerged('haystack', [cyl(.0, .7, 1.0, 0, .5, 0, M.hay, 10), cyl(.7, .75, .25, 0, .12, 0, M.hay, 10)]));
kit.push(buildMerged('cart', [box(1.2, .12, .7, 0, .5, 0, M.timber), box(1.2, .3, .06, 0, .68, .32, M.timber), box(1.2, .3, .06, 0, .68, -.32, M.timber), box(.8, .06, .06, -1.0, .45, 0, M.timber),
  ...[-1, 1].map(s => { const g = new THREE.CylinderGeometry(.32, .32, .07, 14); g.rotateX(Math.PI / 2); g.translate(0, .32, s * .42); return [g, M.timber]; })]));
function tree(name, kind, seed) {
  const r = (i) => { const v = Math.sin((i + 1) * 127.1 + seed * 311.7) * 43758.5453; return v - Math.floor(v); };
  const parts = [];
  if (kind === 'pine') {
    parts.push(cyl(.06, .1, .8, 0, .4, 0, M.bark, 7));
    for (let i = 0; i < 5; i++) { const rad = .62 - i * .1, g = new THREE.ConeGeometry(rad, .75, 9); g.rotateY(r(i) * 3); g.translate(0, .65 + i * .42, 0); parts.push([g, M.pine]); }
  } else {
    parts.push(cyl(.09, .15, 1.0, 0, .5, 0, M.bark, 7));
    for (let i = 0; i < 6; i++) { const g = new THREE.IcosahedronGeometry(.42 + r(i) * .22, 1); const a = i * 1.05; g.translate(Math.cos(a) * .38 * (i ? 1 : 0), 1.35 + (i % 3) * .22 + (i ? 0 : .2), Math.sin(a) * .38 * (i ? 1 : 0)); parts.push([g, M.oak]); }
  }
  kit.push(buildMerged(name, parts));
}
tree('tree_pine', 'pine', 1); tree('tree_oak', 'oak', 2);
kit.push(buildMerged('rock_a', [(() => { const g = new THREE.DodecahedronGeometry(.6, 1); const p = g.attributes.position; for (let i = 0; i < p.count; i++) { const k = 1 + .16 * Math.sin(i * 12.9898 + p.getX(i) * 7); p.setXYZ(i, p.getX(i) * k, p.getY(i) * k * .75, p.getZ(i) * k); } g.translate(0, .25, 0); g.computeVertexNormals(); return [g, M.rock]; })()]));
kit.push(buildMerged('rock_b', [(() => { const g = new THREE.DodecahedronGeometry(.45, 1); const p = g.attributes.position; for (let i = 0; i < p.count; i++) { const k = 1 + .2 * Math.sin(i * 78.233 + p.getZ(i) * 5); p.setXYZ(i, p.getX(i) * k * 1.3, p.getY(i) * k * .6, p.getZ(i) * k); } g.translate(0, .15, 0); g.computeVertexNormals(); return [g, M.stoneDark]; })()]));
kit.push(buildMerged('bush', [(() => { const g = new THREE.IcosahedronGeometry(.32, 1); g.scale(1.2, .8, 1); g.translate(0, .24, 0); return [g, M.oak]; })(), (() => { const g = new THREE.IcosahedronGeometry(.24, 1); g.translate(.3, .2, .1); return [g, M.oak]; })()]));


// --- landmarks (world expansion) -----------------------------------------------------------------
kit.push(buildMerged('windmill', [
  box(2.2, .5, 2.2, 0, -.02, 0, M.plinth),
  (() => { const g = new THREE.CylinderGeometry(.7, 1.0, 2.6, 12); g.translate(0, 1.5, 0); return [g, M.plaster]; })(),
  (() => { const g = new THREE.ConeGeometry(.95, .9, 12); g.translate(0, 3.25, 0); return [g, M.thatch]; })(),
  ...door(0, .98, 0, 1.1), ...windowAt(0, 2.2, .78), box(.18, .18, .5, 0, 2.95, .8, M.timber),
]));
{ // blades are their own node so the runtime can spin them around the hub (local +Z axis)
  const blades = [];
  for (let i = 0; i < 4; i++) { const a = i * Math.PI / 2; const arm = new THREE.BoxGeometry(.09, 2.4, .05); arm.translate(0, 1.25, 0); arm.rotateZ(a); blades.push([arm, M.timber]); const sail = new THREE.BoxGeometry(.5, 1.6, .03); sail.translate(.3, 1.55, .02); sail.rotateZ(a); blades.push([sail, M.cloth2]); }
  blades.push(cyl(.14, .14, .3, 0, 0, 0, M.iron, 8).map((x, k) => k === 0 ? x.rotateX(Math.PI / 2) : x));
  kit.push(buildMerged('windmill_blades', blades));
}
kit.push(buildMerged('lighthouse', [
  cyl(1.0, 1.2, .6, 0, .1, 0, M.plinth, 16), (() => { const g = new THREE.CylinderGeometry(.5, .8, 4.2, 16); g.translate(0, 2.6, 0); return [g, M.cloth2]; })(),
  (() => { const g = new THREE.CylinderGeometry(.56, .62, .5, 16); g.translate(0, 3.0, 0); return [g, M.cloth1]; })(), cyl(.7, .7, .1, 0, 4.75, 0, M.iron, 16),
  (() => { const g = new THREE.CylinderGeometry(.38, .38, .7, 12); g.translate(0, 5.15, 0); return [g, M.glass]; })(), (() => { const g = new THREE.ConeGeometry(.55, .55, 12); g.translate(0, 5.75, 0); return [g, M.tile]; })(), ...door(0, .62, 0, .9),
]));
kit.push(buildMerged('standing_stones', [
  ...Array.from({ length: 7 }, (_, i) => { const a = i / 7 * Math.PI * 2, h = 1.2 + (i % 3) * .35; return box(.4, h, .24, Math.cos(a) * 1.5, h / 2, Math.sin(a) * 1.5, M.stoneDark, -a + Math.PI / 2); }),
  box(.9, .3, .9, 0, .15, 0, M.rock),
]));
kit.push(buildMerged('rowboat', [
  (() => { const g = new THREE.CapsuleGeometry(.32, 1.0, 4, 10); g.rotateZ(Math.PI / 2); g.scale(1, .55, 1); g.translate(0, .08, 0); return [g, M.timber]; })(),
  box(.08, .08, .7, .25, .22, 0, M.bark), box(.08, .08, .7, -.25, .22, 0, M.bark), box(.05, 1.3, .05, -.1, .9, 0, M.timber), box(.04, .9, .6, -.1, 1.0, 0, M.cloth2),
]));
kit.push(buildMerged('flower_patch', [0, 1, 2, 3, 4, 5, 6, 7, 8].map(i => { const g = new THREE.IcosahedronGeometry(.07, 0); g.translate(Math.cos(i * 2.4) * (.1 + i * .035), .1 + (i % 3) * .03, Math.sin(i * 2.4) * (.1 + i * .035)); return [g, [M.cloth1, M.hay, M.cloth2][i % 3]]; })));

// --- civic district kit (new) ---------------------------------------------------------------------
Object.assign(M, {
  concrete: () => mat('concrete', '#b9b7b0', .9), concreteDark: () => mat('concrete_dark', '#7c7e80', .9), brick: () => mat('brick', '#9c5b47', .92), brickPale: () => mat('brick_pale', '#c8a98a', .92),
  glassBlue: () => mat('glass_blue', '#4f7f98', .12, .35, { emissive: new THREE.Color('#2a5068'), emissiveIntensity: .25 }), glassWarm: () => mat('glass_shop', '#e9c98a', .2, .1, { emissive: new THREE.Color('#ffb84a'), emissiveIntensity: .55 }),
  steel: () => mat('steel', '#9aa2a8', .4, .85), copper: () => mat('copper', '#4f9a88', .6, .4), carPaint: () => mat('car_paint', '#b3392f', .35, .5), carGlass: () => mat('car_glass', '#1d2a33', .1, .3), tyre: () => mat('tyre', '#1b1c1e', .95),
  awningA: () => mat('awning_a', '#c24a3a', .9), awningB: () => mat('awning_b', '#3f7d6e', .9), awningC: () => mat('awning_c', '#2f4f86', .9), gold: () => mat('gold_trim', '#d3a94a', .35, .7), panel: () => mat('solar_panel', '#223a5e', .25, .6),
  white: () => mat('signage_white', '#f3efe4', .8), lampGlow: () => mat('lamp_glow', '#fff2c8', .3, 0, { emissive: new THREE.Color('#ffe7a0'), emissiveIntensity: 1.2 }), chimneyRed: () => mat('hazard_red', '#b8322c', .7), asphalt: () => mat('asphalt', '#3a3c3f', .96),
  roofFlat: () => mat('roof_flat', '#6b6d6f', .95), pillar: () => mat('marble', '#e4e0d4', .6),
});
const windowGrid = (w, h, y0, z, cols, rows, mk = M.glassBlue, ry = 0, x0 = 0) => {
  const out = [];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) out.push(box(w / cols * .72, h / rows * .6, .05, x0 + (c - (cols - 1) / 2) * (w / cols), y0 + (r + .5) * (h / rows), z, mk, ry));
  return out;
};
const faces = (w, d, h, y0, cols, rows, mk = M.glassBlue) => [
  ...windowGrid(w * .9, h, y0, d / 2 + .03, cols, rows, mk), ...windowGrid(w * .9, h, y0, -d / 2 - .03, cols, rows, mk),
  ...windowGrid(d * .9, h, y0, w / 2 + .03, Math.max(2, cols - 1), rows, mk, Math.PI / 2), ...windowGrid(d * .9, h, y0, -w / 2 - .03, Math.max(2, cols - 1), rows, mk, Math.PI / 2),
];
const awning = (w, x, y, z, m) => { const g = new THREE.BoxGeometry(w, .06, .7); g.rotateX(.35); g.translate(x, y, z + .3); return [g, m]; };
const shopDoor = (x, z, m = M.door) => [box(.7, 1.15, .06, x, .85, z, m), box(.85, .08, .1, x, 1.46, z, M.timber)];

kit.push(buildMerged('office_tower', [
  box(3.8, .35, 3.8, 0, -.1, 0, M.concreteDark), box(3.0, 8.6, 3.0, 0, 4.5, 0, M.concrete), box(3.2, .25, 3.2, 0, 8.9, 0, M.concreteDark), box(1.2, .5, 1.2, .3, 9.2, -.2, M.roofFlat),
  ...faces(3.0, 3.0, 7.4, 1.3, 4, 8), box(1.2, 1.2, .08, 0, .85, 1.55, M.glassBlue), box(1.6, .1, .8, 0, 1.55, 1.8, M.steel), box(.08, .08, .9, 1.2, 1.55, 1.4, M.steel),
  box(.1, 1.2, .1, -1.0, 9.8, .6, M.steel), box(.06, .9, .06, -1.0, 10.6, .6, M.chimneyRed),
]));
kit.push(buildMerged('office_low', [
  box(5.0, .3, 3.6, 0, -.12, 0, M.concreteDark), box(4.6, 3.1, 3.2, 0, 1.5, 0, M.brickPale), box(4.8, .18, 3.4, 0, 3.15, 0, M.concreteDark),
  ...faces(4.4, 3.2, 2.6, .4, 5, 3, M.glassBlue), box(1.1, 1.3, .08, 0, .95, 1.62, M.glassBlue), box(1.5, .1, .8, 0, 1.7, 1.9, M.steel),
]));
kit.push(buildMerged('bank', [
  box(4.4, .4, 3.4, 0, -.1, 0, M.concreteDark), box(4.0, 2.3, 3.0, 0, 1.3, 0, M.brickPale), box(4.4, .14, 3.6, 0, 2.5, 0, M.pillar), gable(4.0, 3.0, 1.0, .35, 2.55, M.roofFlat),
  ...[-1.5, -.75, 0, .75, 1.5].map(x => cyl(.14, .14, 2.1, x, 1.25, 1.75, M.pillar, 10)), box(4.2, .18, .5, 0, 2.38, 1.78, M.pillar),
  box(.9, 1.35, .08, 0, .9, 1.52, M.door), box(.2, .2, .1, .0, 2.2, 1.55, M.gold), box(.28, .28, .08, -1.9, 1.55, 1.52, M.gold),
  ...[-1.5, 1.5].map(x => box(.55, .8, .06, x, 1.4, 1.52, M.glassWarm)),
]));
kit.push(buildMerged('shop', [
  box(3.2, .3, 2.6, 0, -.12, 0, M.plinth), box(3.0, 1.75, 2.4, 0, 1.0, 0, M.plaster2), ...halfTimber(3.0, 2.4, .25, 1.8), gable(3.0, 2.4, .85, .25, 2.05, M.tile),
  box(1.55, .85, .06, -.55, .95, 1.22, M.glassWarm), ...shopDoor(.85, 1.22), awning(3.0, 0, 1.55, 1.2, M.awningA), awning(3.0, 0, 1.55, 1.2, M.awningA).map((x, i) => i ? x : x),
  box(1.4, .28, .06, -.3, 1.85, 1.27, M.white), box(.6, .2, .5, -1.2, .45, 1.55, M.timber), box(.5, .5, .5, 1.1, .25, 1.75, M.timber),
  box(.4, .9, .06, 1.52, 1.1, 0, M.timber), ...windowAt(1.52, 1.2, -.2, Math.PI / 2),
]));
kit.push(buildMerged('restaurant', [
  box(4.0, .3, 3.0, 0, -.12, 0, M.plinth), box(3.7, 1.8, 2.7, 0, 1.0, 0, M.brick), ...halfTimber(3.7, 2.7, .25, 1.85), gable(3.7, 2.7, .9, .3, 2.1, M.tile), box(.5, 1.4, .5, 1.3, 2.9, -.7, M.stoneDark),
  box(1.9, .9, .06, -.7, 1.0, 1.37, M.glassWarm), ...shopDoor(1.0, 1.37), awning(3.7, 0, 1.6, 1.35, M.awningB), box(1.6, .3, .06, -.5, 2.0, 1.42, M.white),
  ...[-1.4, -.2, 1.0].flatMap(x => [cyl(.28, .28, .04, x, .62, 2.2, M.white, 10), cyl(.03, .03, .6, x, .3, 2.2, M.timber, 6), cyl(.015, .015, .85, x, 1.05, 2.2, M.timber, 6), cyl(.55, .55, .05, x, 1.55, 2.2, M.awningB, 10)]),
]));
kit.push(buildMerged('school', [
  box(5.2, .3, 3.2, 0, -.12, 0, M.plinth), box(4.8, 2.2, 2.8, 0, 1.2, 0, M.plaster), gable(4.8, 2.8, 1.1, .3, 2.3, M.tile), box(1.2, 1.9, 1.2, 0, 2.6, 1.0, M.plaster2), gable(1.2, 1.2, .7, .15, 3.55, M.tile),
  box(.18, .2, .06, 0, 3.0, 1.62, M.gold), cyl(.28, .28, .06, 0, 3.0, 1.66, M.white, 14), ...windowGrid(4.2, 1.2, .8, 1.43, 5, 1, M.glassWarm), box(.85, 1.35, .08, 0, .9, 1.43, M.door),
  box(.08, 1.4, .08, -2.9, .7, 1.7, M.timber), box(.55, .35, .04, -2.62, 1.2, 1.7, M.awningC), box(.6, .1, .6, 2.9, .05, 1.4, M.concrete),
]));
kit.push(buildMerged('courthouse', [
  box(4.8, .4, 3.8, 0, -.1, 0, M.concreteDark), box(4.4, 2.6, 3.4, 0, 1.4, 0, M.pillar), box(4.8, .16, 3.8, 0, 2.8, 0, M.pillar), gable(4.4, 3.4, 1.2, .4, 2.85, M.copper),
  ...[-1.7, -.85, 0, .85, 1.7].map(x => cyl(.15, .15, 2.4, x, 1.4, 1.95, M.pillar, 10)), box(4.6, .2, .6, 0, 2.65, 1.95, M.pillar), box(1.0, 1.5, .08, 0, 1.0, 1.72, M.door),
  box(.08, .6, .08, 0, 3.75, 1.9, M.gold), box(.7, .05, .05, 0, 4.02, 1.9, M.gold), box(.1, .22, .06, -.3, 3.88, 1.9, M.gold), box(.1, .22, .06, .3, 3.88, 1.9, M.gold),
  ...[0, 1, 2, 3].map(i => box(4.6 - i * .3, .12, .5 + i * .0, 0, -.1 + i * .02, 2.0 + (3 - i) * .22, M.concrete)),
]));
kit.push(buildMerged('substation', [
  box(3.2, .12, 3.0, 0, 0, 0, M.concreteDark), box(1.3, 1.4, 1.1, -.8, .75, -.5, M.concrete), box(1.4, .14, 1.2, -.8, 1.5, -.5, M.roofFlat),
  ...[0, 1, 2].flatMap(i => [cyl(.12, .14, .9, .35 + i * .45, .65, .4, M.steel, 8), cyl(.17, .17, .1, .35 + i * .45, 1.15, .4, M.concreteDark, 8), cyl(.17, .17, .1, .35 + i * .45, .9, .4, M.concreteDark, 8)]),
  box(.1, 2.2, .1, 1.35, 1.1, -.9, M.steel), box(.1, 2.2, .1, 1.35, 1.1, .1, M.steel), box(.06, .06, 1.2, 1.35, 2.2, -.4, M.steel), box(.06, .06, 1.2, 1.35, 1.9, -.4, M.steel),
  box(.5, .6, .4, -1.2, .4, .8, M.chimneyRed), ...[-1.55, 1.55].flatMap(x => [box(.06, .9, .06, x, .55, 1.45, M.steel), box(.06, .9, .06, x, .55, -1.45, M.steel)]), box(3.1, .05, .05, 0, .95, 1.45, M.steel),
]));
kit.push(buildMerged('pylon', [ // lattice transmission tower
  ...[-1, 1].flatMap(sx => [-1, 1].map(sz => { const g = new THREE.BoxGeometry(.07, 4.9, .07); g.rotateZ(-sx * .09); g.rotateX(sz * .09); g.translate(sx * .38, 2.4, sz * .38); return [g, M.steel]; })),
  ...[0, 1, 2, 3, 4].flatMap(i => { const y = .7 + i * .8, w = .76 - i * .13; return [box(w, .04, .04, 0, y, w / 2, M.steel), box(w, .04, .04, 0, y, -w / 2, M.steel), box(.04, .04, w, w / 2, y, 0, M.steel), box(.04, .04, w, -w / 2, y, 0, M.steel)]; }),
  box(2.6, .07, .07, 0, 4.4, 0, M.steel), box(1.9, .07, .07, 0, 3.7, 0, M.steel), ...[-1.25, 1.25, -.9, .9].flatMap(x => [cyl(.04, .04, .22, x, x > 1 || x < -1 ? 4.28 : 3.58, 0, M.concreteDark, 6)]),
  box(.07, .6, .07, 0, 5.1, 0, M.steel), cyl(.03, .03, .2, 0, 5.5, 0, M.chimneyRed, 6),
]));
kit.push(buildMerged('solar_array', [
  ...[0, 1, 2].flatMap(r => [0, 1, 2].map(c => { const g = new THREE.BoxGeometry(.9, .04, .6); g.rotateX(-.6); g.translate(-1 + c * 1.0, .5, -.9 + r * .9); return [g, M.panel]; })),
  ...[0, 1, 2].flatMap(r => [-1, 0, 1].map(c => box(.05, .45, .05, c * 1.0, .24, -.9 + r * .9 - .1, M.steel))),
]));
Object.assign(M, {
  crossRed: () => mat('cross_red', '#d33a34', .6, 0, { emissive: new THREE.Color('#ff3b30'), emissiveIntensity: .5 }),
  policeBlue: () => mat('police_blue', '#27406b', .7), beacon: () => mat('beacon_blue', '#4aa3ff', .3, 0, { emissive: new THREE.Color('#2f8dff'), emissiveIntensity: 1.4 }),
  hospitalWall: () => mat('hospital_wall', '#e9ece9', .85),
});
kit.push(buildMerged('hospital', [
  box(6.0, .3, 4.0, 0, -.12, 0, M.concreteDark), box(5.6, 2.9, 3.4, 0, 1.4, 0, M.hospitalWall), box(5.8, .16, 3.6, 0, 2.95, 0, M.roofFlat),
  box(2.0, 3.8, 2.4, -1.6, 1.9, -.2, M.hospitalWall), box(2.2, .16, 2.6, -1.6, 3.85, -.2, M.roofFlat),
  ...windowGrid(5.0, 2.4, .8, 1.73, 6, 2, M.glassBlue), ...windowGrid(5.0, 2.4, .8, -1.73, 6, 2, M.glassBlue),
  box(1.6, 1.3, .08, 1.2, .95, 1.74, M.glassWarm), box(2.2, .1, 1.0, 1.2, 1.75, 2.1, M.steel), box(.1, 1.7, .1, .2, .9, 2.55, M.steel), box(.1, 1.7, .1, 2.2, .9, 2.55, M.steel),
  box(.34, 1.0, .08, -1.6, 3.0, 1.03, M.crossRed), box(1.0, .34, .08, -1.6, 3.0, 1.03, M.crossRed),
  box(1.0, .34, .08, -1.6, 3.0, -1.43, M.crossRed), box(.34, 1.0, .08, -1.6, 3.0, -1.43, M.crossRed),
  box(1.6, .05, 1.2, 2.3, .03, -1.0, M.white), box(.9, .06, .1, 2.3, .06, -1.0, M.crossRed), box(.1, .06, .9, 2.3, .06, -1.0, M.crossRed),
]));
kit.push(buildMerged('police_station', [
  box(5.2, .3, 3.6, 0, -.12, 0, M.concreteDark), box(4.8, 2.4, 3.0, 0, 1.2, 0, M.policeBlue), box(5.0, .16, 3.2, 0, 2.5, 0, M.concreteDark),
  ...windowGrid(4.2, 2.0, .9, 1.53, 5, 1, M.glassBlue), ...windowGrid(4.2, 2.0, .9, -1.53, 5, 1, M.glassBlue), box(1.0, 1.4, .08, 0, .95, 1.53, M.door), box(1.8, .1, .8, 0, 1.75, 1.9, M.steel),
  box(1.6, .38, .06, 0, 2.2, 1.55, M.white), box(.9, .5, .9, -1.8, 2.85, 0, M.concrete), box(.25, .25, .25, -1.8, 3.25, 0, M.beacon), box(.25, .25, .25, 1.8, 2.85, 0.0, M.beacon),
  box(.07, 2.4, .07, 2.3, 1.4, 1.9, M.steel), box(.5, .3, .03, 2.58, 2.4, 1.9, M.awningC),
  ...[-1.6, 1.6].map(x => box(1.5, .06, .8, x, .06, 2.2, M.white)),
]));
kit.push(buildMerged('street_lamp', [cyl(.05, .07, 1.9, 0, .95, 0, M.iron, 8), box(.4, .04, .04, .18, 1.9, 0, M.iron), box(.12, .06, .1, .36, 1.88, 0, M.lampGlow), cyl(.12, .14, .08, 0, .04, 0, M.concreteDark, 8)]));
function car(name, { len = 2.5, wid = 1.05, cab = 1.2, hei = .46, van = false }) {
  const rr = [box(len, hei, wid, 0, .32 + hei / 2, 0, M.carPaint),
    ...(van ? [box(len * .62, .55, wid * .96, -len * .15, .32 + hei + .27, 0, M.carPaint), box(.05, .4, wid * .85, len * .16, .32 + hei + .3, 0, M.carGlass)]
      : [box(cab, .42, wid * .92, -.1, .32 + hei + .21, 0, M.carGlass), box(cab * .8, .05, wid * .85, -.1, .32 + hei + .44, 0, M.carPaint)]),
    box(.04, .12, wid * .8, len / 2 + .01, .5, 0, M.chimneyRed), box(.04, .12, wid * .8, -len / 2 - .01, .55, 0, M.lampGlow),
    ...[-1, 1].flatMap(sx => [-1, 1].map(sz => { const g = new THREE.CylinderGeometry(.26, .26, .16, 14); g.rotateX(Math.PI / 2); g.translate(sx * len * .32, .26, sz * (wid / 2 + .01)); return [g, M.tyre]; }))];
  kit.push(buildMerged(name, rr));
}
car('car_sedan', {}); car('car_van', { len: 2.8, wid: 1.12, hei: .62, van: true });
kit.push(buildMerged('bus_shelter', [...[-1, 1].map(s => box(.06, 1.5, .06, s * .75, .75, 0, M.steel)), box(1.7, .06, .8, 0, 1.52, 0, M.steel), box(1.5, 1.0, .03, 0, .9, -.38, M.glassBlue), box(1.2, .06, .3, 0, .5, -.2, M.timber)]));
kit.push(buildMerged('plaza_fountain', [cyl(1.0, 1.1, .35, 0, .12, 0, M.concrete, 20), cyl(.82, .82, .36, 0, .14, 0, M.water, 20), cyl(.14, .2, .9, 0, .6, 0, M.concrete, 10), cyl(.45, .35, .08, 0, 1.0, 0, M.concrete, 14), cyl(.3, .3, .09, 0, 1.02, 0, M.water, 14)]));

import { makeHumanoid } from './humanoid.mjs';

async function exportGLB(object, animations, file) {
  const scene = new THREE.Scene(); scene.name = 'Scene'; scene.add(...(Array.isArray(object) ? object : [object]));
  const exporter = new GLTFExporter();
  const buffer = await exporter.parseAsync(scene, { binary: true, animations, onlyVisible: false, includeCustomExtensions: false });
  await writeFile(file, Buffer.from(buffer)); console.log(`wrote ${file} (${(buffer.byteLength / 1024).toFixed(1)} KiB)`);
}

await mkdir(outDir, { recursive: true });
await exportGLB(kit, [], join(outDir, 'settlement_kit.glb'));
const h = makeHumanoid();
await exportGLB(h.scene, h.animations, join(outDir, 'humanoid.glb'));

// Draco / Meshopt decoders served locally so compressed packs work offline.
const three = join(root, 'node_modules', 'three', 'examples', 'jsm', 'libs');
const dracoOut = join(root, 'public', 'assets', 'draco'); await mkdir(dracoOut, { recursive: true });
for (const f of ['draco_decoder.js', 'draco_decoder.wasm', 'draco_wasm_wrapper.js']) await copyFile(join(three, 'draco', 'gltf', f), join(dracoOut, f));
console.log('copied Draco decoders → public/assets/draco');
