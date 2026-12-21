// Offline harness: seeds the world store with a synthetic 96×96 island so the renderer can be exercised
// without the API/Postgres. Not part of the production bundle (only index.html is built).
import { createRoot } from 'react-dom/client';
import './index.css'; import './world-polish.css';
import { useWorldStore } from './store';
import { WorldScene3D } from './world3d/WorldRenderer';

const W = 96, H = 96, rnd = (i: number, s: number) => { const v = Math.sin(i * 12.9898 + s * 78.233) * 43758.5453; return v - Math.floor(v); };
const noise = (x: number, y: number, c: number, s: number) => { const gx = Math.floor(x / c), gy = Math.floor(y / c), fx = x / c - gx, fy = y / c - gy, h = (a: number, b: number) => rnd(a * 131 + b, s), m = (a: number, b: number, t: number) => a + (b - a) * (t * t * (3 - 2 * t)); return m(m(h(gx, gy), h(gx + 1, gy), fx), m(h(gx, gy + 1), h(gx + 1, gy + 1), fx), fy); };
const terrain = Array.from({ length: W * H }, (_, i) => { const x = i % W, y = Math.floor(i / W), e = noise(x, y, 8, 1) * 100 - Math.hypot(x - W / 2, y - H / 2) * .35 + 14, m = noise(x, y, 6, 2) * 100; return e < 22 ? 0 : e > 80 ? 3 : m > 64 ? 2 : m > 48 && m < 56 ? 4 : 1; });
const centers = [[W / 4, H / 2], [3 * W / 4, H / 2], [W / 2, 3 * H / 4]].map(([x, y]) => Math.round(y) * W + Math.round(x));
centers.forEach(c => { for (let dy = -3; dy <= 3; dy++) for (let dx = -3; dx <= 3; dx++) terrain[c + dy * W + dx] = 1; });
for (let x = W / 4; x <= 3 * W / 4; x++) terrain[H / 2 * W + x] = 1;
const roles = ['gatherer', 'builder', 'trader', 'scout', 'mediator', 'steward', 'teacher', 'student', 'lawyer', 'shopkeeper', 'chef', 'banker'], acts = ['gather', 'rest', 'repair', 'sell', 'explore', 'eat'];
const citizens = Array.from({ length: 60 }, (_, id) => ({ id, name: `Citizen ${id}`, role: roles[id % 6], pos: centers[id % 3] + (id % 5 - 2) + (id % 4 - 2) * W, alive: true, health: 900, hunger: 100, thirst: 100, energy: 800, credits: 50, decision: null, action: acts[id % 6] as string | null }));
useWorldStore.getState().applySnapshot(0, { width: W, height: H, terrain, stock: terrain.map(() => 5), capacity: terrain.map(() => 10) }, citizens, centers.map((pos, id) => ({ id, name: ['Northmere', 'Ashford', 'Highcrest'][id], pos, storage: {}, integrity: 1000 })));
setInterval(() => { const s = useWorldStore.getState(); s.applyCitizenDeltas(s.tick + 1, Object.values(s.citizens).map(c => { const r = Math.random(); let p = c.pos + (r < .25 ? 1 : r < .5 ? -1 : r < .75 ? W : -W); if (terrain[p] === 0 || p < 0 || p >= W * H) p = c.pos; return { id: c.id, pos: Math.random() < .5 ? p : c.pos, alive: true, action: acts[(c.id + s.tick) % 6] }; })); }, 900);
createRoot(document.getElementById('root')!).render(<WorldScene3D />);
