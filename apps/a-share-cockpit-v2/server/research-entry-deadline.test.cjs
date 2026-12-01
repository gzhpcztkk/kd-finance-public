'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createResearchProviders } = require('./research/providers.cjs');
const { createScheduler } = require('./research/scheduler.cjs');
const { createLimiter } = require('./research/limiter.cjs');
const { REGISTRY } = require('./research/registry.cjs');
const tick = () => new Promise(resolve => setImmediate(resolve));
function fakeClock() {
  let time = Date.parse('2026-10-26T08:00:00+08:00'); let id = 0; const timers = new Map();
  const clock = { now: () => time, setTimeout(fn, ms) { timers.set(++id, { at: time + ms, fn }); return id; }, clearTimeout(i) { timers.delete(i); },
    timeout(ms) { const ac = new AbortController(); clock.setTimeout(() => ac.abort(new DOMException('deadline', 'TimeoutError')), ms); return ac.signal; },
    async advance(ms) { const until = time + ms;
      for (;;) { const due = [...timers].filter(([, t]) => t.at <= until).sort((a, b) => a[1].at - b[1].at || a[0] - b[0])[0]; if (!due) break;
        time = due[1].at; timers.delete(due[0]); due[1].fn(); await tick(); }
      time = until; await tick();
    } };
  return clock;
}
async function withClock(work) {
  const clock = fakeClock(); const originalNow = Date.now; const originalTimeout = AbortSignal.timeout;
  Date.now = clock.now; AbortSignal.timeout = clock.timeout;
  try { await work(clock); } finally { Date.now = originalNow; AbortSignal.timeout = originalTimeout; }
}
const abortedWorker = ({ signal }) => new Promise(resolve => signal.addEventListener('abort', () => resolve({ status: 'error', reason: 'ABORTED', data: null }), { once: true }));
function price() {
  const m = REGISTRY['tencent-qfq'];
  return { status: 'partial', data: { stockIdentityVerified: false, bars: [{ date: '2026-10-23', open: 1, high: 2, low: 1, close: 2, volumeHands: 3, amountYuan: null }] },
    provenance: { dataset: 'prices', frequency: 'daily', universeId: null, timestampPrecision: 'trade_date', provider: 'Tencent', channel: m.channel, upstreamOrigin: 'Tencent', methodologyVersion: m.methodologyVersion, tradeDate: '2026-10-23', asOf: '2026-10-23', fetchedAt: '2026-10-26T08:00:00+08:00', dataMode: 'latest_close', stale: false, unit: 'CNY', adjustment: 'qfq', expected: 180, received: 1, complete: false } };
}
test('handle internal event deadlines count TIMEOUT and three failures open cooldown', async () => withClock(async clock => {
  const scheduler = createScheduler({ ...clock, limiter: createLimiter({ ...clock }) });
  const api = createResearchProviders({ scheduler, worker: abortedWorker });
  for (let i = 0; i < 3; i++) {
    const p = api.handle('/api/research', new URLSearchParams({ code: `sh60052${i}`, part: 'events' })); await tick();
    await clock.advance(12000); const r = await p;
    assert.equal(r.status, 503); assert.equal(r.body.reason, 'TIMEOUT');
    assert.deepEqual(r.body.attempts, [{ channel: 'cninfo-filings', status: 'error', reason: 'TIMEOUT' }]);
    assert.equal(scheduler.health()['cninfo-filings'].failures, i + 1);
  }
  assert.ok(scheduler.health()['cninfo-filings'].cooldownUntil > clock.now());
}));
test('handle retains successful primary prices and timed-out check attempts at its deadline', async () => withClock(async clock => {
  const scheduler = createScheduler({ ...clock, limiter: createLimiter({ ...clock }) });
  const api = createResearchProviders({ scheduler, worker: r => r.channel === 'tencent-qfq' ? Promise.resolve(price()) : abortedWorker(r) });
  const pending = api.handle('/api/research', new URLSearchParams('code=sh600519&part=prices')); await tick();
  await clock.advance(12000); const r = await pending;
  assert.equal(r.status, 200); assert.equal(r.body.state, 'partial'); assert.equal(r.body.data.bars.length, 1);
  assert.equal(r.body.provenance.asOf, '2026-10-23');
  assert.deepEqual(r.body.attempts, [{ channel: 'tencent-qfq', status: 'partial', reason: null }, { channel: 'tushare-qfq', status: 'error', reason: 'TIMEOUT' }]);
  assert.equal(scheduler.health()['tushare-qfq'].failures, 1);
}));
test('handle genuine user cancellation stays ABORTED and never increments source failures', async () => withClock(async clock => {
  const scheduler = createScheduler({ ...clock, limiter: createLimiter({ ...clock }) }); const ac = new AbortController();
  const api = createResearchProviders({ scheduler, worker: abortedWorker });
  const pending = api.handle('/api/research', new URLSearchParams('code=sh600519&part=events'), { signal: ac.signal }); await tick(); ac.abort();
  const r = await pending; await tick(); assert.equal(r.body.reason, 'ABORTED');
  assert.equal(scheduler.health()['cninfo-filings'].failures, 0); assert.equal(scheduler.health()['cninfo-filings'].cooldownUntil, 0);
}));
test('context queue, worker and legacy work share the original handle twelve-second budget', async () => withClock(async clock => {
  const limiter = createLimiter({ ...clock, maxConcurrent: 1, perProvider: 1 }); const release = await limiter.acquire(['tushare']);
  const scheduler = createScheduler({ ...clock, limiter }); const kd = require('./kd-providers.cjs');
  const original = { createProviders: kd.createProviders, createTransport: kd.createTransport }; let legacyBudget; let workerBudget;
  const m = REGISTRY['tushare-stock-basic']; const start = clock.now();
  const body = { status: 'partial', data: { securityKind: 'stock', industry: null, stockReturnPct: null, industryReturnPct: null, indexReturnPct: null, comparisonDate: null, frontRowEvidence: [], coverageReasons: ['COMPARISON_DATES_UNVERIFIED'], identity: { code: 'sh600519', tsCode: '600519.SH', name: '贵州茅台', exchange: 'SSE', market: '主板', listDate: '2001-08-27', listStatus: 'L', provider: 'Tushare' } },
    provenance: { dataset: 'context', frequency: 'reference', universeId: null, timestampPrecision: 'unknown', provider: 'Tushare', channel: m.channel, upstreamOrigin: null, methodologyVersion: m.methodologyVersion, tradeDate: null, asOf: null, fetchedAt: '2026-10-26T08:00:00+08:00', dataMode: 'unverified', stale: true, unit: 'none', adjustment: 'none', expected: 1, received: 1, complete: false } };
  kd.createTransport = ({ timeoutMs }) => { legacyBudget = timeoutMs; return (_url, { signal }) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(Error('deadline')), { once: true })); };
  kd.createProviders = ({ fetchText }) => ({ handle: async () => { assert.equal(limiter.stats().active, 0); return fetchText('https://push2.eastmoney.com/'); } });
  try {
    const api = createResearchProviders({ scheduler, worker: ({ budgetMs }) => { workerBudget = budgetMs; return new Promise(resolve => clock.setTimeout(() => resolve(body), 8000)); } });
    const pending = api.handle('/api/research', new URLSearchParams('code=sh600519&part=context')); await tick();
    clock.setTimeout(release, 3000); await clock.advance(11000);
    assert.equal(workerBudget, 9000); assert.equal(legacyBudget, 1000);
    await clock.advance(1000); const r = await pending;
    assert.equal(clock.now() - start, 12000); assert.equal(r.status, 200); assert.equal(r.body.data.securityKind, 'stock');
    assert.ok(r.body.data.coverageReasons.includes('LEGACY_CONTEXT_UNAVAILABLE'));
  } finally { release(); Object.assign(kd, original); }
}));
