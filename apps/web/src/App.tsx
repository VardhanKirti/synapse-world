import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { useWorldStore } from "./store";
import { useWorldStream } from "./useWorldStream";
import { PixiMap } from "./PixiMap";
import { colors } from "./theme";

const queryClient = new QueryClient();

function Inspector() {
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
        <Inspector />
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
