/** Subset of the snapshot shape (synapse_domain.serialize.to_dict) that the
 * UI actually reads. Kept hand-written and minimal rather than generated,
 * matching the backend's own "no abstraction before it's earned" stance. */

export const Terrain = {
  WATER: 0,
  GRASS: 1,
  FOREST: 2,
  ROCK: 3,
  FERTILE: 4,
} as const;

export interface TileMapDTO {
  width: number;
  height: number;
  terrain: number[];
  stock: number[];
  capacity: number[];
}

export interface CitizenDTO {
  id: number;
  name: string;
  role: string;
  pos: number;
  alive: boolean;
  health: number;
  hunger: number;
  thirst: number;
  energy: number;
  credits: number;
  decision: { action: string; purpose: string; score: number; source: string; reason: string } | null;
}

export interface SettlementDTO {
  id: number;
  name: string;
  pos: number;
  storage: Record<string, number>;
  integrity: number;
}

export interface WorldStateDTO {
  tick: number;
  version: number;
  map: TileMapDTO;
  citizens: CitizenDTO[];
  settlements: SettlementDTO[];
}

export interface CitizenDelta {
  id: number;
  pos: number;
  alive: boolean;
  action: string | null;
}

export interface SnapshotMessage {
  type: "snapshot";
  tick: number;
  seq: number;
  version: number;
  state: WorldStateDTO;
}

export interface DeltaMessage {
  type: "delta";
  tick: number;
  version: number;
  events: Array<{ seq: number; tick: number; kind: string; payload: Record<string, unknown> }>;
  citizens: CitizenDelta[];
}

export interface ResyncMessage {
  type: "resync_required";
}

export type StreamMessage = SnapshotMessage | DeltaMessage | ResyncMessage;
