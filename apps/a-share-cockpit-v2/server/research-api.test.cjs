'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const { createReadonlyServer } = require('./kd-readonly.cjs');
const api = fs.existsSync(`${__dirname}/research/providers.cjs`) ? require('./research/providers.cjs') : {};
const { REGISTRY } = require('./research/registry.cjs');
const { createScheduler } = require('./research/scheduler.cjs');
const { createLimiter } = require('./research/limiter.cjs');
const query = (part = 'prices') => new URLSearchParams({ code: 'sh600519', part });
const route = '/api/research';
function sample(channel, change = {}) {
  const meta = REGISTRY[channel];
  const provenance = { dataset: meta.dataset, frequency: 'daily', universeId: null, timestampPrecision: 'trade_date', provider: meta.envelopeProvider,
    upstreamOrigin: meta.upstreamOrigin, channel, methodologyVersion: meta.methodologyVersion, tradeDate: '2026-10-23', asOf: '2026-10-23', fetchedAt: '2026-10-26T08:00:00+08:00',
    dataMode: 'latest_close', stale: false, unit: 'CNY', adjustment: meta.dataset === 'prices' ? 'qfq' : 'none', expected: meta.dataset === 'prices' ? 180 : 20, received: 1, complete: false, ...change };
  const data = meta.dataset === 'prices' ? { stockIdentityVerified: false, bars: [{ date: '2026-10-23', open: 1, high: 2, low: 1, close: 2, volumeHands: 3, amountYuan: null }] }
    : { snapshot: null, snapshotProvenance: null, series: [{ methodologyVersion: meta.methodologyVersion, provenance, rows: [{ date: '2026-10-23', mainNetYuan: channel === 'tushare-dc' ? -2 : null,
      ...(channel === 'tushare-ths' ? { netYuan: 0, netDefinition: 'THS supplier net; not asserted equivalent to Eastmoney main net' } : {}) }] }] };
  return { status: 'partial', data, provenance };
}
function provider(options = {}) {
  assert.equal(typeof api.createResearchProviders, 'function');
  return api.createResearchProviders({ scheduler: createScheduler({ limiter: createLimiter() }), ...options });
}
async function listen(t, options) {
  const server = createReadonlyServer(options);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => { server.closeAllConnections(); server.close(resolve); }));
  return server.address().port;
}
function get(port, path, options = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, path, ...options }, res => {
      let text = ''; res.on('data', x => { text += x; }); res.on('end', () => resolve({ status: res.statusCode, text, headers: res.headers }));
    }); req.on('error', reject); req.end();
  });
}

test('research gateway routes are independent, validate HEAD without reading data and accept exact local or V2 paths', async t => {
  let calls = 0; let validated = 0;
  const research = { has: p => ['/api/research', '/api/research-market', '/api/research-health'].includes(p),
    validate: () => { validated++; }, handle: async (_p, _q, { signal }) => { assert.equal(signal.aborted, false); calls++; return { status: 200, body: { fixture: true } }; } };
  const port = await listen(t, { research, providers: { has: () => { throw Error('legacy must not see research'); } } });
  for (const path of ['/api/research?code=sh600519&part=prices', '/v2/api/research-market?days=3', '/v2/api/research-health']) {
    const head = await get(port, path, { method: 'HEAD' }); assert.equal(head.status, 200); assert.equal(head.text, '');
    assert.equal((await get(port, path)).status, 200);
  }
  assert.equal(calls, 3); assert.equal(validated, 6);
});

