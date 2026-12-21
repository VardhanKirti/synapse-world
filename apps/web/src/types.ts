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
  home?: number;
  traits?: number[];
  inventory?: Record<string,number>;
  pos: number;
  alive: boolean;
  health: number;
  hunger: number;
  thirst: number;
  energy: number;
  credits: number;
  gender?: "m" | "f";
  heat?: number; stress?: number; reputation?: number; skill?: number;
  wound_until?: number; in_care_until?: number; jailed_until?: number; wanted?: boolean;
  workplace?: number | null; debt?: number; crimes?: number; death_cause?: string; killed_by?: number | null;
  thought?: string; thought_tick?: number; starving?: number; parched?: number; exposed?: number;
  relations?: Record<string, [number, number, number, number]>; // other id -> [affinity, trust, familiarity, last tick]
  news?: Array<Record<string, unknown>>;
  life?: Record<string, unknown>;
  ambition?: string; career_goal?: string; savings_target?: number; savings?: number; loyalty?: number; days_unemployed?: number; daily_earnings?: number;
  purpose?: string | null; wounded?: boolean; jailed?: boolean; carried_by?: number | null;
  decision: { action: string; purpose: string; score: number; source: string; reason: string; tick?:number; alternatives?:[string,number][] } | null;
}

export interface PlaceDTO { id: number; kind: string; name: string; pos: number; settlement_id: number; owner_id?: number | null; revenue?: number }
export interface ChatMessage {
  id: number; tick: number; from: number; to: number; text: string; sentiment: number; topic: string;
  source: "llm" | "fallback"; exchange: number; bond?: number;
}
export interface ReportDTO { id: number; tick: number; kind: string; victim: number; suspect: number | null; pos: number; status: string; officer: number | null; amount: number }
export interface Extras { places?: PlaceDTO[]; roads?: number[][]; chat?: ChatMessage[]; reports?: ReportDTO[] }

export interface SettlementDTO {
  id: number;
  name: string;
  pos: number;
  storage: Record<string, number>;
  integrity: number;
  prices?: Record<string, number>; treasury?: number; policy?: Record<string, number>;
}

export interface WorldStateDTO {
  tick: number;
  version: number;
  map: TileMapDTO;
  citizens: CitizenDTO[];
  settlements: SettlementDTO[];
  places?: PlaceDTO[];
  roads?: number[][];
  chat?: ChatMessage[];
  reports?: ReportDTO[];
}

export interface CitizenDelta {
  id: number;
  pos: number;
  alive: boolean;
  action: string | null;
  purpose?: string | null;
  health?: number; hunger?: number; thirst?: number; energy?: number; heat?: number; stress?: number;
  reputation?: number; credits?: number; wounded?: boolean; wound_until?: number; jailed?: boolean; wanted?: boolean;
  carried_by?: number | null;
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


