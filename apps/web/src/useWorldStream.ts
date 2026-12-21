import { useEffect, useRef } from "react";
import { api } from "./api";
import { receiveStreamMessage, useWorldStore } from "./store";
import type { StreamMessage } from "./types";
import { readWorldCache, saveWorldCache } from "./worldCache";
import { loadSharedPreview } from "./sharedWorldPreview";

const RECONNECT_BASE_MS = 500;
const RECONNECT_MAX_MS = 8000;

/** Connects to the world's WebSocket stream (guide §12): applies the
 * initial snapshot, then each delta's citizen positions and events, with
 * exponential-backoff-with-jitter reconnect and a full resync (new socket,
 * fresh snapshot) on a server-initiated resync-required or a drop. */
export function useWorldStream(worldId: string | null) {
  const setConnectionStatus = useWorldStore((s) => s.setConnectionStatus);
  const attemptRef = useRef(0);

  useEffect(() => {
    if (!worldId) return;
    const store = useWorldStore.getState();
    store.setWorldId(worldId);
    const cached = readWorldCache(worldId);
    if (cached && !useWorldStore.getState().map) {
      store.applySnapshot(cached.tick, cached.map, cached.citizens, cached.settlements, cached);
    }
    const previewRequest = new AbortController();
    if (!useWorldStore.getState().map) loadSharedPreview(worldId, previewRequest.signal);
    attemptRef.current = 0;
    let cancelled = false;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (cancelled) return;
      setConnectionStatus("connecting");
      socket = new WebSocket(api.streamUrl(worldId));

      socket.onmessage = (event) => {
        if (cancelled || useWorldStore.getState().worldId !== worldId) return;
        try {
          const message = JSON.parse(event.data) as StreamMessage;
          if (!receiveStreamMessage(worldId, message)) socket?.close();
          else if (message.type === "snapshot") {
            previewRequest.abort();
            attemptRef.current = 0;
            setConnectionStatus("open");
            saveWorldCache(worldId, message.state);
          }
        } catch {
          socket?.close();
        }
      };

      socket.onerror = () => { if (!cancelled) setConnectionStatus("error"); };

      socket.onclose = (event) => {
        if (cancelled) return;
        setConnectionStatus("closed");
        if (event.code === 4404) return;
        const delay = Math.min(RECONNECT_MAX_MS, RECONNECT_BASE_MS * 2 ** attemptRef.current) * (0.75 + Math.random() * 0.5);
        attemptRef.current += 1;
        timer = setTimeout(connect, delay);
      };
    };

    connect();
    return () => {
      cancelled = true;
      previewRequest.abort();
      if (timer) clearTimeout(timer);
      socket?.close();
    };
  }, [worldId, setConnectionStatus]);
}
