import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { useWorldStore } from "./store";
import { useWorldStream } from "./useWorldStream";
import { PixiMap } from "./PixiMap";
import { colors } from "./theme";

const queryClient = new QueryClient();

// Only these event kinds are shown in the feed — raw per-tick noise
// (plan_started, ate, drank, ...) would drown out anything worth noticing.
const NOTABLE_EVENT_KINDS = new Set([
  "citizen_died",
  "plan_failed",
  "trade_offered",
  "trade_accepted",
  "trade_rejected",
  "trade_countered",
  "command_applied",
  "command_rejected",
]);

function describeEvent(e: { kind: string; payload: Record<string, unknown> }): string {
  const p = e.payload;
  switch (e.kind) {
    case "citizen_died":
      return `citizen #${p.citizen_id} died (${p.cause})`;
    case "plan_failed":
      return `citizen #${p.citizen_id} failed ${p.purpose} (${p.reason})`;
    case "trade_offered":
      return `#${p.from_id} offered ${p.give_qty} ${p.give} for ${p.want_qty} ${p.want} to #${p.to_id}`;
    case "trade_accepted":
      return `#${p.to_id} accepted #${p.from_id}'s trade (${p.give_qty} ${p.give} <-> ${p.want_qty} ${p.want})`;
    case "trade_rejected":
      return `#${p.to_id} rejected #${p.from_id}'s trade offer`;
    case "trade_countered":
      return `#${p.from_id} countered #${p.to_id}'s offer`;
    case "command_applied":
      return `command ${p.kind} applied`;
    case "command_rejected":
      return `command ${p.kind} rejected: ${p.reason}`;
    default:
      return e.kind;
  }
}

function EventFeed() {
  const events = useWorldStore((s) => s.events);
  const notable = events.filter((e) => NOTABLE_EVENT_KINDS.has(e.kind)).slice(-30).reverse();

  return (
    <div style={{ marginTop: 16 }}>
      <h2 style={{ fontSize: 14, color: hex(colors.ink), margin: "0 0 8px" }}>Recent events</h2>
      {notable.length === 0 && (
        <div style={{ fontSize: 12, color: hex(colors.inkMuted) }}>Nothing notable yet.</div>
      )}
      <ul style={{ listStyle: "none", margin: 0, padding: 0, fontSize: 12 }}>
        {notable.map((e) => (
          <li
            key={e.seq}
            style={{
              padding: "4px 0",
              borderBottom: `1px solid ${hex(colors.panelBorder)}`,
              color: e.kind.includes("rejected") || e.kind === "citizen_died" || e.kind === "plan_failed"
                ? hex(colors.danger)
                : hex(colors.ink),
            }}
          >
            <span style={{ color: hex(colors.inkMuted) }}>t{e.tick}</span> {describeEvent(e)}
          </li>
        ))}
      </ul>
    </div>
  );
}

const COMMAND_KINDS = ["adjust_storage", "set_regeneration", "set_trade_friction"] as const;
type CommandKind = (typeof COMMAND_KINDS)[number];

const DEFAULT_PARAMS: Record<CommandKind, Record<string, string>> = {
  adjust_storage: { settlement_id: "0", resource: "food", delta: "20" },
  set_regeneration: { resource: "food", amount: "6" },
  set_trade_friction: { pct: "10" },
};

/** Lets a user manually issue the scenario-intervention commands the
 * backend already validates and applies (guide's "intervention drawer",
 * Phase 4) — no new API surface, just a form over the existing
 * `POST /worlds/{id}/commands` endpoint. */
function InterventionDrawer({ worldId }: { worldId: string }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<CommandKind>("adjust_storage");
  const [params, setParams] = useState<Record<string, string>>(DEFAULT_PARAMS.adjust_storage);
  const [status, setStatus] = useState<string | null>(null);

  const changeKind = (next: CommandKind) => {
    setKind(next);
    setParams(DEFAULT_PARAMS[next]);
    setStatus(null);
  };

  const submit = () => {
    const numericKeys = new Set(["settlement_id", "delta", "amount", "pct"]);
    const parsed: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(params)) {
      parsed[key] = numericKeys.has(key) ? Number(value) : value;
    }
    setStatus("submitting…");
    api
      .submitCommand(worldId, kind, parsed, `ui-${Date.now()}-${Math.random().toString(36).slice(2)}`)
      .then((res) => setStatus(`${res.status}`))
      .catch((e) => setStatus(`error: ${String(e)}`));
  };

  return (
    <div style={{ marginTop: 16, borderTop: `1px solid ${hex(colors.panelBorder)}`, paddingTop: 12 }}>
      <button
        onClick={() => setOpen((v) => !v)}
        style={{
          background: "transparent",
          border: "none",
          cursor: "pointer",
          fontSize: 14,
          color: hex(colors.ink),
          padding: 0,
          marginBottom: 8,
        }}
      >
        {open ? "▾" : "▸"} Interventions
      </button>
      {open && (
        <div style={{ fontSize: 12 }}>
          <select
            value={kind}
            onChange={(e) => changeKind(e.target.value as CommandKind)}
            style={{ width: "100%", marginBottom: 6 }}
          >
            {COMMAND_KINDS.map((k) => (
              <option key={k} value={k}>
                {k}
              </option>
            ))}
          </select>
          {Object.keys(params).map((key) => (
            <label key={key} style={{ display: "block", marginBottom: 4 }}>
              {key}
              <input
                value={params[key]}
                onChange={(e) => setParams((p) => ({ ...p, [key]: e.target.value }))}
                style={{ width: "100%" }}
              />
            </label>
          ))}
          <button onClick={submit} style={{ width: "100%", marginTop: 4 }}>
            Submit
          </button>
          {status && <div style={{ marginTop: 6, color: hex(colors.inkMuted) }}>{status}</div>}
        </div>
      )}
    </div>
  );
}

