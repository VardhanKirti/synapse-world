import type { WorldStateDTO } from './types';

const KEY = 'synapse-world-preview-v1';
const MAX_AGE = 15 * 60_000;
const WRITE_INTERVAL = 60_000;
let lastWrite = 0;
let lastWorld: string | null = null;
let lastTick = -1;

export function readWorldCache(id: string): WorldStateDTO | null {
  try {
    const entry = JSON.parse(localStorage.getItem(KEY) ?? 'null');
    if (entry?.id === id && Date.now() - entry.savedAt < MAX_AGE && entry.state?.map && Array.isArray(entry.state.citizens)) {
      lastWorld = id;
      lastTick = entry.state.tick;
      return entry.state;
    }
  } catch { /* Storage can be unavailable in private or restricted browsers. */ }
  return null;
}

export function saveWorldCache(id: string, state: WorldStateDTO) {
  const now = Date.now();
  if (lastWorld === id && state.tick < lastTick) return;
  if (lastWorld === id && now - lastWrite < WRITE_INTERVAL) return;
  try {
    localStorage.setItem(KEY, JSON.stringify({ id, savedAt: now, state }));
    lastWorld = id;
    lastTick = state.tick;
    lastWrite = now;
  } catch { /* The live world works even when storage is full or disabled. */ }
}
