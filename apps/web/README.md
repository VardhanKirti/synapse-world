# Synapse World — web (Phase 2 vertical slice)

React + TypeScript + Vite + PixiJS. Talks to `apps/api` over REST and a
WebSocket stream; see `ARCHITECTURE.md` at the repo root for the full data
flow and `ROADMAP.md` for what's verified vs. not yet.

## Run it

```bash
cp .env.example .env   # VITE_API_BASE_URL, default http://localhost:8000
npm install
npm run dev
```

Needs `apps/api` running against a migrated Postgres (see the repo root
README or `docker compose up`).

## What's here

- `src/api.ts` — typed REST client.
- `src/useWorldStream.ts` — WebSocket connection (snapshot + deltas,
  reconnect with backoff).
- `src/store.ts` — zustand store for live citizen positions, read directly
  by PixiJS's own ticker rather than through React re-renders.
- `src/PixiMap.tsx` — the map/citizen renderer.
- `src/theme.ts` — the restrained visual palette from the engineering
  guide (no gradients/glassmorphism).

## Known gap

Citizen movement snaps to the tile grid per tick rather than interpolating
smoothly between ticks. Correct, not yet polished — a Phase 4 item.
