import { useEffect, useState } from 'react';
import { goatCounterUrl, readVisitorCounts } from './visitors';

export function VisitorCount() {
  const [counts, setCounts] = useState<Awaited<ReturnType<typeof readVisitorCounts>>>(null);
  useEffect(() => {
    if (goatCounterUrl) void readVisitorCounts(goatCounterUrl).then(setCounts);
  }, []);
  if (!counts) return null;
  return (
    <div className="visitor-count" title="Counted by GoatCounter. Totals can lag by a few hours.">
      <span><b>{counts.fresh}</b> new</span>
      <span><b>{counts.returning}</b> returning</span>
      <span>visitors</span>
    </div>
  );
}
