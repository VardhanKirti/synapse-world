import test from "node:test";
import assert from "node:assert/strict";
import { receiveStreamMessage, useWorldStore } from "../src/store.ts";

test("new and branched worlds clear all prior world data", () => {
  const store = useWorldStore.getState();
  store.setWorldId("parent");
  useWorldStore.setState({
    tick: 10, selectedCitizenId: 2,
    chat: [{ id: 1, tick: 10, from: 1, to: 2, source: "llm", text: "parent", topic: "trade", sentiment: 0, exchange: 0 }],
    events: [{ seq: 1, tick: 10, kind: "chat", payload: {} }],
    roads: [[1, 2]],
  });
  store.setWorldId("parent");
  assert.equal(useWorldStore.getState().chat.length, 1);
  for (const id of ["branch", "new"]) {
    store.setWorldId(id);
    const state = useWorldStore.getState();
    assert.equal(state.worldId, id);
    assert.equal(state.tick, 0);
    assert.equal(state.selectedCitizenId, null);
    for (const values of [state.chat, state.events, state.roads, state.places, state.reports, state.settlements]) {
      assert.deepEqual(values, []);
    }
  }
});

test("socket gaps resynchronize, duplicates are harmless, and old-world frames are ignored", () => {
  const store = useWorldStore.getState();
  store.setWorldId("live");
  const snapshot = {
    tick: 5, version: 5, map: {width: 1,height: 1,terrain:[1],stock:[1],capacity:[1]},
    citizens: [], settlements: [], chat: [],
  };
  assert.equal(receiveStreamMessage("live",{type:"snapshot",tick:5,version:5,seq:0,state:snapshot}),true);
  assert.equal(receiveStreamMessage("live",{type:"delta",tick:7,version:7,events:[],citizens:[]}),false);
  const frame = {type:"delta" as const,tick:6,version:6,citizens:[],events:[{seq:1,tick:6,kind:"test",payload:{}}]};
  assert.equal(receiveStreamMessage("live",frame),true);
  assert.equal(receiveStreamMessage("live",frame),true);
  assert.equal(useWorldStore.getState().events.length,1);
  store.setWorldId("branch");
  assert.equal(receiveStreamMessage("live",frame),true);
  assert.equal(useWorldStore.getState().tick,0);
  assert.equal(receiveStreamMessage("branch",{type:"snapshot",tick:5,version:5,seq:0,state:snapshot}),true);
  assert.equal(useWorldStore.getState().tick,5);
  assert.equal(receiveStreamMessage("branch",{type:"resync_required"}),false);
});

