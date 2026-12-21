/**
 * Stylised "animated-film" humanoid: one shared skeleton, two bodies (male / female), five hairstyles,
 * a wardrobe of toggleable garments and props, and idle / walk / work clips.
 *
 * Mesh naming contract (consumed by src/world3d/AssetLoader.ts):
 *   m_* / f_*      gender-specific meshes (runtime keeps one gender, deletes the other)
 *   *_skin|top|pants|skirt|shoe|eyes_white|eyes_dark|lips   always-on body layers
 *   *_hair_*       hairstyles (exactly one visible)
 *   *_acc_*        garments & accessories (shown per profession)
 *   prop_*         hand-held props (children of hand_R)
 * Material slots (recoloured per citizen): skin, hair, top, bottom, outer, hat, accent, shoe, eye_white, eye_dark, lips
 */
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const std = {};
const mat = (name, color, roughness = .85, extra = {}) => (std[name] ??= new THREE.MeshStandardMaterial({ name, color: new THREE.Color(color), roughness, metalness: 0, ...extra }));
const MAT = {
  skin: () => mat('skin', '#d9a98a', .58), hair: () => mat('hair', '#3a2a1e', .5), top: () => mat('top', '#d8d2c0', .9), bottom: () => mat('bottom', '#4b4338', .9, { side: THREE.DoubleSide }),
  outer: () => mat('outer', '#6f8a45', .88, { side: THREE.DoubleSide }), hat: () => mat('hat', '#c9b27a', .85), accent: () => mat('accent', '#8b1f2e', .7), shoe: () => mat('shoe', '#3a2c22', .7),
  eye_white: () => mat('eye_white', '#f7f4ee', .3), eye_dark: () => mat('eye_dark', '#1c1714', .25), lips: () => mat('lips', '#b4655f', .5),
  // props
  wood: () => mat('timber', '#6f5640', .85), iron: () => mat('iron', '#33373a', .55, { metalness: .8 }), paper: () => mat('prop_paper', '#efe6cc', .9), leather: () => mat('prop_leather', '#5a3b28', .7),
  cloth: () => mat('prop_cloth', '#b2493c', .9), gold: () => mat('prop_gold', '#c9a24a', .4, { metalness: .6 }), steel: () => mat('prop_steel', '#b9bec3', .35, { metalness: .85 }),
};