test('exact research parameters, request methods, origins and bodies fail before source execution', async t => {
  let calls = 0; const research = provider({ worker: async () => { calls++; throw Error('must not run'); } });
  const port = await listen(t, { research });
  for (const path of ['/api/research', '/api/research?code=sh600519', '/api/research?part=prices', '/api/research?code=SH600519&part=prices',
    '/api/research?code=sh600519&part=unknown', '/api/research?code=sh600519&part=prices&url=https://evil.invalid', '/api/research?code=sh600519&code=sh600519&part=prices',
    '/api/research?code=sh600519%00&part=prices', '/api/research?code=sh600519%2Csz000001&part=prices', '/api/research?code=' + 'x'.repeat(5000) + '&part=prices',
    '/api/research-market', '/api/research-market?days=03', '/api/research-market?days=4', '/api/research-market?days=3&part=prices', '/api/research-health?probe=1']) {
    assert.equal((await get(port, path)).status, 400, path);
    assert.equal((await get(port, path, { method: 'HEAD' })).status, 400, path);
  }
  for (const options of [{ method: 'POST' }, { headers: { origin: 'https://hostile.invalid' } }, { headers: { host: 'hostile.invalid' } }, { headers: { 'sec-fetch-site': 'cross-site' } }, { headers: { 'content-length': '1' } }, { headers: { 'transfer-encoding': 'chunked' } }]) {
    assert.ok((await get(port, '/api/research?code=sh600519&part=prices', options)).status >= 400);
  }
  assert.equal(calls, 0);
});

test('all failed research retains a safe valid 503 contract including global market capability', async () => {
  let calls = 0; const p = provider({ worker: async () => { calls++; throw Error('token=SECRET /private https://secret'); } });
  const failed = await p.handle(route, query());
  assert.equal(failed.status, 503); assert.deepEqual(failed.body, { ok: true, schemaVersion: 1, code: 'sh600519', state: 'unavailable', data: null, provenance: null,
    attempts: [{ channel: 'tencent-qfq', status: 'error', reason: 'SOURCE_UNAVAILABLE' }, { channel: 'tushare-qfq', status: 'error', reason: 'SOURCE_UNAVAILABLE' }], verification: 'not_comparable', reason: 'SOURCE_UNAVAILABLE' });
  assert.equal(JSON.stringify(failed).includes('SECRET'), false);
  for (const [path, params, code] of [[route, query('events'), 'sh600519'], [route, query('context'), 'sh600519'], ['/api/research-market', new URLSearchParams('days=3'), null]]) {
    const r = await p.handle(path, params); assert.equal(r.status, 503); assert.equal(r.body.code, code); assert.equal(r.body.reason, 'SOURCE_UNAVAILABLE'); assert.equal(r.body.data, null);
  }
  assert.equal(calls, 2 + ['cninfo-filings', 'tushare-stock-basic', 'tushare-emotion'].filter(c => REGISTRY[c].accepted).length);
});

test('prices preserve market/fetch times, keep identity unverified and do not assert two transports independent', async () => {
  const calls = []; const p = provider({ worker: async ({ channel }) => { calls.push(channel); return sample(channel); } });
  const r = await p.handle(route, query()); assert.equal(r.status, 200); assert.equal(r.body.state, 'partial'); assert.equal(r.body.ok, true);
  assert.equal(r.body.provenance.asOf, '2026-10-23'); assert.equal(r.body.provenance.fetchedAt, '2026-10-26T08:00:00+08:00');
  assert.equal(r.body.data.stockIdentityVerified, false); assert.equal(r.body.verification, 'not_comparable');
  assert.deepEqual(calls, ['tencent-qfq', 'tushare-qfq']); assert.equal(Object.hasOwn(r.body, 'meta'), false);
  assert.equal(r.body.components?.length, 2);
  assert.deepEqual(r.body.components.map(p => [p.provider, p.upstreamOrigin, p.tradeDate, p.asOf, p.methodologyVersion]), [
    ['Tencent', 'Tencent', '2026-10-23', '2026-10-23', REGISTRY['tencent-qfq'].methodologyVersion],
    ['Tushare', null, '2026-10-23', '2026-10-23', REGISTRY['tushare-qfq'].methodologyVersion],
  ]);
  for (const p of r.body.components) { assert.equal(p.received, 1); assert.equal(p.dataMode, 'latest_close'); assert.equal(p.complete, false); assert.equal(Object.hasOwn(p, 'bars'), false); }
});

