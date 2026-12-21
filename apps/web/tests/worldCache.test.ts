import test from 'node:test';
import assert from 'node:assert/strict';
import { readWorldCache, saveWorldCache } from '../src/worldCache.ts';

test('cached previews are scoped to the selected world and expire after 15 minutes', () => {
  let stored: string | null = null;
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: () => stored, setItem: (_key: string, value: string) => { stored = value; } },
  });
  const state = { tick: 10, version: 10, map: { width: 1, height: 1, terrain: [1], stock: [1], capacity: [1] }, citizens: [], settlements: [] };
  saveWorldCache('world-a', state);
  assert.deepEqual(readWorldCache('world-a'), state);
  assert.equal(readWorldCache('world-b'), null);
  saveWorldCache('world-a', { ...state, tick: 9 });
  assert.equal(readWorldCache('world-a')?.tick, 10);
  const entry = JSON.parse(stored!);
  stored = JSON.stringify({ ...entry, savedAt: Date.now() - 15 * 60_000 });
  assert.equal(readWorldCache('world-a'), null);
});
