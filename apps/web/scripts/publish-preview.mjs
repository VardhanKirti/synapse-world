import { writeFile } from 'node:fs/promises';
import { fetchPreview, previewConfig } from './world-preview.mjs';

// A build-time fallback is a static CDN asset, available even when the
// dynamic regional cache is cold. At most one existing-state read per build.
const config = previewConfig();
if (config) {
  try {
    const preview = await fetchPreview(config, 'state');
    await writeFile(new URL('../dist/world-preview.json', import.meta.url), JSON.stringify(preview));
    console.log(`Published static world preview at tick ${preview.state.tick}`);
  } catch (error) {
    console.warn(`Static world preview unavailable: ${error.message}`);
  }
}