test('component provenance is capped and revalidated, never exposes arbitrary scheduler fields', async () => {
  const first = sample('tencent-qfq'); const second = sample('tushare-qfq');
  const invalid = sample('tushare-qfq', { upstreamOrigin: 'https://PRIVATE' });
  const scheduler = { select: async () => ({ ...first, attempts: [], results: [first, { ...second, raw: 'PRIVATE' }, invalid, first, first] }) };
  const r = await provider({ scheduler }).handle(route, query());
  assert.equal(r.status, 200);
  assert.equal(r.body.components?.length, 3);
  assert.deepEqual(r.body.components.map(p => p.provider), ['Tencent', 'Tushare', 'Tencent']);
  assert.equal(JSON.stringify(r.body.components).includes('PRIVATE'), false);
  assert.deepEqual(Object.keys(r.body.components[0]).sort(), Object.keys(first.provenance).sort());
});

test('comparable price conflict returns first aligned numeric difference with both original values and date', async () => {
  const first = sample('tencent-qfq'); const second = structuredClone(first); second.data.bars[0].close = 1.5;
  const p = provider({ scheduler: { select: async () => ({ ...first, attempts: [], results: [first, second] }) } });
  const r = await p.handle(route, query());
  assert.equal(r.body.state, 'conflict'); assert.equal(r.body.components.length, 2);
  assert.deepEqual(r.body.comparisons, [{ state: 'conflict', leftChannel: 'tencent-qfq', rightChannel: 'tencent-qfq', date: '2026-10-23', field: 'close', leftValue: 2, rightValue: 1.5, delta: -0.5 }]);
  assert.equal(Object.hasOwn(r.body.comparisons[0], 'bars'), false);
});

test('coverage-only price conflict never invents aligned values or a numeric delta', async () => {
  const first = sample('tencent-qfq'); const second = structuredClone(first);
  second.data.bars.push({ ...first.data.bars[0], date: '2026-10-22' });
  const r = await provider({ scheduler: { select: async () => ({ ...first, attempts: [], results: [first, second] }) } }).handle(route, query());
  assert.equal(r.body.state, 'conflict');
  assert.deepEqual(r.body.comparisons, [{ state: 'not_comparable', leftChannel: 'tencent-qfq', rightChannel: 'tencent-qfq', reason: 'NO_ALIGNED_NUMERIC_DIFFERENCE' }]);
});

test('flow collects three supplier series with null unsupported fields and no averages or fake snapshot', async () => {
  const calls = []; const p = provider({ worker: async ({ channel }) => { calls.push(channel); return sample(channel); } });
  const { body, status } = await p.handle(route, query('flow')); assert.equal(status, 200); assert.equal(body.verification, 'not_comparable');
  assert.equal(body.data.snapshot, null); assert.equal(body.data.snapshotProvenance, null); assert.equal(body.data.series.length, 3);
  assert.equal(body.data.series[0].rows[0].mainNetYuan, -2); assert.equal(body.data.series[1].rows[0].netYuan, 0);
  for (const s of body.data.series) for (const key of ['mainNetPct', 'largeNetYuan', 'extraLargeNetYuan', 'buyYuan', 'sellYuan']) assert.equal(s.rows[0][key], null);
  assert.deepEqual(calls, ['tushare-dc', 'tushare-ths', 'tushare-moneyflow']); assert.equal(calls.includes('eastmoney-live'), false);
});

test('usable current result wins retained historical; failures or historical data remain partial', async () => {
  const p = provider({ worker: async ({ channel }) => sample(channel, channel === 'tencent-qfq' ? { dataMode: 'historical', stale: true } : {}) });
  const r = await p.handle(route, query()); assert.equal(r.body.provenance.channel, 'tushare-qfq'); assert.equal(r.body.state, 'partial');
  const q = provider({ worker: async ({ channel }) => channel === 'tencent-qfq' ? sample(channel) : { status: 'error', reason: 'PERMISSION_DENIED', data: null } });
  const r2 = await q.handle(route, query()); assert.equal(r2.status, 200); assert.equal(r2.body.verification, 'single_origin'); assert.equal(r2.body.state, 'partial');
});

