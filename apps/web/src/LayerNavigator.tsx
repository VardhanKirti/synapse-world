import { useRef, useState } from 'react';
import type { TileMapDTO, WorldStateDTO } from './types';
import { useWorldStore } from './store';
import { livePose } from './world3d/livePose';
import { useViewStore } from './world3d/viewStore';

const layers = {
  terrain: 'Relief', resources: 'Resources', paths: 'Trajectories', wealth: 'Wealth',
  crime: 'Crime', density: 'Population', happiness: 'Wellbeing',
};
export type Layer = keyof typeof layers;
type Site = { pos: number; value: number; detail: string };

function findSites(layer: Layer, map: TileMapDTO, snapshot?: WorldStateDTO) {
  const live = useWorldStore.getState();
  const sites = new Map<number, Site>();
  const counts = new Map<number, number>();
  function add(pos: number, value: number, detail: string) {
    const prior = sites.get(pos);
    sites.set(pos, { pos, value: value + (prior?.value ?? 0), detail });
    counts.set(pos, (counts.get(pos) ?? 0) + 1);
  }
  if (layer === 'resources') {
    map.stock.forEach((stock, pos) => {
      if (pos % 3 === 0 && stock > 0 && map.capacity[pos] > 0)
        add(pos, stock / map.capacity[pos], stock + ' units in stock');
    });
  } else if (layer === 'crime') {
    for (const report of snapshot ? snapshot.reports ?? [] : live.reports) add(report.pos, 1, 'reports');
  } else {
    for (const c of snapshot?.citizens ?? Object.values(live.citizens)) {
      if (!c.alive) continue;
      if (layer === 'wealth') add(c.pos, c.credits + Number(c.savings ?? c.life?.savings ?? 0), 'mean credits');
      if (layer === 'happiness') add(c.pos, 1000 - Number(c.stress ?? c.life?.stress ?? 0), 'wellbeing / 1000');
      if (layer === 'density') add(c.pos, 1, 'residents');
      if (layer === 'paths') {
        const steps = snapshot ? 0 : livePose.get(c.id)?.trail.length ?? 0;
        add(c.pos, steps, steps ? 'recorded trail points' : 'citizen location');
      }
    }
  }
  const ranked = [...sites.values()];
  if (layer === 'wealth' || layer === 'happiness')
    for (const site of ranked) site.value /= counts.get(site.pos)!;
  ranked.sort((a, b) => b.value - a.value || a.pos - b.pos);
  const distinct: Site[] = [];
  for (const site of ranked) {
    const x = site.pos % map.width, y = Math.floor(site.pos / map.width);
    if (distinct.every(p => Math.hypot(x - p.pos % map.width, y - Math.floor(p.pos / map.width)) >= 4))
      distinct.push(site);
    if (distinct.length === 5) break;
  }
  return distinct;
}

export function LayerNavigator({ map, snapshot, layer, onLayer }: {
  map: TileMapDTO; snapshot?: WorldStateDTO; layer: Layer; onLayer: (layer: Layer) => void;
}) {
  const [sites, setSites] = useState<Site[]>([]);
  const [index, setIndex] = useState(0);
  const panel = useRef<HTMLElement>(null);
  const current = sites[index];
  function revealMap() {
    if (window.matchMedia('(max-width: 760px)').matches)
      panel.current?.closest('.world-explorer')?.scrollIntoView({block: 'start'});
  }
  function visit(site: Site) {
    revealMap();
    useViewStore.getState().focusAt(site.pos % map.width + .5 - map.width / 2,
      Math.floor(site.pos / map.width) + .5 - map.height / 2);
  }
  function select(next: Layer) {
    onLayer(next);
    const targets = next === 'terrain' ? [] : findSites(next, map, snapshot);
    setSites(targets);
    setIndex(0);
    if (targets.length) visit(targets[0]);
    else { useViewStore.getState().setCameraMode('overview'); if (next === 'terrain') revealMap(); }
  }
  return <section ref={panel} className="layer-navigator" aria-label="Map layers">
    <h2>Explore the world</h2>
    <div className="layer-choices">{(Object.keys(layers) as Layer[]).map(id =>
      <button key={id} aria-pressed={layer === id} onClick={() => select(id)}>{layers[id]}</button>)}</div>
    <div className="layer-destination" aria-live="polite">
      <strong>{layer === 'terrain' ? 'Island overview' : layers[layer]}</strong>
      <small>{layer === 'terrain' ? 'Select a layer to visit its strongest signal.' : current ?
        [current.detail === 'citizen location' ? 'Citizen location - awaiting movement' :
          layer === 'resources' ? current.detail : Math.round(current.value) + ' ' + current.detail,
          'Tile ' + current.pos % map.width + ', ' + Math.floor(current.pos / map.width)].join(' / ') :
        layer === 'crime' ? 'No reported incidents in this view.' : 'No locations recorded in this view.'}</small>
      {['wealth', 'crime', 'density', 'happiness'].includes(layer) && current &&
        <span className="signal-scale">Low <i aria-hidden="true"/> High</span>}
      {sites.length > 1 && <button onClick={() => { const next = (index + 1) % sites.length; setIndex(next); visit(sites[next]); }}>
        Next location ({index + 1}/{sites.length}) &rarr;</button>}
    </div>
  </section>;
}
