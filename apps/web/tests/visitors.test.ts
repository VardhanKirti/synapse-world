import test from 'node:test';
import assert from 'node:assert/strict';
import { classifyVisit, readVisitorCounts, NEW_EVENT, RETURNING_EVENT, RETURN_GAP_MS, siteUrl } from '../src/visitors.ts';

test('a browser counts once as new and once as returning, never for a reload', () => {
  const first = classifyVisit(null, 0);
  assert.equal(first.event, NEW_EVENT);
  const reload = classifyVisit(first.next, 60_000);
  assert.equal(reload.event, null);
  const back = classifyVisit(reload.next, 60_000 + RETURN_GAP_MS);
  assert.equal(back.event, RETURNING_EVENT);
  assert.equal(classifyVisit(back.next, back.next.seenAt + RETURN_GAP_MS).event, null);
});

test('counts are hidden when the service fails and zero when an event is unrecorded', async () => {
  const reply = (returningStatus: number) => (async (url: string) => url.includes(NEW_EVENT)
    ? new Response('{"count":"12"}')
    : new Response('{"count":"0"}', { status: returningStatus })) as typeof fetch;
  assert.deepEqual(await readVisitorCounts('https://x.test', reply(404)), { fresh: '12', returning: '0' });
  assert.equal(await readVisitorCounts('https://x.test', reply(403)), null);
  assert.equal(await readVisitorCounts('https://x.test', (async () => { throw new TypeError('offline'); }) as typeof fetch), null);
});

test('the configured address may include the /count path', () => {
  for (const value of ['https://x.test', 'https://x.test/', 'https://x.test/count', ' https://x.test/count/ ']) {
    assert.equal(siteUrl(value), 'https://x.test');
  }
  assert.equal(siteUrl(''), '');
});
