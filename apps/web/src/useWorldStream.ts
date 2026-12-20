import { useEffect, useRef } from "react";
import { api } from "./api";
import { useWorldStore } from "./store";
import type { StreamMessage } from "./types";

const RECONNECT_BASE_MS = 500;
const RECONNECT_MAX_MS = 8000;

/** Connects to the world's WebSocket stream (guide §12): applies the
 * initial snapshot, then each delta's citizen positions and events, with
 * exponential-backoff-with-jitter reconnect and a full resync (new socket,
 * fresh snapshot) on a server-initiated resync-required or a drop. */
export function useWorldStream(worldId: string | null) {
  const applySnapshot = useWorldStore((s) => s.applySnapshot);
  const applyCitizenDeltas = useWorldStore((s) => s.applyCitizenDeltas);
  const appendEvents = useWorldStore((s) => s.appendEvents);
  const setConnectionStatus = useWorldStore((s) => s.setConnectionStatus);
  const attemptRef = useRef(0);

  useEffect(() => {
    if (!worldId) return;
    let cancelled = false;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (cancelled) return;
      setConnectionStatus("connecting");
      socket = new WebSocket(api.streamUrl(worldId));

      socket.onopen = () => {
        attemptRef.current = 0;
        setConnectionStatus("open");
      };

      socket.onmessage = (event) => {
        const message = JSON.parse(event.data) as StreamMessage;
        if (message.type === "snapshot") {
          applySnapshot(message.tick, message.state.map, message.state.citizens, message.state.settlements);
        } else if (message.type === "delta") {
          applyCitizenDeltas(message.tick, message.citizens);
          appendEvents(message.events);
        } else if (message.type === "resync_required") {
          socket?.close();
        }
      };

      socket.onerror = () => setConnectionStatus("error");

      socket.onclose = () => {
        if (cancelled) return;
        setConnectionStatus("closed");
        const delay = Math.min(RECONNECT_MAX_MS, RECONNECT_BASE_MS * 2 ** attemptRef.current) * (0.75 + Math.random() * 0.5);
        attemptRef.current += 1;
        timer = setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      socket?.close();
    };
  }, [worldId, applySnapshot, applyCitizenDeltas, appendEvents, setConnectionStatus]);
}
