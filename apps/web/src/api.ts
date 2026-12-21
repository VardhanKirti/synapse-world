/** Typed client for the Synapse World API (apps/api). One file, no
 * generated SDK — the surface is small enough in Phase 2 that a generator
 * would be more ceremony than it saves. */

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
export const API_BASE: string = BASE_URL;

export interface WorldSummary {
  id: string;
  scenario_id: string;
  seed: number;
  status: string;
  tick: number;
  version: number;
  created_at: string;
  speed: number;
  ai_mode: string;
  memory_enabled: boolean;
}

export interface MetricsOut {
  tick: number;
  alive: number;
  population: number;
  survival_pct: number;
  avg_health_pct: number;
  food_total: number;
  water_total: number;
  wood_total: number;
  storage_food: number;
  storage_water: number;
  gini: number | null;
  avg_integrity_pct: number;
}

export interface BudgetProviderStatus {
  provider: string;
  attempts_today: number;
  daily_cap: number;
  reserved_tokens_today: number;
  daily_token_cap: number;
  enabled: boolean;
}

export interface BudgetOut {
  providers: BudgetProviderStatus[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body != null) headers.set("Content-Type", "application/json");
  if (init?.method === "POST") {
    const token = sessionStorage.getItem("synapse-mutation-token");
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
  });
  if (res.status === 401 && init?.method === "POST") {
    const token = window.prompt("Enter your Synapse World access token");
    if (token && token !== sessionStorage.getItem("synapse-mutation-token")) {
      sessionStorage.setItem("synapse-mutation-token", token);
      return request<T>(path, init);
    }
  }
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`${init?.method ?? "GET"} ${path} -> ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string }>("/health"),
  scenarios: () => request<Record<string, unknown>>("/scenarios"),
  createWorld: (scenario_id: string, seed?: number, population?: number, ai_mode: "rule" | "hybrid" = "hybrid", memory_enabled = true) =>
    request<WorldSummary>("/worlds", {
      method: "POST",
      body: JSON.stringify({ scenario_id, seed, population, ai_mode, memory_enabled }),
    }),
  getWorld: (id: string) => request<WorldSummary>(`/worlds/${id}`),
  getMetrics: (id: string) => request<MetricsOut>(`/worlds/${id}/metrics`),
  getBudget: () => request<BudgetOut>("/budget"),
  submitCommand: (id: string, kind: string, params: Record<string, unknown>, idempotencyKey: string) =>
    request<{ command_id: string; status: string }>(`/worlds/${id}/commands`, {
      method: "POST",
      body: JSON.stringify({ kind, params, idempotency_key: idempotencyKey }),
    }),
  streamUrl: (id: string) => `${BASE_URL.replace(/^http/, "ws")}/worlds/${id}/stream`,
};

export interface Research { memories: {citizen_id:number; tick:number; text:string; kind:string}[]; links:{source:number;target:number;trades:number}[] }
export interface Experiment {scenario:string; seed:number; population:number; ticks:number; results: (MetricsOut & {policy:string; p95_ms:number; ticks_per_second:number; rejected_commands:number; state_hash:string})[]}
export const researchApi = {
  state: (id:string) => request<import('./types').WorldStateDTO>(`/worlds/${id}/state`),
  research: (id:string) => request<Research>(`/worlds/${id}/research`),
  speed: (id:string,speed:number) => request<WorldSummary>(`/worlds/${id}/speed?speed=${speed}`,{method:"POST"}),
  pause: (id:string,paused:boolean) => request<WorldSummary>(`/worlds/${id}/status?paused=${paused}`,{method:'POST'}),
  compare: (scenario:string,seed:number,population:number,ticks:number) => request<Experiment>(`/experiments/compare?${new URLSearchParams({scenario,seed:String(seed),population:String(population),ticks:String(ticks)})}`),
};
export const timelineApi = {
  labels: (id:string) => request<Record<number,string>>(`/worlds/${id}/checkpoint-labels`),
  pin: (id:string,tick:number,label:string) => request<{tick:number;label:string}>(`/worlds/${id}/checkpoints/${tick}/pin?${new URLSearchParams({label})}`,{method:"POST"}),
  checkpoints: (id:string) => request<number[]>(`/worlds/${id}/checkpoints`),
  checkpoint: (id:string,tick:number) => request<import('./types').WorldStateDTO>(`/worlds/${id}/checkpoints/${tick}`),
  branch: (id:string,tick:number) => request<WorldSummary>(`/worlds/${id}/checkpoints/${tick}/branch`,{method:'POST'}),
};
export interface RecallResult {query:string; latency_ms:number; semantic_available:boolean; memories:{citizen_id:number;tick:number;text:string;kind:string;source_event_seq:number|null}[]}
export const recallApi = (worldId:string,citizenId:number,q:string) => request<RecallResult>(`/worlds/${worldId}/citizens/${citizenId}/recall?${new URLSearchParams({q})}`);

export interface IntelligenceMetrics {
  attempts:number; providers:{provider:string;attempts:number;committed:number;failed:number;reserved:number;reserved_tokens:number;settlement_p95_ms:number|null}[];
  memory:{kind:string;count:number;embedded:number}[]; directives:Record<string,number>;
  recent_attempts:{provider:string;status:string;category:string;reserved_tokens:number;reserved_at:string;settlement_ms:number|null}[];
}
export interface AgentTrace {
  events:{seq:number;tick:number;kind:string;payload:Record<string,unknown>}[];
  proposals:{id:string;status:string;tick:number|null;params:Record<string,unknown>;error:string|null}[];
  memories:{id:string;kind:string;tick:number;text:string;source_event_seq:number|null}[];
}
export interface SuiteRun extends MetricsOut {policy:string;seed:number;series:MetricsOut[];p95_ms:number;ticks_per_second:number;plan_failures:number;trades:number;rejected_commands:number;conservation_violations:number;state_hash:string}
export interface ExperimentSuite {scenario:string;seed:number;seed_count:number;population:number;ticks:number;runs:SuiteRun[];summaries:{policy:string;runs:number;metrics:Record<string,{mean:number;std:number}>}[]}
export interface ContractEvaluation {cases:{name:string;expected:boolean;accepted:boolean;passed:boolean;latency_ms:number}[];passed:number;total:number;unsafe_acceptances:number;p95_ms:number|null}
export interface RetrievalEvaluation {cases:{citizen_id:number;query:string;relevant:number;corpus_size:number;retrieval:{recall_at_5:number;precision_at_5:number;mrr:number};recency:{recall_at_5:number;precision_at_5:number;mrr:number};latency_ms:number}[];semantic_available:boolean;label_method:string;p95_ms:number|null}
export const studioApi={
  intelligence:(id:string)=>request<IntelligenceMetrics>(`/worlds/${id}/intelligence`),
  trace:(id:string,citizen:number)=>request<AgentTrace>(`/worlds/${id}/citizens/${citizen}/trace`),
  suite:(scenario:string,seed:number,population:number,ticks:number,seedCount:number)=>request<ExperimentSuite>(`/experiments/suite?${new URLSearchParams({scenario,seed:String(seed),population:String(population),ticks:String(ticks),seed_count:String(seedCount)})}`),
  contract:()=>request<ContractEvaluation>('/experiments/contract'),
  retrieval:(id:string)=>request<RetrievalEvaluation>(`/worlds/${id}/experiments/retrieval?limit=5`),
};
export interface ModelProbe {case:string;expected:string;accepted:boolean;matched:boolean|null;actual:string|null;provider:string|null;latency_ms:number;reason:string}
export const modelProbeApi=(id:string,caseId:string,provider="gemini")=>request<ModelProbe>(`/worlds/${id}/experiments/model-probe?${new URLSearchParams({case:caseId,provider})}`,{method:'POST'});

export const historyApi = {
  events: (id: string, citizen?: number, settlement?: number) =>
    request<{seq:number;tick:number;kind:string;payload:Record<string,unknown>}[]>(`/worlds/${id}/history?${new URLSearchParams({
      ...(citizen !== undefined ? {citizen_id: String(citizen)} : {}),
      ...(settlement !== undefined ? {settlement_id: String(settlement)} : {}),
    })}`),
};

export interface CivilizationStudy {
  study:string; seed:number; ticks:number;
  runs:Array<MetricsOut & {variant:string;seed:number;p95_ms:number;ticks_per_second:number;tax_revenue:number;public_spending:number;conservation_violations:number;state_hash:string}>;
  summaries:Array<{variant:string;metrics:Record<string,{mean:number;std:number;min:number;max:number}>}>;
}
export interface RecordedStudy {
  matched_initial_conditions_and_tick:boolean;
  worlds:Array<{id:string;scenario:string;seed:number;ai_mode:string;memory_enabled:boolean;metrics:MetricsOut;providers:Array<{provider:string;attempts:number;accepted:number;reserved_tokens:number;p95_ms:number|null}>}>;
}
export const civilizationStudyApi = {
  suite:(study:string,seed:number,population:number,ticks:number,seedCount:number)=>request<CivilizationStudy>(`/experiments/civilization-suite?${new URLSearchParams({study,seed:String(seed),population:String(population),ticks:String(ticks),seed_count:String(seedCount)})}`),
  recorded:(left:string,right:string)=>request<RecordedStudy>(`/experiments/recorded-comparison?${new URLSearchParams({left,right})}`),
};
