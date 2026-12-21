import { useEffect, useRef } from 'react';
import { useWorldStore } from './store';

const colors = ['#3d6f7d', '#6f8f4c', '#3f6244', '#8a8e8a', '#b3a15f'];

/** A lightweight view of the real world while the 3D renderer loads. */
export function WorldPreview() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const map = useWorldStore(s => s.map);
  const citizens = useWorldStore(s => s.citizens);
  const settlements = useWorldStore(s => s.settlements);
  const tick = useWorldStore(s => s.tick);
  const connection = useWorldStore(s => s.connectionStatus);
  const savedAt = useWorldStore(s => s.previewSavedAt);

  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx || !map) return;
    const scale = 4;
    map.terrain.forEach((terrain, i) => {
      ctx.fillStyle = colors[terrain] ?? '#777';
      ctx.fillRect(i % map.width * scale, Math.floor(i / map.width) * scale, scale, scale);
    });
    for (const settlement of settlements) {
      ctx.fillStyle = '#f4ead0';
      ctx.fillRect(settlement.pos % map.width * scale - 2, Math.floor(settlement.pos / map.width) * scale - 2, 8, 8);
    }
    ctx.fillStyle = '#fff3b0';
    for (const citizen of Object.values(citizens)) {
      if (citizen.alive) ctx.fillRect(citizen.pos % map.width * scale + 1, Math.floor(citizen.pos / map.width) * scale + 1, 3, 3);
    }
  }, [map, citizens, settlements]);

  return <div className="map-wrap scene-loading world-preview" role="status">
    {map && <canvas ref={canvas} width={map.width * 4} height={map.height * 4} aria-label="Civilization overview" />}
    <p>{map ? `${connection === 'open' ? 'Live overview' : savedAt !== null ? 'Saved checkpoint' : 'Last available world'} · Tick ${tick} · Preparing 3D view…` : 'Connecting to the civilization…'}</p>
  </div>;
}
