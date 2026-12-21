import { fetchPreview, previewConfig } from '../scripts/world-preview.mjs';

export default async function handler(req, res) {
  // One cache key for the configured public world, with no visitor input.
  if (req.method !== 'GET' || req.url.includes('?')) {
    res.setHeader('Cache-Control', 'no-store');
    return res.status(400).json({ error: 'Invalid preview request' });
  }
  const config = previewConfig();
  if (!config) return res.status(503).json({ error: 'Preview not configured' });
  try {
    const preview = await fetchPreview(config);
    res.setHeader('Cache-Control', 'public, max-age=60, s-maxage=900, stale-while-revalidate=86400, stale-if-error=86400');
    return res.status(200).json(preview);
  } catch {
    res.setHeader('Cache-Control', 'no-store');
    return res.status(503).json({ error: 'World preview is warming up' });
  }
}
