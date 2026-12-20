/** Typed client for the Synapse World API (apps/api). One file, no
 * generated SDK — the surface is small enough in Phase 2 that a generator
 * would be more ceremony than it saves. */

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export interface WorldSummary {
  id: string;
  scenario_id: string;
  seed: number;
  status: string;
  tick: number;
  version: number;
  created_at: string;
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
  enabled: boolean;
}

export interface BudgetOut {
  providers: BudgetProviderStatus[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`${init?.method ?? "GET"} ${path} -> ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string }>("/health"),
  scenarios: () => request<Record<string, unknown>>("/scenarios"),
  createWorld: (scenario_id: string, seed?: number, population?: number) =>
    request<WorldSummary>("/worlds", {
      method: "POST",
      body: JSON.stringify({ scenario_id, seed, population }),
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