function Inspector({ worldId }: { worldId: string }) {
  const citizens = useWorldStore((s) => s.citizens);
  const selectedId = useWorldStore((s) => s.selectedCitizenId);
  const selectCitizen = useWorldStore((s) => s.selectCitizen);
  const list = Object.values(citizens).sort((a, b) => a.id - b.id);
  const selected = selectedId !== null ? citizens[selectedId] : null;

  return (
    <aside style={{ width: 260, borderLeft: `1px solid ${hex(colors.panelBorder)}`, padding: 12, overflowY: "auto" }}>
      <h2 style={{ fontSize: 14, color: hex(colors.ink), margin: "0 0 8px" }}>Citizens</h2>
      <ul style={{ listStyle: "none", margin: 0, padding: 0, fontSize: 13 }}>
        {list.map((c) => (
          <li key={c.id}>
            <button
              onClick={() => selectCitizen(c.id)}
              style={{
                display: "block",
                width: "100%",
                textAlign: "left",
                padding: "4px 6px",
                marginBottom: 2,
                background: c.id === selectedId ? hex(colors.panelBorder) : "transparent",
                border: "none",
                borderRadius: 4,
                color: c.alive ? hex(colors.ink) : hex(colors.inkMuted),
                cursor: "pointer",
              }}
            >
              #{c.id} {c.name ?? ""} {!c.alive && "(dead)"}
            </button>
          </li>
        ))}
      </ul>
      {selected && (
        <div style={{ marginTop: 12, fontSize: 13, color: hex(colors.ink) }}>
          <div>Action: {selected.action ?? "idle"}</div>
          {selected.decision?.source === "ai" && (
            <div
              style={{
                marginTop: 8,
                padding: 8,
                background: hex(colors.panel),
                border: `1px solid ${hex(colors.panelBorder)}`,
                borderRadius: 4,
              }}
            >
              <div style={{ fontSize: 11, textTransform: "uppercase", color: hex(colors.inkMuted), marginBottom: 4 }}>
                AI decision
              </div>
              <div>{selected.decision.reason || "(no reason given)"}</div>
            </div>
          )}
        </div>
      )}
      <EventFeed />
      <InterventionDrawer worldId={worldId} />
    </aside>
  );
}

function hex(n: number): string {
  return `#${n.toString(16).padStart(6, "0")}`;
}

function WorldView({ worldId }: { worldId: string }) {
  useWorldStream(worldId);
  const tick = useWorldStore((s) => s.tick);
  const connectionStatus = useWorldStore((s) => s.connectionStatus);
  const { data: world } = useQuery({
    queryKey: ["world", worldId],
    queryFn: () => api.getWorld(worldId),
    refetchInterval: 2000,
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100vh", fontFamily: "Inter, system-ui, sans-serif" }}>
      <header
        style={{
          display: "flex",
          alignItems: "center",
          gap: 16,
          padding: "8px 16px",
          background: hex(colors.panel),
          borderBottom: `1px solid ${hex(colors.panelBorder)}`,
          color: hex(colors.ink),
          fontSize: 13,
        }}
      >
        <strong>Synapse World</strong>
        <span>{world?.scenario_id ?? "…"}</span>
        <span>tick {tick}</span>
        <span style={{ color: connectionStatus === "open" ? hex(colors.ink) : hex(colors.danger) }}>
          {connectionStatus}
        </span>
      </header>
      <div style={{ flex: 1, display: "flex", minHeight: 0 }}>
        <main style={{ flex: 1 }}>
          <PixiMap />
        </main>
        <Inspector worldId={worldId} />
      </div>
    </div>
  );
}

function Bootstrap() {
  const [worldId, setWorldId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .createWorld("baseline")
      .then((world) => {
        if (!cancelled) setWorldId(world.id);
      })
      .catch((e) => {
        if (!cancelled) setError(String(e));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return (
      <div style={{ padding: 24, fontFamily: "sans-serif", color: hex(colors.danger) }}>
        Could not reach the Synapse World API: {error}
        <br />
        Is <code>uv run synapse-api</code> running (or `docker compose up`)?
      </div>
    );
  }
  if (!worldId) {
    return <div style={{ padding: 24, fontFamily: "sans-serif", color: hex(colors.inkMuted) }}>Starting a world…</div>;
  }
  return <WorldView worldId={worldId} />;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Bootstrap />
    </QueryClientProvider>
  );
}