export function makeHumanoid() {
  const spec = {
    hips: [null, 0, .5, 0], spine: ['hips', 0, .12, 0], chest: ['spine', 0, .1, 0], neck: ['chest', 0, .1, 0], head: ['neck', 0, .04, 0],
    upperArm_L: ['chest', .12, .08, 0], foreArm_L: ['upperArm_L', 0, -.17, 0], hand_L: ['foreArm_L', 0, -.15, 0],
    upperArm_R: ['chest', -.12, .08, 0], foreArm_R: ['upperArm_R', 0, -.17, 0], hand_R: ['foreArm_R', 0, -.15, 0],
    upperLeg_L: ['hips', .058, -.02, 0], lowerLeg_L: ['upperLeg_L', 0, -.22, 0], foot_L: ['lowerLeg_L', 0, -.22, 0],
    upperLeg_R: ['hips', -.058, -.02, 0], lowerLeg_R: ['upperLeg_R', 0, -.22, 0], foot_R: ['lowerLeg_R', 0, -.22, 0],
  };
  const bones = {}, order = Object.keys(spec), world = {};
  for (const n of order) {
    const [parent, x, y, z] = spec[n]; const b = new THREE.Bone(); b.name = n; b.position.set(x, y, z); bones[n] = b;
    if (parent) bones[parent].add(b); world[n] = new THREE.Vector3(x, y, z).add(parent ? world[parent] : new THREE.Vector3());
  }
  bones.hips.updateMatrixWorld(true); // bind inverses come from rest-pose world matrices
  const skeleton = new THREE.Skeleton(order.map(n => bones[n]));
  const idx = Object.fromEntries(order.map((n, i) => [n, i]));

  // ---- skinning helpers -----------------------------------------------------------------------
  const smooth = t => t * t * (3 - 2 * t);
  /** whole part rigidly on one bone */
  function rigid(g, bone) {
    const n = g.attributes.position.count, si = new Uint16Array(n * 4), sw = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) { si[i * 4] = idx[bone]; sw[i * 4] = 1; }
    g.setAttribute('skinIndex', new THREE.BufferAttribute(si, 4)); g.setAttribute('skinWeight', new THREE.BufferAttribute(sw, 4)); return g;
  }
  /** bones listed top→bottom, joints = rest-pose y of each joint between neighbours: smooth bend zones of ±w */
  function chain(g, boneNames, joints, w = .045) {
    const pos = g.attributes.position, n = pos.count, si = new Uint16Array(n * 4), sw = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) {
      const y = pos.getY(i); let region = 0; joints.forEach((j, k) => { if (y < j - w) region = k + 1; });
      let a = region, b = region, t = 0;
      for (let k = 0; k < joints.length; k++) if (Math.abs(y - joints[k]) < w) { t = smooth((joints[k] + w - y) / (2 * w)); a = k; b = k + 1; break; }
      si[i * 4] = idx[boneNames[a]]; si[i * 4 + 1] = idx[boneNames[b]]; sw[i * 4] = 1 - t; sw[i * 4 + 1] = t;
      if (a === b) { sw[i * 4] = 1; sw[i * 4 + 1] = 0; }
    }
    g.setAttribute('skinIndex', new THREE.BufferAttribute(si, 4)); g.setAttribute('skinWeight', new THREE.BufferAttribute(sw, 4)); return g;
  }
  const lathe = (profile, sx = 1, sz = 1, seg = 18) => { const g = new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(Math.max(r, 1e-4), y)), seg); g.scale(sx, 1, sz); return g; };
  const grow = (profile, d) => profile.map(([r, y]) => [r + d, y]);
  const clip = (profile, y0, y1) => profile.filter(([, y]) => y >= y0 && y <= y1);
  const sphere = (r, x, y, z, sx = 1, sy = 1, sz = 1, seg = 14) => { const g = new THREE.SphereGeometry(r, seg, Math.max(6, seg - 4)); g.scale(sx, sy, sz); g.translate(x, y, z); return g; };
  const boxG = (w, h, d, x, y, z, rx = 0, rz = 0) => { const g = new THREE.BoxGeometry(w, h, d); if (rx) g.rotateX(rx); if (rz) g.rotateZ(rz); g.translate(x, y, z); return g; };
  const cylG = (rt, rb, h, x, y, z, seg = 16, open = false) => { const g = new THREE.CylinderGeometry(rt, rb, h, seg, 1, open); g.translate(x, y, z); return g; };
  const mirrorX = g => { g = g.clone(); g.scale(-1, 1, 1); const idxArr = g.index.array; for (let i = 0; i < idxArr.length; i += 3) { const t = idxArr[i]; idxArr[i] = idxArr[i + 1]; idxArr[i + 1] = t; } return g; };

  // ---- part registry ----------------------------------------------------------------------------
  const groups = { m: {}, f: {} };
  function add(gen, key, matKey, geo) { (groups[gen][key] ??= { mat: MAT[matKey](), gs: [] }).gs.push(geo); }

  const TORSO_M = [[.07, .44], [.105, .5], [.094, .58], [.088, .64], [.104, .72], [.115, .78], [.07, .83]];
  const TORSO_F = [[.082, .44], [.118, .5], [.088, .57], [.068, .64], [.092, .72], [.1, .78], [.07, .83]];
  const ARM = [[.036, .81], [.036, .74], [.031, .64], [.029, .56], [.024, .48]];
  const LEG_M = [[.062, .5], [.06, .4], [.047, .3], [.042, .2], [.032, .06]];
  const LEG_F = [[.058, .5], [.056, .4], [.043, .3], [.037, .2], [.03, .06]];

  function buildBody(g) {
    const F = g === 'f', torso = F ? TORSO_F : TORSO_M, leg = F ? LEG_F : LEG_M, tw = F ? 1.1 : 1.22, td = F ? .8 : .8;
    const torsoJ = ['hips', 'spine', 'chest'], torsoY = [world.spine.y, world.chest.y];
    const sk = (geo) => chain(geo, torsoJ, torsoY, .05);
    // ---- body layers
    add(g, 'skin', 'skin', sk(lathe(torso, tw, td)));
    add(g, 'top', 'top', sk(lathe(grow(clip(torso, .46, .83), .008), tw, td)));
    add(g, 'skin', 'skin', chain(cylG(.034, .04, .1, 0, .85, 0, 12), ['chest', 'neck', 'head'], [.82, .87], .03));
    const headS = F ? [.9, 1.07, .98] : [.95, 1.06, 1.0];
    add(g, 'skin', 'skin', rigid(sphere(.086, 0, .92, 0, ...headS, 20), 'head'));
    for (const s of [-1, 1]) {
      add(g, 'skin', 'skin', rigid(sphere(.016, s * .082 * headS[0], .915, -.005, .6, 1, .8, 8), 'head'));   // ears
      add(g, 'eyes_white', 'eye_white', rigid(sphere(.0175, s * .033, .93, .077, 1, 1.1, .45, 10), 'head'));
      add(g, 'eyes_dark', 'eye_dark', rigid(sphere(.0105, s * .033, .93, .085, 1, 1.05, .4, 8), 'head'));
      add(g, 'eyes_dark', 'eye_dark', rigid(boxG(.032, .0065, .006, s * .033, .96, .082, 0, s * (F ? -.08 : .06)), 'head')); // brows
      // arms
      const X = s * .12, side = s > 0 ? 'L' : 'R', armBones = [`upperArm_${side}`, `foreArm_${side}`, `hand_${side}`], armJ = [world[`foreArm_${side}`].y, world[`hand_${side}`].y];
      const armG = (p) => { const a = lathe(p, 1, 1, 12); a.translate(X, 0, 0); return chain(a, armBones, armJ, .04); };
      add(g, 'skin', 'skin', armG(ARM));
      add(g, 'skin', 'skin', rigid(sphere(.031, X, world[`hand_${side}`].y - .015, 0, 1, 1.15, .85, 10), `hand_${side}`));
      add(g, 'skin', 'skin', rigid(sphere(.011, X + s * .02, world[`hand_${side}`].y + .0, .018, 1, 1.5, 1, 6), `hand_${side}`)); // thumb
      add(g, 'top', 'top', armG(grow(clip(ARM, .5, .81), .006)));      // long sleeve (also covers shirt-sleeve look)
      // legs
      const lx = s * .058, lb = [`upperLeg_${side}`, `lowerLeg_${side}`, `foot_${side}`], lj = [world[`lowerLeg_${side}`].y, world[`foot_${side}`].y];
      const legG = (p) => { const l = lathe(p, 1, 1, 12); l.translate(lx, 0, 0); return chain(l, lb, lj, .045); };
      add(g, 'skin', 'skin', legG(leg));
      add(g, 'pants', 'bottom', legG(grow(leg, .006)));
      const shoe = boxG(.07, .055, .15, lx, .028, .028); add(g, 'shoe', 'shoe', rigid(shoe, `foot_${side}`));
      add(g, 'shoe', 'shoe', rigid(sphere(.036, lx, .035, .085, 1, .75, 1.05, 10), `foot_${side}`));
    }
    add(g, 'skin', 'skin', rigid(sphere(.0125, 0, .905, .089, 1, 1, 1, 8), 'head')); // nose
    add(g, 'lips', 'lips', rigid(boxG(.03, .0065, .005, 0, .875, .081), 'head'));
    // hips cover for pants
    add(g, 'pants', 'bottom', chain(lathe([[.07, .44], [.118, .49], [.1, .56]], tw, td), torsoJ, torsoY, .05));
    // skirt (toggled with pants hidden)
    add(g, 'skirt', 'bottom', rigid(lathe([[.08, .56], [.12, .5], [.17, .36], [.19, .3]], 1.1, .95, 22), 'hips'));

    // ---- hair styles (head-bound)
    const dome = (r = .093, th = .58) => { const d = new THREE.SphereGeometry(r, 20, 12, 0, Math.PI * 2, 0, Math.PI * th); d.scale(.97 * headS[0] / .95, 1.07, 1.05); d.rotateX(-.2); d.translate(0, .925, -.004); return d; };
    add(g, 'hair_short', 'hair', rigid(dome(), 'head'));
    add(g, 'hair_side', 'hair', rigid(dome(), 'head')); add(g, 'hair_side', 'hair', rigid(boxG(.1, .03, .05, .01, .997, .055, -.35), 'head'));
    for (const s of [-1, 1]) add(g, 'hair_side', 'hair', rigid(boxG(.012, .05, .04, s * .082, .91, .03), 'head'));
    add(g, 'hair_long', 'hair', rigid(dome(.096, .6), 'head'));
    { const back = new THREE.CylinderGeometry(.098, .085, .32, 18, 1, true, Math.PI - 1.35, 2.7); back.translate(0, .79, -.004); add(g, 'hair_long', 'hair', rigid(back, 'head')); }
    add(g, 'hair_pony', 'hair', rigid(dome(), 'head')); { const t = new THREE.CapsuleGeometry(.026, .17, 4, 8); t.rotateX(.35); t.translate(0, .86, -.125); add(g, 'hair_pony', 'hair', rigid(t, 'head')); add(g, 'hair_pony', 'hair', rigid(sphere(.022, 0, .955, -.095), 'head')); }
    add(g, 'hair_bun', 'hair', rigid(dome(), 'head')); add(g, 'hair_bun', 'hair', rigid(sphere(.04, 0, 1.0, -.055), 'head'));

    // ---- garments & accessories (each toggled per profession)
    const tube = (y0, y1, d, outer = 'outer') => { const geo = lathe(grow(clip(torso, y0, y1), d), tw, td); return sk(geo); };
    add(g, 'acc_vest', 'outer', tube(.5, .8, .016));
    add(g, 'acc_jacket', 'outer', tube(.46, .81, .018));
    for (const s of [-1, 1]) { const side = s > 0 ? 'L' : 'R'; const a = lathe(grow(clip(ARM, .5, .81), .014), 1, 1, 12); a.translate(s * .12, 0, 0); add(g, 'acc_jacket', 'outer', chain(a, [`upperArm_${side}`, `foreArm_${side}`, `hand_${side}`], [world[`foreArm_${side}`].y, world[`hand_${side}`].y], .04)); }
    add(g, 'acc_jacket', 'outer', rigid(boxG(.05, .12, .012, 0, .72, .092 * (tw > 1.15 ? 1 : 1)), 'chest')); // lapel panel
    add(g, 'acc_coat', 'outer', chain(lathe([[.075, .83], [.12, .76], [.1, .62], [.15, .46], [.19, .3], [.2, .24]], tw, td * 1.05, 22), ['chest', 'spine', 'hips', 'upperLeg_L'], [world.spine.y + .02, world.hips.y - .02, .38], .05));
    for (const s of [-1, 1]) { const side = s > 0 ? 'L' : 'R'; const a = lathe(grow(clip(ARM, .5, .81), .016), 1, 1, 12); a.translate(s * .12, 0, 0); add(g, 'acc_coat', 'outer', chain(a, [`upperArm_${side}`, `foreArm_${side}`, `hand_${side}`], [world[`foreArm_${side}`].y, world[`hand_${side}`].y], .04)); }
    { const ap = boxG(.19, .36, .018, 0, .56, .1); add(g, 'acc_apron', 'outer', chain(ap, ['chest', 'spine', 'hips'], [world.spine.y + .1, world.hips.y], .06)); add(g, 'acc_apron', 'outer', rigid(boxG(.2, .03, .1, 0, .43, .0), 'hips')); }
    add(g, 'acc_tie', 'accent', rigid(boxG(.026, .15, .01, 0, .7, .098), 'chest')); add(g, 'acc_tie', 'accent', rigid(boxG(.038, .025, .012, 0, .775, .097), 'chest'));
    for (const s of [-1, 1]) { add(g, 'acc_glasses', 'eye_dark', rigid((() => { const t = new THREE.TorusGeometry(.024, .0042, 6, 16); t.translate(s * .033, .93, .089); return t; })(), 'head')); }
    add(g, 'acc_glasses', 'eye_dark', rigid(boxG(.02, .004, .004, 0, .935, .09), 'head'));
    add(g, 'acc_backpack', 'outer', rigid(boxG(.17, .22, .08, 0, .7, -.1), 'chest')); add(g, 'acc_backpack', 'accent', rigid(boxG(.14, .08, .02, 0, .68, -.145), 'chest'));
    add(g, 'acc_cloak', 'outer', chain(lathe([[.085, .84], [.14, .78], [.17, .6], [.21, .4], [.23, .3]], 1.1, 1.0, 22), ['chest', 'spine', 'hips'], [world.spine.y + .02, world.hips.y], .05));
    add(g, 'acc_hood', 'outer', rigid(sphere(.1, 0, .9, -.03, 1.05, 1.1, 1.15, 16), 'head')); add(g, 'acc_hood', 'outer', chain(lathe([[.06, .86], [.14, .84], [.13, .78]], 1.1, 1.0, 16), ['chest', 'neck'], [.82], .03));
    add(g, 'acc_hat_straw', 'hat', rigid(cylG(.17, .17, .012, 0, .985, 0, 24), 'head')); add(g, 'acc_hat_straw', 'hat', rigid(sphere(.095, 0, .985, 0, 1, .75, 1, 16), 'head'));
    add(g, 'acc_hat_hard', 'hat', rigid((() => { const d = new THREE.SphereGeometry(.1, 18, 10, 0, Math.PI * 2, 0, Math.PI * .5); d.scale(1, .95, 1.1); d.translate(0, .955, 0); return d; })(), 'head')); add(g, 'acc_hat_hard', 'hat', rigid(boxG(.2, .012, .1, 0, .958, .09), 'head'));
    add(g, 'acc_hat_chef', 'hat', rigid(cylG(.09, .09, .06, 0, .985, 0, 18), 'head')); add(g, 'acc_hat_chef', 'hat', rigid(sphere(.12, 0, 1.08, 0, 1, .8, 1, 16), 'head'));
    add(g, 'acc_cap_flat', 'hat', rigid((() => { const d = new THREE.SphereGeometry(.098, 18, 8, 0, Math.PI * 2, 0, Math.PI * .45); d.scale(1.02, .6, 1.08); d.translate(0, .955, .004); return d; })(), 'head')); add(g, 'acc_cap_flat', 'hat', rigid(boxG(.14, .01, .06, 0, .955, .1, .1), 'head'));
  }
  buildBody('m'); buildBody('f');

  // ---- assemble ------------------------------------------------------------------------------------
  const root = new THREE.Group(); root.name = 'humanoid';
  root.add(bones.hips);
  for (const g of ['m', 'f']) for (const [key, { mat: m, gs }] of Object.entries(groups[g])) {
    for (const geo of gs) { if (!geo.attributes.uv) geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(geo.attributes.position.count * 2), 2)); }
    const merged = mergeGeometries(gs); const mesh = new THREE.SkinnedMesh(merged, m); mesh.name = `${g}_${key}`; mesh.frustumCulled = false; root.add(mesh); mesh.bind(skeleton);
  }

  // ---- props (children of hand_R) --------------------------------------------------------------------
  const prop = (name, parts) => {
    const grp = new THREE.Group(); grp.name = name;
    const by = new Map(); for (const [geo, mk] of parts) { const m = MAT[mk](); (by.get(m.name) ?? by.set(m.name, { m, gs: [] }).get(m.name)).gs.push(geo); }
    for (const [k, { m, gs }] of by) { gs.forEach(geo => { if (!geo.attributes.uv) geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(geo.attributes.position.count * 2), 2)); }); const mesh = new THREE.Mesh(mergeGeometries(gs), m); mesh.name = `${name}_${k}`; grp.add(mesh); }
    bones.hand_R.add(grp);
  };
  prop('prop_basket', [[cylG(.07, .055, .06, 0, -.05, .06, 10), 'wood'], [boxG(.14, .012, .012, 0, .0, .06), 'wood']]);
  prop('prop_hammer', [[boxG(.014, .22, .014, 0, -.02, .04), 'wood'], [boxG(.07, .04, .04, 0, .1, .04), 'iron']]);
  prop('prop_pouch', [[sphere(.045, 0, -.07, .04), 'cloth']]);
  prop('prop_staff', [[boxG(.014, .95, .014, 0, .18, .035), 'wood'], [sphere(.025, 0, .67, .035), 'gold']]);
  prop('prop_scroll', [[cylG(.018, .018, .13, 0, -.02, .05, 8), 'paper']]);
  prop('prop_lantern', [[boxG(.05, .06, .05, 0, -.12, .04), 'iron'], [boxG(.03, .04, .03, 0, -.12, .04), 'gold']]);
  prop('prop_book', [[boxG(.1, .014, .075, 0, -.03, .06), 'leather'], [boxG(.095, .01, .07, 0, -.022, .06), 'paper']]);
  prop('prop_briefcase', [[boxG(.17, .12, .04, 0, -.16, .02), 'leather'], [boxG(.05, .012, .012, 0, -.09, .02), 'gold']]);
  prop('prop_ledger', [[boxG(.12, .015, .09, 0, -.03, .06), 'accent'], [boxG(.11, .01, .08, 0, -.02, .06), 'paper']].map(([g2, k]) => [g2, k === 'accent' ? 'cloth' : k]));
  prop('prop_tray', [[cylG(.09, .09, .008, 0, -.03, .08, 16), 'steel'], [sphere(.025, .03, -.01, .08), 'cloth'], [sphere(.022, -.03, -.01, .09), 'gold']]);
  prop('prop_spatula', [[boxG(.012, .16, .012, 0, -.02, .04), 'wood'], [boxG(.06, .005, .07, 0, .07, .04), 'steel']]);

  // ---- LOD1: static ~170-tri silhouette (instanced at mid range) -------------------------------------
  const lod = new THREE.Group(); lod.name = 'human_lod1';
  const lodMat = (n, c) => mat(n, c, .85);
  const body = mergeGeometries([new THREE.CylinderGeometry(.1, .15, .5, 8).translate(0, .45, 0), new THREE.CapsuleGeometry(.04, .3, 2, 6).translate(0, .2, 0)]);
  const bm = new THREE.Mesh(body, lodMat('tunic', '#8d7a5a')); bm.name = 'human_lod1_tunic'; lod.add(bm);
  const head = new THREE.SphereGeometry(.085, 8, 6); head.translate(0, .92, 0); const sm = new THREE.Mesh(head, MAT.skin()); sm.name = 'human_lod1_skin'; lod.add(sm);

  // ---- clips -----------------------------------------------------------------------------------------
  const q = (x = 0, y = 0, z = 0) => new THREE.Quaternion().setFromEuler(new THREE.Euler(x, y, z));
  const rest = Object.fromEntries(order.map(n => [n, bones[n].quaternion.clone()]));
  function clipOf(name, dur, steps, pose) {
    const times = Array.from({ length: steps + 1 }, (_, i) => dur * i / steps), tracks = [], frames = times.map((t, i) => pose(i / steps));
    for (const n of order) {
      if (!frames[0][n]) continue;
      const vals = []; frames.forEach(f => { const e = f[n] ?? [0, 0, 0]; const qq = rest[n].clone().multiply(q(...e)); vals.push(qq.x, qq.y, qq.z, qq.w); });
      tracks.push(new THREE.QuaternionKeyframeTrack(`${n}.quaternion`, times, vals));
    }
    tracks.push(new THREE.VectorKeyframeTrack('hips.position', times, frames.flatMap(f => [(f.__sway ?? 0), .5 + (f.__bob ?? 0), 0])));
    return new THREE.AnimationClip(name, dur, tracks);
  }
  const TAU = Math.PI * 2, sin = Math.sin;
  const idle = clipOf('idle', 3.2, 32, p => ({ __bob: .004 * sin(p * TAU * 2), chest: [.018 * sin(p * TAU * 2), .03 * sin(p * TAU), 0], head: [.012 * sin(p * TAU * 2 + 1), .16 * sin(p * TAU) * sin(p * TAU * .5), 0], spine: [.01 * sin(p * TAU * 2), 0, 0], upperArm_L: [.03 * sin(p * TAU * 2), 0, .07], upperArm_R: [-.03 * sin(p * TAU * 2), 0, -.07], foreArm_L: [-.12, 0, 0], foreArm_R: [-.12, 0, 0] }));
  const walk = clipOf('walk', 1, 24, p => { const s = sin(p * TAU), c = sin(p * TAU + Math.PI); return ({ __bob: .02 * Math.abs(sin(p * TAU)) - .008, __sway: .008 * s, spine: [.06, .1 * s, .02 * s], chest: [0, -.12 * s, 0], head: [-.04, .05 * s, 0], hips: [0, .1 * -s, 0], upperLeg_L: [.6 * s, 0, 0], upperLeg_R: [.6 * c, 0, 0], lowerLeg_L: [Math.max(0, -.95 * sin(p * TAU - .9)) + .06, 0, 0], lowerLeg_R: [Math.max(0, -.95 * sin(p * TAU + Math.PI - .9)) + .06, 0, 0], foot_L: [.18 * -s, 0, 0], foot_R: [.18 * -c, 0, 0], upperArm_L: [-.55 * s, 0, .07], upperArm_R: [-.55 * c, 0, -.07], foreArm_L: [-.3 - .25 * (1 - s) / 2, 0, 0], foreArm_R: [-.3 - .25 * (1 - c) / 2, 0, 0] }); });
  const work = clipOf('work', 1.2, 30, p => { const s = sin(p * TAU), k = Math.pow(Math.max(0, sin(p * TAU - .6)), 2); return ({ __bob: -.015 * k, spine: [.26 + .12 * k, 0, 0], chest: [.1, .08 * s, 0], head: [-.2, 0, 0], upperArm_R: [-1.45 + 1.25 * k, 0, -.1], foreArm_R: [-.7 + .5 * k, 0, 0], upperArm_L: [-.7 + .2 * s, 0, .1], foreArm_L: [-.8, 0, 0], upperLeg_L: [.26, 0, 0], upperLeg_R: [-.1, 0, 0], lowerLeg_L: [.33, 0, 0], lowerLeg_R: [.2, 0, 0] }); });

  const holder = new THREE.Group(); holder.name = 'humanoid_root'; holder.add(root, lod);
  return { scene: holder, animations: [idle, walk, work] };
}
