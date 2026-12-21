import { useWorldStore } from './store.ts';
import type { WorldStateDTO } from './types';

interface SharedPreview { id: string; savedAt: number; state: WorldStateDTO }
const MAX_PREVIEW_AGE = 24 * 60 * 60_000;

export function applySharedPreview(worldId: string, preview: SharedPreview): boolean {
  const current = useWorldStore.getState();
  const data = preview?.state;
  if (preview?.id !== worldId || current.worldId !== worldId || current.connectionStatus === 'open' ||
      !Number.isFinite(preview.savedAt) || Date.now() - preview.savedAt > MAX_PREVIEW_AGE ||
      !data?.map || !Number.isInteger(data.tick) || !Array.isArray(data.citizens) || !Array.isArray(data.settlements) ||
      (current.map && current.previewSavedAt === null) || (current.map && data.tick < current.tick)) return false;
  current.applySnapshot(data.tick, data.map, data.citizens, data.settlements, data, preview.savedAt);
  return true;
}

export function loadSharedPreview(worldId: string, signal: AbortSignal) {
  if (worldId !== import.meta.env.VITE_WORLD_ID) return;
  // Race the build-time static asset and the regularly refreshed CDN cache.
  for (const path of ['/world-preview.json', '/api/world-preview']) {
    void fetch(path, { signal }).then(async res => {
      if (res.ok && !signal.aborted) applySharedPreview(worldId, await res.json());
    }).catch(() => { /* Live state and local cache remain available. */ });
  }
}
