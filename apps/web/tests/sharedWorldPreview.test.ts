import test from 'node:test';
import assert from 'node:assert/strict';
import { applySharedPreview } from '../src/sharedWorldPreview.ts';
import { receiveStreamMessage, useWorldStore } from '../src/store.ts';
import { makePreview } from '../scripts/world-preview.mjs';

const map = { width: 1, height: 1, terrain: [1], stock: [1], capacity: [1] };
const state = { tick: 12, version: 12, map, citizens: [], settlements: [] };

test('a shared checkpoint is replaced by the authoritative socket snapshot', () => {
  useWorldStore.getState().setWorldId('public-world');
  assert.equal(applySharedPreview('public-world', { id: 'other-world', savedAt: Date.now(), state }), false);
  assert.equal(applySharedPreview('public-world', { id: 'public-world', savedAt: Date.now() - 25 * 3600_000, state }), false);
  assert.equal(applySharedPreview('public-world', { id: 'public-world', savedAt: Date.now(), state }), true);
  assert.equal(useWorldStore.getState().tick, 12);
  assert.notEqual(useWorldStore.getState().previewSavedAt, null);
  const live = { ...state, tick: 13, version: 13 };
  assert.equal(receiveStreamMessage('public-world', { type: 'snapshot', tick: 13, version: 13, seq: 0, state: live }), true);
  assert.equal(useWorldStore.getState().previewSavedAt, null);
  assert.equal(applySharedPreview('public-world', { id: 'public-world', savedAt: Date.now(), state }), false);
  assert.equal(useWorldStore.getState().tick, 13);
});

test('public preview omits private simulation internals and retains scene layout', () => {
  const preview = makePreview('public-world', { ...state, chat: [{ text: 'internal' }], reports: [{}], roads: [[1, 2]], citizens: [{ id: 1, name: 'Citizen', pos: 1, alive: true, life: { gender: 'f', relations: {} }, decision: { reason: 'hidden' } }] });
  assert.deepEqual(preview.state.roads, [[1, 2]]);
  assert.equal(preview.state.citizens[0].gender, 'f');
  assert.equal(preview.state.citizens[0].decision, null);
  assert.equal('chat' in preview.state, false);
  assert.equal('reports' in preview.state, false);
  assert.equal('life' in preview.state.citizens[0], false);
});
