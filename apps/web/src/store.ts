import { create } from "zustand";
import type { CitizenDTO, TileMapDTO, SettlementDTO } from "./types";

export type ConnectionStatus = "connecting" | "open" | "closed" | "error";

type LiveCitizen = CitizenDTO & { action: string | null };

interface WorldStore {
  worldId: string | null;
  tick: number;
  map: TileMapDTO | null;
  citizens: Record<number, LiveCitizen>;
  settlements: SettlementDTO[];
  selectedCitizenId: number | null;
  connectionStatus: ConnectionStatus;

  setWorldId: (id: string) => void;
  setConnectionStatus: (status: ConnectionStatus) => void;
  applySnapshot: (tick: number, map: TileMapDTO, citizens: CitizenDTO[], settlements: SettlementDTO[]) => void;

  applyCitizenDeltas: (tick: number, citizens: Array<{ id: number; pos: number; alive: boolean; action: string | null }>) => void;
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

  setWorldId: (id) => set({ worldId: id }),
  setConnectionStatus: (status) => set({ connectionStatus: status }),

  applySnapshot: (tick, map, citizens, settlements) =>
    set({
      tick,
      map,
      settlements,
      citizens: Object.fromEntries(citizens.map((c) => [c.id, { ...c, action: c.decision?.action ?? null }])),
    }),

  applyCitizenDeltas: (tick, citizens) =>
    set((state) => {
      const next = { ...state.citizens };
      for (const delta of citizens) {
        const prior = next[delta.id];
        if (prior) {
          next[delta.id] = { ...prior, pos: delta.pos, alive: delta.alive, action: delta.action };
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

  selectCitizen: (id) => set({ selectedCitizenId: id }),
}));