test('historical secondary evidence forces partial even when its stale flag is false and primary is complete', async () => {
  const p = provider({ worker: async ({ channel }) => ({ ...sample(channel, { complete: true, ...(channel === 'tushare-qfq' ? { dataMode: 'historical', stale: false } : {}) }), status: 'ok' }) });
  const r = await p.handle(route, query()); assert.equal(r.status, 200); assert.equal(r.body.state, 'partial');
});

test('verification requires equal actual data and comparable metadata before independent origin match', () => {
  assert.equal(typeof api.verificationOf, 'function');
  const a = sample('tencent-qfq'); const b = structuredClone(a); b.provenance.upstreamOrigin = 'THS';
  assert.equal(api.verificationOf('sh600519', [a, b]), 'independent_match');
  b.data.bars[0].close = 1; assert.equal(api.verificationOf('sh600519', [a, b]), 'conflict');
  b.provenance.methodologyVersion = 'different'; assert.equal(api.verificationOf('sh600519', [a, b]), 'not_comparable');
  b.provenance = { ...a.provenance, upstreamOrigin: null }; b.data = a.data;
  assert.equal(api.verificationOf('sh600519', [a, b]), 'single_origin');
  b.provenance = { ...a.provenance, upstreamOrigin: 'THS', frequency: 'tick' };
  assert.equal(api.verificationOf('sh600519', [a, b]), 'not_comparable');
  b.provenance = { ...a.provenance, upstreamOrigin: 'THS', asOf: '2026-10-23T10:00:00+08:00' };
  assert.equal(api.verificationOf('sh600519', [a, b]), 'not_comparable');
});

test('health is passive, qualification-scoped and safe; trusted future handler is narrow', async () => {
  let calls = 0; const p = provider({ worker: async () => { calls++; throw Error('never'); }, handlers: {
    events: async ({ code, signal }) => { assert.equal(code, 'sh600519'); assert.ok(signal); return { status: 503, body: { ok: true, schemaVersion: 1, code, state: 'unavailable', data: null, provenance: null, attempts: [], verification: 'not_comparable', reason: 'CAPABILITY_NOT_READY' } }; },
  } });
  const health = await p.handle('/api/research-health', new URLSearchParams()); assert.equal(health.status, 200); assert.equal(health.body.code, null);
  assert.equal(health.body.state, 'partial'); assert.equal(health.body.data.channels.length, Object.keys(REGISTRY).length);
  for (const c of health.body.data.channels) { assert.equal(c.status, 'not_checked'); assert.equal(c.lastAttemptAt, null); assert.equal(c.methodologyVersion, REGISTRY[c.channel].methodologyVersion); assert.equal(c.upstreamOrigin, REGISTRY[c.channel].upstreamOrigin); }
  assert.equal(health.body.data.channels.find(c => c.channel === 'eastmoney-live').accepted, false); assert.equal(calls, 0);
  assert.equal(JSON.stringify(health).includes('executable'), false); assert.equal(JSON.stringify(health).includes('/Users/'), false);
  assert.equal((await p.handle(route, query('events'), { signal: new AbortController().signal })).status, 503);
});

test('health reports only actual scheduler attempts, retains source time, and never probes on read', async () => {
  let calls = 0; const p = provider({ worker: async ({ channel }) => { calls++; return channel === 'tencent-qfq' ? sample(channel) : { status: 'error', reason: 'PERMISSION_DENIED', data: null }; } });
  await p.handle(route, query()); const health = await p.handle('/api/research-health', new URLSearchParams());
  assert.equal(calls, 2); assert.equal(health.body.data.channels.find(c => c.channel === 'tencent-qfq').status, 'partial');
  assert.equal(health.body.data.channels.find(c => c.channel === 'tushare-qfq').reason, 'PERMISSION_DENIED');
  assert.equal(health.body.data.channels.find(c => c.channel === 'tushare-ths').status, 'not_checked');
  assert.equal(Object.hasOwn(health.body.data, 'uptime'), false);
});

