import { create } from "zustand";
import type { CitizenDTO, TileMapDTO, SettlementDTO, PlaceDTO, ChatMessage, ReportDTO, Extras, CitizenDelta, StreamMessage } from "./types";

export type ConnectionStatus = "connecting" | "open" | "closed" | "error";

type LiveCitizen = CitizenDTO & { action: string | null };

export interface WorldEvent {
  seq: number;
  tick: number;
  kind: string;
  payload: Record<string, unknown>;
}

const MAX_EVENT_LOG = 100;

interface WorldStore {
  worldId: string | null;
  tick: number;
  map: TileMapDTO | null;
  citizens: Record<number, LiveCitizen>;
  settlements: SettlementDTO[];
  selectedCitizenId: number | null;
  connectionStatus: ConnectionStatus;
  previewSavedAt: number | null;
  events: WorldEvent[];
  places: PlaceDTO[];
  roads: number[][];
  chat: ChatMessage[];
  reports: ReportDTO[];

  setWorldId: (id: string) => void;
  setConnectionStatus: (status: ConnectionStatus) => void;
  applySnapshot: (tick: number, map: TileMapDTO, citizens: CitizenDTO[], settlements: SettlementDTO[], extras?: Extras, previewSavedAt?: number) => void;

  applyCitizenDeltas: (tick: number, citizens: CitizenDelta[]) => void;
  appendEvents: (events: WorldEvent[]) => void;
  selectCitizen: (id: number | null) => void;
}

export const useWorldStore = create<WorldStore>((set) => ({
  worldId: null,
  tick: 0,
  map: null,
  citizens: {},
  settlements: [],
  selectedCitizenId: null,
  connectionStatus: "connecting",
  previewSavedAt: null,
  events: [],
  places: [],
  roads: [],
  chat: [],
  reports: [],

  setWorldId: (id) => set((state) => state.worldId === id ? state : {
    worldId: id, tick: 0, map: null, citizens: {}, settlements: [], selectedCitizenId: null,
    events: [], places: [], roads: [], chat: [], reports: [], connectionStatus: "connecting", previewSavedAt: null,
  }),
  setConnectionStatus: (status) => set({ connectionStatus: status }),

  applySnapshot: (tick, map, citizens, settlements, extras, previewSavedAt) =>
    set((state) => {
      // The server nests the life-system fields under `life`; flatten them so the UI reads c.heat, c.stress ...
      const flat = (c: CitizenDTO) => ({ ...c, ...((c.life ?? {}) as object), action: c.decision?.action ?? null }) as LiveCitizen;
      const chat = extras?.chat
        ? [...new Map([...state.chat, ...extras.chat].map((m) => [m.id, m])).values()].sort((a, b) => a.id - b.id).slice(-300)
        : state.chat;
      return {
        tick,
        previewSavedAt: previewSavedAt ?? null,
        map,
        settlements,
        places: extras?.places ?? state.places,
        roads: extras?.roads ?? state.roads,
        reports: extras?.reports ?? state.reports,
        chat,
        citizens: Object.fromEntries(citizens.map((c) => [c.id, flat(c)])),
      };
    }),

  applyCitizenDeltas: (tick, citizens) =>
    set((state) => {
      const next = { ...state.citizens };
      for (const delta of citizens) {
        const prior = next[delta.id];
        if (prior) {
          const { id: _id, ...vit } = delta;
          next[delta.id] = { ...prior, ...(vit as object), pos: delta.pos, alive: delta.alive, action: delta.action } as LiveCitizen;
        } else {
          // A delta for a citizen with no snapshot yet (shouldn't normally
          // happen — snapshot always arrives first); fill a minimal
          // placeholder so rendering doesn't crash until the next snapshot.
          next[delta.id] = {
            id: delta.id,
            name: "",
            role: "",
            pos: delta.pos,
            alive: delta.alive,
            health: 0,
            hunger: 0,
            thirst: 0,
            energy: 0,
            credits: 0,
            decision: null,
            action: delta.action,
          };
        }
      }
      return { tick, citizens: next };
    }),

  appendEvents: (incoming) =>
    set((state) => {
      const said = incoming.filter((e) => e.kind === "chat" && !state.chat.some((m) => m.id === e.payload.id)).map((e): ChatMessage => ({
        id: e.payload.id as number, tick: e.tick, from: e.payload.from_id as number, to: e.payload.to_id as number,
        text: e.payload.text as string, sentiment: e.payload.sentiment as number, topic: (e.payload.topic as string) ?? "",
        source: (e.payload.source as "llm" | "fallback") ?? "llm", exchange: 0,
      }));
      return {
        events: incoming.length ? [...new Map([...state.events, ...incoming].map(e => [e.seq, e])).values()].sort((a,b) => a.seq-b.seq).slice(-MAX_EVENT_LOG) : state.events,
        chat: said.length ? [...state.chat, ...said].slice(-300) : state.chat,
      };
    }),

  selectCitizen: (id) => set({ selectedCitizenId: id }),
}));


/** Apply an ordered server frame to the current world. Return false for resync. */
export function receiveStreamMessage(worldId: string, message: StreamMessage): boolean {
  const state = useWorldStore.getState();
  if (state.worldId !== worldId) return true;
  if (message.type === "resync_required") return false;
  if (message.type === "snapshot") {
    if (state.previewSavedAt !== null || message.tick >= state.tick) {
      state.applySnapshot(message.tick, message.state.map, message.state.citizens, message.state.settlements, message.state);
    }
    return true;
  }
  if (message.tick > state.tick + 1) return false;
  if (message.tick > state.tick) state.applyCitizenDeltas(message.tick, message.citizens);
  state.appendEvents(message.events);
  return true;
}
