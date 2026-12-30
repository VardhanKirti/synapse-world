// Visitor counting through GoatCounter (https://www.goatcounter.com).
//
// GoatCounter counts visits but does not recognise a returning person, so this
// browser remembers that it has been here and sends one of two events. Each
// browser is counted once as new, and at most once more as returning.

export const NEW_EVENT = 'visitor-new';
export const RETURNING_EVENT = 'visitor-returning';

/** A page load this long after the previous one is a return, not a reload. */
export const RETURN_GAP_MS = 30 * 60_000;

// v2: records under the first key may describe visits that were sent to a
// wrong address and never counted.
const STORAGE_KEY = 'synapse-visitor-v2';

export interface VisitorRecord { seenAt: number; returned: boolean }

export function classifyVisit(record: VisitorRecord | null, now: number): { event: string | null; next: VisitorRecord } {
  if (!record) return { event: NEW_EVENT, next: { seenAt: now, returned: false } };
  const returning = !record.returned && now - record.seenAt >= RETURN_GAP_MS;
  return {
    event: returning ? RETURNING_EVENT : null,
    next: { seenAt: now, returned: record.returned || returning },
  };
}

interface GoatCounter {
  no_onload?: boolean;
  filter?: () => string | false;
  count?: (vars: { path: string; title: string; event: boolean }) => void;
}

declare global { interface Window { goatcounter?: GoatCounter } }

function recordVisit(goatcounter: GoatCounter) {
  // filter() is truthy when GoatCounter ignores this load (localhost, bots,
  // frames). Leave the record alone so a later real visit still counts.
  if (!goatcounter.count || goatcounter.filter?.()) return;
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    const { event, next } = classifyVisit(stored ? JSON.parse(stored) as VisitorRecord : null, Date.now());
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    if (event) goatcounter.count({ path: event, title: event, event: true });
  } catch {
    // Without storage a visitor cannot be classified, so they are not counted.
  }
}

/** Loads GoatCounter's script and records this page load. `base` is the site URL. */
export function startVisitorCounting(base: string) {
  const script = document.createElement('script');
  script.async = true;
  script.src = 'https://gc.zgo.at/count.js';
  script.dataset.goatcounter = `${base}/count`;
  script.addEventListener('load', () => { if (window.goatcounter) recordVisit(window.goatcounter); });
  document.head.appendChild(script);
}

async function readCount(base: string, event: string, fetcher: typeof fetch): Promise<string | null> {
  const response = await fetcher(`${base}/counter/${event}.json`, { signal: AbortSignal.timeout(8000) });
  // 404 means nothing has been counted under this name yet.
  if (response.status === 404) return '0';
  if (!response.ok) return null;
  const { count } = await response.json() as { count?: unknown };
  return typeof count === 'string' ? count : null;
}

/** Public totals, or null when there is nothing trustworthy to show. */
export async function readVisitorCounts(base: string, fetcher: typeof fetch = fetch): Promise<{ fresh: string; returning: string } | null> {
  try {
    const [fresh, returning] = await Promise.all([
      readCount(base, NEW_EVENT, fetcher),
      readCount(base, RETURNING_EVENT, fetcher),
    ]);
    return fresh !== null && returning !== null && fresh !== '0' ? { fresh, returning } : null;
  } catch {
    return null;
  }
}

/** The site URL, also accepting the ".../count" address from GoatCounter's site code. */
export function siteUrl(value: string): string {
  return value.trim().replace(/\/+$/, '').replace(/\/count$/, '');
}

/** e.g. "https://mysite.goatcounter.com"; empty when counting is not configured. */
export const goatCounterUrl: string = siteUrl(import.meta.env?.VITE_GOATCOUNTER_URL ?? '');
