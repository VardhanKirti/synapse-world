import { useFrame, useThree } from '@react-three/fiber';
import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { useWorldStore } from '../store';
import { groundHeightAt } from './heightField';
import { livePose, occluders } from './livePose';
import { KEYMAP, nav } from './navigation';
import { cycleCitizen, useViewStore } from './viewStore';

/** what the minimap / sun need from the rig */
export interface CamHandle { target: THREE.Vector3; object: THREE.Camera }

const FOLLOW = { dist: 3.0, pitch: .42 }, V = new THREE.Vector3(), ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
const wrap = (a: number) => Math.atan2(Math.sin(a), Math.cos(a));
const sm = (x: number, a: number, b: number) => THREE.MathUtils.smoothstep(x, a, b);

/** A purpose-built camera rig (no OrbitControls): every frame the camera is *derived* from four smoothed
 * quantities — focus point, yaw, pitch, distance — so nothing can fight over the camera and view changes
 * always glide. Survey/Inspect: drag = grab the map, right-drag = rotate, wheel = zoom to cursor, WASD/arrows
 * move, Q/E rotate. Follow: drag orbits the citizen; moving the map hands you back free-roam. */
export function CameraRig3D({ span, controls, visible = true }: { span: number; controls: React.MutableRefObject<CamHandle | null>; visible?: boolean }) {
  const { camera, gl } = useThree();
  const nonce = useViewStore(s => s.focusNonce);
  const S = useRef({
    focus: new THREE.Vector3(0, .4, 0), goal: new THREE.Vector3(0, .4, 0), yaw: .66, yawG: .66, pitch: .66, pitchG: .66, dist: span * 1.28, distG: span * 1.28,
    framed: false, occl: 1, lastId: null as number | null, lastMode: 'overview' as string, frame: 0,
  });

  useEffect(() => { S.current.framed = false; }, [span]);
  useEffect(() => { controls.current = { target: S.current.focus, object: camera }; return () => { controls.current = null; }; }, [controls, camera]);

  // ---- mode / focus requests --------------------------------------------------------------------
  useEffect(() => {
    const s = S.current, view = useViewStore.getState(), store = useWorldStore.getState(), mode = view.cameraMode;
    if (mode === 'overview') { s.goal.set(0, .4, 0); s.distG = span * 1.25; s.pitchG = .68; return; }
    let id = store.selectedCitizenId;
    const ok = (i: number | null) => i !== null && !!store.citizens[i]?.alive && livePose.has(i);
    if (mode === 'follow' || !view.focusPoint) {
      if (!ok(id)) { let best = Infinity; id = null; for (const [cid, p] of livePose) { if (!store.citizens[cid]?.alive) continue; const d = p.pos.distanceToSquared(s.focus); if (d < best) { best = d; id = cid; } } if (id !== null) store.selectCitizen(id); }
    }
    if (mode === 'follow') { s.distG = FOLLOW.dist; s.pitchG = FOLLOW.pitch; if (s.lastMode !== 'follow') faceCitizen(id); }
    else if (mode === 'center') {
      const fp = view.focusPoint, p = id !== null ? livePose.get(id) : undefined;
      const t = fp ? V.set(fp.x, groundHeightAt(fp.x, fp.z), fp.z) : p?.pos;
      if (t) { s.goal.copy(t).setY(t.y + .3); s.distG = fp ? 9 : 4.6; s.pitchG = fp ? .8 : .62; }
    }
    s.lastMode = mode;
    function faceCitizen(cid: number | null) { const p = cid !== null ? livePose.get(cid) : undefined; if (p) s.yawG = s.yaw + wrap(p.heading + .85 - s.yaw); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce, span]);

  // ---- keyboard ------------------------------------------------------------------------------------
  useEffect(() => {
    if (!visible) return;
    const typing = (e: KeyboardEvent) => e.target instanceof HTMLElement && (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || e.target.isContentEditable);
    const down = (e: KeyboardEvent) => {
      if (typing(e) || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toLowerCase(), set = useViewStore.getState().setCameraMode;
      nav.fast = e.shiftKey;
      if (k === '1' || k === 'o') set('overview'); else if (k === '2' || k === 'f') set('follow'); else if (k === '3' || k === 'i') set('center');
      else if (k === ']' || k === '.') cycleCitizen(1); else if (k === '[' || k === ',') cycleCitizen(-1);
      else if (k === 'h') set('overview');
      else if (KEYMAP[k]) { nav.held.add(KEYMAP[k]); e.preventDefault(); }
    };
    const up = (e: KeyboardEvent) => { nav.fast = e.shiftKey; const c = KEYMAP[e.key.toLowerCase()]; if (c) nav.held.delete(c); };
    const blur = () => nav.held.clear();
    window.addEventListener('keydown', down); window.addEventListener('keyup', up); window.addEventListener('blur', blur);
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up); window.removeEventListener('blur', blur); nav.held.clear(); };
  }, [visible]);

  // ---- pointer ----------------------------------------------------------------------------------------
  useEffect(() => {
    const el = gl.domElement, s = S.current;
    let drag: { x: number; y: number; mode: 'pan' | 'orbit'; moved: boolean; id: number } | null = null;
    const releaseFollow = () => { if (useViewStore.getState().cameraMode === 'follow') { useViewStore.setState({ cameraMode: 'center' }); s.lastMode = 'center'; } };
    const flat = (yaw: number) => ({ fx: -Math.sin(yaw), fz: -Math.cos(yaw), rx: Math.cos(yaw), rz: -Math.sin(yaw) });
    const onDown = (e: PointerEvent) => {
      if (e.button > 2) return;
      const following = useViewStore.getState().cameraMode === 'follow';
      const orbit = e.button === 2 || e.button === 1 || e.ctrlKey || e.altKey || (following && e.button === 0);
      drag = { x: e.clientX, y: e.clientY, mode: orbit ? 'orbit' : 'pan', moved: false, id: e.pointerId };
    };
    const onMove = (e: PointerEvent) => {
      if (!drag || e.pointerId !== drag.id) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved) { if (Math.hypot(dx, dy) < 5) return; drag.moved = true; nav.dragged = true; try { el.setPointerCapture(e.pointerId); } catch { /* ignore */ } el.style.cursor = drag.mode === 'pan' ? 'grabbing' : 'move'; }
      drag.x = e.clientX; drag.y = e.clientY;
      if (drag.mode === 'orbit') { s.yawG -= dx * .0042; s.yaw -= dx * .0042; s.pitchG = THREE.MathUtils.clamp(s.pitchG + dy * .0034, .12, 1.45); s.pitch = THREE.MathUtils.clamp(s.pitch + dy * .0034, .12, 1.45); }
      else {
        releaseFollow();
        const upp = 2 * s.dist * Math.tan(THREE.MathUtils.degToRad((camera as THREE.PerspectiveCamera).fov) / 2) / el.clientHeight, f = flat(s.yaw), fwd = 1 / Math.max(Math.sin(s.pitch), .4);
        const mx = -dx * upp * f.rx + dy * upp * fwd * f.fx * -1, mz = -dx * upp * f.rz + dy * upp * fwd * f.fz * -1;
        s.goal.x += mx; s.goal.z += mz; s.focus.x += mx; s.focus.z += mz;
      }
    };
    const onUp = (e: PointerEvent) => { if (!drag || e.pointerId !== drag.id) return; if (drag.moved) { nav.dragEnd = performance.now(); try { el.releasePointerCapture(e.pointerId); } catch { /* ignore */ } } else nav.dragged = false; el.style.cursor = ''; drag = null; };
    const groundUnder = (cx: number, cy: number) => {
      const r = el.getBoundingClientRect(); ndc.set(((cx - r.left) / r.width) * 2 - 1, -((cy - r.top) / r.height) * 2 + 1); ray.setFromCamera(ndc, camera);
      const o = ray.ray.origin, d = ray.ray.direction; let t = 0; const step = Math.max(.15, s.dist / 60);
      for (let i = 0; i < 240; i++) { t += step; V.copy(d).multiplyScalar(t).add(o); if (V.y < groundHeightAt(V.x, V.z)) return V.clone(); }
      return null;
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const factor = Math.exp(THREE.MathUtils.clamp(e.deltaY, -240, 240) * .0011), following = useViewStore.getState().cameraMode === 'follow';
      if (!following && factor < 1) { const g = groundUnder(e.clientX, e.clientY); if (g) { const k = (1 - factor) * .8; s.goal.x += (g.x - s.goal.x) * k; s.goal.z += (g.z - s.goal.z) * k; } }
      s.distG = THREE.MathUtils.clamp(s.distG * factor, 1.6, span * 2.8);
    };
    const noMenu = (e: Event) => e.preventDefault();
    el.addEventListener('pointerdown', onDown); window.addEventListener('pointermove', onMove); window.addEventListener('pointerup', onUp); window.addEventListener('pointercancel', onUp);
    el.addEventListener('wheel', onWheel, { passive: false }); el.addEventListener('contextmenu', noMenu);
    return () => { el.removeEventListener('pointerdown', onDown); window.removeEventListener('pointermove', onMove); window.removeEventListener('pointerup', onUp); window.removeEventListener('pointercancel', onUp); el.removeEventListener('wheel', onWheel); el.removeEventListener('contextmenu', noMenu); };
  }, [gl, camera, span]);

  // ---- per frame -------------------------------------------------------------------------------------
  useFrame((_, rawDt) => {
    const s = S.current, dt = Math.min(rawDt, .08), view = useViewStore.getState(), store = useWorldStore.getState(), mode = view.cameraMode;
    if (!s.framed) { s.framed = true; s.focus.set(0, .4, 0); s.goal.copy(s.focus); s.yaw = s.yawG = .66; s.pitch = s.pitchG = .66; s.dist = s.distG = span * 1.28; s.distG = span * 1.25; }
    s.frame++;

    // selection changed while following → glide to the new person and show their face
    const sel = store.selectedCitizenId;
    if (sel !== s.lastId) {
      if (mode === 'follow' && sel !== null) { const p = livePose.get(sel); if (p) s.yawG = s.yaw + wrap(p.heading + .85 - s.yaw); s.distG = FOLLOW.dist; s.pitchG = FOLLOW.pitch; }
      s.lastId = sel;
    }
    if (mode === 'follow') {
      const p = sel !== null ? livePose.get(sel) : undefined;
      if (p && store.citizens[sel!]?.alive) s.goal.set(p.pos.x, p.pos.y + .32, p.pos.z);
      else if (sel !== null && store.citizens[sel] && !store.citizens[sel].alive) useViewStore.setState({ cameraMode: 'center' });
    }

    // held keys / on-screen pad
    const h = nav.held;
    if (h.size) {
      const sp = (nav.fast ? 2.4 : 1) * dt, f = { fx: -Math.sin(s.yaw), fz: -Math.cos(s.yaw), rx: Math.cos(s.yaw), rz: -Math.sin(s.yaw) };
      let mx = 0, mz = 0;
      if (h.has('up')) { mx += f.fx; mz += f.fz; } if (h.has('down')) { mx -= f.fx; mz -= f.fz; } if (h.has('right')) { mx += f.rx; mz += f.rz; } if (h.has('left')) { mx -= f.rx; mz -= f.rz; }
      if (mx || mz) { if (mode === 'follow') { useViewStore.setState({ cameraMode: 'center' }); s.lastMode = 'center'; } const v = Math.max(s.dist * .8, 2.2) * sp; s.goal.x += mx * v; s.goal.z += mz * v; }
      if (h.has('rotL')) s.yawG += 1.7 * sp / (nav.fast ? 2.4 : 1) * (nav.fast ? 1.6 : 1);
      if (h.has('rotR')) s.yawG -= 1.7 * sp / (nav.fast ? 2.4 : 1) * (nav.fast ? 1.6 : 1);
      if (h.has('tiltUp')) s.pitchG = Math.min(1.45, s.pitchG + 1.1 * dt); if (h.has('tiltDown')) s.pitchG = Math.max(.12, s.pitchG - 1.1 * dt);
      if (h.has('zoomIn')) s.distG = Math.max(1.6, s.distG * Math.exp(-1.3 * dt)); if (h.has('zoomOut')) s.distG = Math.min(span * 2.8, s.distG * Math.exp(1.3 * dt));
    }
    if (nav.zoomPending !== 1) { s.distG = THREE.MathUtils.clamp(s.distG * nav.zoomPending, 1.6, span * 2.8); nav.zoomPending = 1; }
    const lim = span * .62; s.goal.x = THREE.MathUtils.clamp(s.goal.x, -lim, lim); s.goal.z = THREE.MathUtils.clamp(s.goal.z, -lim, lim);

    // smoothing: wide shots glide, close shots track tightly; long hops pull the lens back for a "swoop"
    const gap = s.focus.distanceTo(s.goal), rate = THREE.MathUtils.lerp(10, 3.2, sm(gap, .6, 7));
    s.focus.lerp(s.goal, 1 - Math.exp(-dt * rate));
    const swoop = mode === 'overview' ? 0 : THREE.MathUtils.clamp(gap * .5, 0, span * .45);
    const ka = 1 - Math.exp(-dt * 10);
    s.yaw += wrap(s.yawG - s.yaw) * ka; s.pitch += (s.pitchG - s.pitch) * ka; s.dist += (s.distG + swoop - s.dist) * (1 - Math.exp(-dt * 7));

    // building occlusion: shorten only the *rendered* distance (never the stored one) so it recovers by itself
    const cp = Math.cos(s.pitch), dirx = Math.sin(s.yaw) * cp, diry = Math.sin(s.pitch), dirz = Math.cos(s.yaw) * cp;
    if (mode !== 'overview' && occluders.size && s.frame % 2 === 0) {
      ray.set(s.focus, V.set(dirx, diry, dirz)); ray.near = .05; ray.far = s.dist;
      const hit = ray.intersectObjects([...occluders], false)[0];
      const want = hit ? Math.max(.22, (hit.distance - .18) / s.dist) : 1;
      s.occl += (want - s.occl) * (1 - Math.exp(-dt * (want < s.occl ? 16 : 2.4)));
    } else if (mode === 'overview') s.occl += (1 - s.occl) * (1 - Math.exp(-dt * 6));
    const d = s.dist * s.occl;
    camera.position.set(s.focus.x + dirx * d, s.focus.y + diry * d, s.focus.z + dirz * d);
    const floor = groundHeightAt(camera.position.x, camera.position.z) + .25; if (camera.position.y < floor) camera.position.y = floor;
    camera.lookAt(s.focus);
    (camera as THREE.PerspectiveCamera).near = THREE.MathUtils.clamp(d * .02, .03, .6); (camera as THREE.PerspectiveCamera).updateProjectionMatrix();
  });
  return null;
}
