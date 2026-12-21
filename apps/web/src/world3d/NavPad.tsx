import { navHold, navZoom, type NavCmd } from './navigation';
import { useViewStore } from './viewStore';

/** On-screen navigation: hold a button to keep moving. Mirrors the WASD / Q E / + − keys. */
function Hold({ cmd, label, title, className }: { cmd: NavCmd; label: string; title: string; className?: string }) {
  const on = (v: boolean) => () => navHold(cmd, v);
  return <button className={className} title={title} aria-label={title} onPointerDown={e => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); on(true)(); }} onPointerUp={on(false)} onPointerCancel={on(false)} onLostPointerCapture={on(false)}>{label}</button>;
}

export function NavPad() {
  const home = () => useViewStore.getState().setCameraMode('overview');
  return <div className="nav-pad" role="group" aria-label="Map navigation">
    <div className="np-dpad">
      <Hold cmd="up" label="▲" title="Move forward (W)" className="np-u" />
      <Hold cmd="left" label="◀" title="Move left (A)" className="np-l" />
      <button className="np-c" title="Back to island overview (H)" aria-label="Island overview" onClick={home}>⌂</button>
      <Hold cmd="right" label="▶" title="Move right (D)" className="np-r" />
      <Hold cmd="down" label="▼" title="Move back (S)" className="np-d" />
    </div>
    <div className="np-side">
      <Hold cmd="rotL" label="⟲" title="Rotate left (Q)" /><Hold cmd="rotR" label="⟳" title="Rotate right (E)" />
      <Hold cmd="tiltUp" label="⤒" title="Look from higher (Page Up)" /><Hold cmd="tiltDown" label="⤓" title="Look from lower (Page Down)" />
      <button title="Zoom in (+)" aria-label="Zoom in" onClick={() => navZoom(.7)}>＋</button><button title="Zoom out (−)" aria-label="Zoom out" onClick={() => navZoom(1.4)}>－</button>
    </div>
    <small>Drag to move · right-drag rotate · wheel zoom · double-click to fly there</small>
  </div>;
}
