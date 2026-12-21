/** Shared, framework-free input state for the camera: keyboard + on-screen pad write here, the rig reads it. */
export type NavCmd = 'up' | 'down' | 'left' | 'right' | 'rotL' | 'rotR' | 'zoomIn' | 'zoomOut' | 'tiltUp' | 'tiltDown';
export const nav = { held: new Set<NavCmd>(), fast: false, dragged: false, dragEnd: 0, zoomPending: 1 };
export const navHold = (c: NavCmd, on: boolean) => { if (on) nav.held.add(c); else nav.held.delete(c); };
export const navZoom = (factor: number) => { nav.zoomPending *= factor; };
/** true right after a mouse drag so the click that ends it does not also select something */
export const wasDrag = () => nav.dragged && performance.now() - nav.dragEnd < 160;

export const KEYMAP: Record<string, NavCmd> = {
  w: 'up', arrowup: 'up', s: 'down', arrowdown: 'down', a: 'left', arrowleft: 'left', d: 'right', arrowright: 'right',
  q: 'rotL', e: 'rotR', '=': 'zoomIn', '+': 'zoomIn', '-': 'zoomOut', _: 'zoomOut', pageup: 'tiltUp', pagedown: 'tiltDown',
};