test('bad envelopes and arbitrary error reasons stay unavailable without leaking raw fields', async () => {
  for (const change of [r => { r.provenance.asOf = 'https://PRIVATE'; }, r => { r.data.secret = 'PRIVATE'; }, r => { r.status = 'error'; r.reason = 'PRIVATE'; }]) {
    const p = provider({ worker: async ({ channel }) => { const r = sample(channel); change(r); return r; } });
    const r = await p.handle(route, query()); assert.equal(r.status, 503); assert.equal(r.body.data, null); assert.equal(JSON.stringify(r).includes('PRIVATE'), false);
  }
});

test('trusted future handler exceptions and missing health stay safe 503, not fabricated empty data', async () => {
  const p = provider({ scheduler: { health() { throw Error('PRIVATE'); } }, handlers: { context() { throw Error('PRIVATE'); }, market() { throw Error('PRIVATE'); } } });
  for (const [path, params] of [[route, query('context')], ['/api/research-market', new URLSearchParams('days=3')], ['/api/research-health', new URLSearchParams()]]) {
    const r = await p.handle(path, params); assert.equal(r.status, 503); assert.equal(r.body.data, null); assert.equal(r.body.state, 'unavailable'); assert.equal(JSON.stringify(r).includes('PRIVATE'), false);
  }
});

test('default trusted worker construction and health read perform no source I/O', async () => {
  const childProcess = require('node:child_process'); const originalSpawn = childProcess.spawn; const originalFetch = globalThis.fetch;
  let calls = 0;
  childProcess.spawn = () => { calls++; throw Error('no source I/O'); }; globalThis.fetch = () => { calls++; throw Error('no source I/O'); };
  try {
    const p = api.createResearchProviders(); assert.equal(p.has('/api/research'), true); assert.equal(p.has('/api/arbitrary'), false);
    assert.equal((await p.handle('/api/research-health', new URLSearchParams())).status, 200); assert.equal(calls, 0);
  } finally { childProcess.spawn = originalSpawn; globalThis.fetch = originalFetch; }
});

test('disconnected gateway consumer aborts only its subscription and releases the active cap', async t => {
  let release; let started; const began = new Promise(resolve => { started = resolve; }); let underlyingAborted = false;
  let subscribed; const bothSubscribed = new Promise(resolve => { subscribed = resolve; }); let consumers = 0;
  let disconnect; const disconnected = new Promise(resolve => { disconnect = resolve; });
  const scheduler = createScheduler({ limiter: createLimiter() });
  const research = provider({ scheduler: { ...scheduler, select(...args) { const pending = scheduler.select(...args); if (++consumers === 2) subscribed(); else args[2].signal.addEventListener('abort', disconnect, { once: true }); return pending; } },
    worker: ({ channel, signal }) => channel === 'tencent-qfq' ? new Promise(resolve => { release = () => resolve(sample(channel)); signal.addEventListener('abort', () => { underlyingAborted = true; resolve({ status: 'error', reason: 'ABORTED', data: null }); }); started(); }) : Promise.resolve(sample(channel)) });
  const port = await listen(t, { research, maxConcurrent: 2 });
  const first = http.get({ host: '127.0.0.1', port, path: '/api/research?code=sh600519&part=prices' }); first.on('error', () => {});
  await began; const second = get(port, '/api/research?code=sh600519&part=prices'); await bothSubscribed; first.destroy();
  await disconnected; assert.equal(underlyingAborted, false);
  // A HEAD is validation-only even while data requests are pending.
  assert.equal((await get(port, '/api/research-health', { method: 'HEAD' })).status, 200);
  release(); assert.equal((await second).status, 200);
  assert.equal((await get(port, '/api/research-health')).status, 200);
});
