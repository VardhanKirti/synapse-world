import { Component, useEffect, useState, type ReactNode } from 'react';
import type { WorldStateDTO } from '../types';
import { Asset3DScene } from './Asset3DScene';
import { type Assets, loadAssets } from './AssetLoader';
import { useViewStore } from './viewStore';
import { WorldPreview } from '../WorldPreview';

/** The one scene component App mounts: GLB kits, PBR terrain, IBL, LOD citizens, day/night and the follow camera. */
export function WorldScene3D({ historical, visible = true }: { historical?: WorldStateDTO; visible?: boolean }) {
  const error = useViewStore(s => s.assetError), setError = useViewStore(s => s.setAssetError);
  const [assets, setAssets] = useState<Assets | null>(null);
  useEffect(() => {
    if (assets) return; let live = true;
    loadAssets().then(a => { if (live) { setAssets(a); setError(null); } }).catch(e => { console.error('[Asset3D] asset load failed', e); if (live) setError(String(e?.message ?? e)); });
    return () => { live = false; };
  }, [assets, setError]);

  if (error) return <div className="map-wrap scene-loading" role="alert">The 3D world could not start. <code>{error}</code></div>;
  if (!assets) return <WorldPreview />;
  return <Boundary onError={m => setError(m)}><Asset3DScene assets={assets} historical={historical} visible={visible} /></Boundary>;
}

class Boundary extends Component<{ children: ReactNode; onError: (m: string) => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(e: Error) { console.error('[Asset3D] render failure', e); this.props.onError(e.message); }
  render() { return this.state.failed ? null : this.props.children; }
}
