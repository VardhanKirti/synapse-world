/** A public visual projection; omit chat, memories, plans and AI reasoning. */
export function makePreview(id, world, savedAt = Date.now()) {
  if (!world?.map || !Array.isArray(world.citizens) || !Array.isArray(world.settlements) || !Number.isInteger(world.tick)) {
    throw new Error('Invalid world state');
  }
  const map = world.map;
  return {
    id, savedAt,
    state: {
      tick: world.tick,
      version: world.version,
      map: { width: map.width, height: map.height, terrain: map.terrain, stock: map.stock, capacity: map.capacity },
      settlements: world.settlements.map(({ id, name, pos, storage, integrity }) => ({ id, name, pos, storage, integrity })),
      citizens: world.citizens.map(({ id, name, role, home, pos, alive, health, hunger, thirst, energy, credits, life, gender }) => ({
        id, name, role, home, pos, alive, health, hunger, thirst, energy, credits,
        gender: gender ?? life?.gender,
        decision: null,
      })),
      places: (world.places ?? []).map(({ id, kind, name, pos, settlement_id }) => ({ id, kind, name, pos, settlement_id })),
      roads: world.roads ?? [],
    },
  };
}

export function previewConfig(env = process.env) {
  const id = env.VITE_WORLD_ID;
  const base = env.VITE_API_BASE_URL;
  if (!id || !base || !/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(id)) return null;
  return { id, base: base.replace(/\/$/, '') };
}

export async function fetchPreview(config, endpoint = 'preview') {
  const res = await fetch(`${config.base}/worlds/${config.id}/${endpoint}`, { signal: AbortSignal.timeout(8000) });
  if (!res.ok) throw new Error(`World preview unavailable (${res.status})`);
  return makePreview(config.id, await res.json());
}
