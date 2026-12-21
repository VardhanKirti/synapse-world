import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import type { CamHandle } from './CameraRig3D';
import { useWorldStore } from '../store';
import type { SettlementDTO, TileMapDTO } from '../types';
import { AGENT_COLORS } from './heightField';
import { livePose } from './livePose';
import { useViewStore } from './viewStore';

const BIOME = ['#3d6f7d', '#6f8f4c', '#3f6244', '#8a8e8a', '#b3a15f'];
const PX = 4;

/** Island chart: terrain, settlements, live citizens and the camera's view cone.
 * Click anywhere to centre the camera there. Redrawn at ~8 Hz, outside React. */
export function Minimap({ map, settlements, controls }: { map: TileMapDTO; settlements: SettlementDTO[]; controls: React.RefObject<CamHandle | null> }) {
  const canvas = useRef<HTMLCanvasElement>(null), base = useRef<HTMLCanvasElement | null>(null);
  const W = map.width * PX, H = map.height * PX;
  useEffect(() => {
    const c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d')!;
    map.terrain.forEach((t, i) => { g.fillStyle = BIOME[t] ?? '#777'; g.fillRect((i % map.width) * PX, Math.floor(i / map.width) * PX, PX, PX); });
    const shade = g.createLinearGradient(0, 0, W, H); shade.addColorStop(0, 'rgba(255,255,255,.08)'); shade.addColorStop(1, 'rgba(0,0,0,.18)'); g.fillStyle = shade; g.fillRect(0, 0, W, H);
    base.current = c;
  }, [map, W, H]);
  useEffect(() => {
    const id = window.setInterval(() => {
      const cv = canvas.current, b = base.current; if (!cv || !b) return; const g = cv.getContext('2d')!, st = useWorldStore.getState();
      g.clearRect(0, 0, W, H); g.drawImage(b, 0, 0);
      const toX = (x: number) => (x + map.width / 2) * PX, toY = (z: number) => (z + map.height / 2) * PX;
      for (const s of settlements) { const x = s.pos % map.width * PX + PX / 2, y = Math.floor(s.pos / map.width) * PX + PX / 2; g.fillStyle = '#f4ead0'; g.strokeStyle = '#2a2a24'; g.lineWidth = 1.5; g.beginPath(); g.rect(x - 4, y - 4, 8, 8); g.fill(); g.stroke(); }
      for (const [cid, p] of livePose) { const c = st.citizens[cid]; g.fillStyle = cid === st.selectedCitizenId ? '#fff4b0' : AGENT_COLORS[c?.role ?? ''] ?? '#efe2ad'; g.strokeStyle = '#1b1d1a'; g.lineWidth = 1; g.beginPath(); g.arc(toX(p.pos.x), toY(p.pos.z), cid === st.selectedCitizenId ? 3.6 : 2.2, 0, 7); g.fill(); g.stroke(); }
      const ctl = controls.current; if (ctl) {
        const cam = ctl.object, t = ctl.target, dir = new THREE.Vector3().subVectors(t, cam.position).setY(0).normalize(), reach = Math.min(70, cam.position.distanceTo(t) * 1.15) * PX, a = Math.atan2(dir.z, dir.x), fov = .75;
        const cx = toX(cam.position.x), cy = toY(cam.position.z);
        g.fillStyle = 'rgba(255,244,190,.18)'; g.strokeStyle = 'rgba(255,244,190,.9)'; g.lineWidth = 1.2; g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx + Math.cos(a - fov / 2) * reach, cy + Math.sin(a - fov / 2) * reach); g.lineTo(cx + Math.cos(a + fov / 2) * reach, cy + Math.sin(a + fov / 2) * reach); g.closePath(); g.fill(); g.stroke();
        g.fillStyle = '#fff4be'; g.beginPath(); g.arc(cx, cy, 3, 0, 7); g.fill();
      }
    }, 125);
    return () => window.clearInterval(id);
  }, [map, settlements, controls, W, H]);
  const click = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    useViewStore.getState().focusAt((e.clientX - r.left) / r.width * map.width - map.width / 2, (e.clientY - r.top) / r.height * map.height - map.height / 2);
  };
  return <div className="scene-minimap"><div className="eyebrow">Island chart</div><canvas ref={canvas} width={W} height={H} onClick={click} aria-label="Island chart: click to inspect a spot" /></div>;
}
