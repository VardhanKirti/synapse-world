import { create } from 'zustand';

export type CameraMode = 'overview' | 'follow' | 'center';

interface ViewState {
  cameraMode: CameraMode;
  /** bump to ask the rig to (re)frame the current focus */
  focusNonce: number;
  /** world-space point the minimap asked to look at */
  focusPoint: { x: number; z: number } | null;
  assetError: string | null;
  setCameraMode: (m: CameraMode) => void;
  focusAt: (x: number, z: number) => void;
  setAssetError: (e: string | null) => void;
}

import { useWorldStore } from '../store';

/** select the next / previous living citizen (wraps). In Follow mode the camera glides to the new target. */
export function cycleCitizen(dir: 1 | -1) {
  const st = useWorldStore.getState(), alive = Object.values(st.citizens).filter(c => c.alive).sort((a, b) => a.id - b.id);
  if (!alive.length) return;
  const i = alive.findIndex(c => c.id === st.selectedCitizenId), next = alive[(i < 0 ? (dir > 0 ? 0 : alive.length - 1) : (i + dir + alive.length) % alive.length)];
  st.selectCitizen(next.id);
}

export const useViewStore = create<ViewState>((set) => ({
  cameraMode: 'overview',
  focusNonce: 0,
  focusPoint: null,
  assetError: null,
  setCameraMode: (cameraMode) => set(s => ({ cameraMode, focusNonce: s.focusNonce + 1 })),
  focusAt: (x, z) => set(s => ({ focusPoint: { x, z }, cameraMode: 'center', focusNonce: s.focusNonce + 1 })),
  setAssetError: (assetError) => set({ assetError }),
}));
