'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const load = n => fs.existsSync(`${__dirname}/research/${n}.cjs`) ? require(`./research/${n}.cjs`) : {};
function contextSample() {
  const { REGISTRY } = load('registry'); const m = REGISTRY['tushare-stock-basic'];
  return { status: 'partial', data: { securityKind: 'stock', industry: { code: '801120.SI', name: '食品饮料', provider: 'Tushare/SW', membershipAsOf: '2001-07-31' }, stockReturnPct: 1, industryReturnPct: 2, indexReturnPct: 3, comparisonDate: '2026-10-23', frontRowEvidence: [], coverageReasons: ['FRONT_ROW_UNVERIFIED'], identity: { code: 'sh600519', tsCode: '600519.SH', name: '贵州茅台', exchange: 'SSE', market: '主板', listDate: '2001-08-27', listStatus: 'L', provider: 'Tushare' }, membershipEvidence: { inDate: '20010731', outDate: '', isNew: 'Y' }, comparisonEvidence: { frequency: 'daily', tradeDate: '2026-10-23', stockCode: 'sh600519', industryCode: '801120.SI', indexCode: '399300.SZ', indexName: '沪深300', stockProvider: 'Tushare', industryProvider: 'Tushare/SW', indexProvider: 'Tushare' } },
    provenance: { dataset: 'context', frequency: 'reference', universeId: null, timestampPrecision: 'unknown', provider: 'Tushare', channel: m.channel, upstreamOrigin: null, methodologyVersion: m.methodologyVersion, tradeDate: null, asOf: null, fetchedAt: '2026-10-26T08:50:00+08:00', dataMode: 'unverified', stale: true, unit: 'none', adjustment: 'none', expected: 1, received: 1, complete: false } };
}
test('strict comparison envelope binds IDs, dates, validity, units and safe enums', () => {
  const { parseEnvelope } = load('python-envelope'); const { REGISTRY } = load('registry'); const meta = REGISTRY['tushare-stock-basic'];
  assert.equal(parseEnvelope(contextSample(), meta, 'sh600519').status, 'partial');
  for (const change of [d => { d.comparisonEvidence.tradeDate = '2026-10-22'; }, d => { d.comparisonEvidence.industryCode = '801780.SI'; }, d => { d.stockReturnPct = true; }, d => { d.membershipEvidence.inDate = '20261024'; }, d => { d.coverageReasons = ['token=SECRET']; }, d => { d.comparisonEvidence.indexName = 'token=SECRET'; }, d => { d.frontRowEvidence = ['leader']; }]) {
    const r = contextSample(); change(r.data); const parsed = parseEnvelope(r, meta, 'sh600519'); assert.equal(parsed.reason, 'INVALID_ENVELOPE'); assert.equal(JSON.stringify(parsed).includes('SECRET'), false);
  }
});
test('malformed JSON field types are rejected without coercion or validator exceptions', () => {
  const { parseEnvelope } = load('python-envelope'); const { REGISTRY } = load('registry');
  for (const change of [d => { d.identity.code = ['sh600519']; }, d => { d.identity.code = { toString: null }; },
    d => { d.industry.code = ['801120.SI']; }, d => { d.industry.code = { toString: null }; },
    d => { d.identity.listDate = { toString: null }; }, d => { d.industry.membershipAsOf = { toString: null }; }]) {
    const r = contextSample(); delete r.data.comparisonEvidence; r.data.comparisonDate = null;
    r.data.stockReturnPct = r.data.industryReturnPct = r.data.indexReturnPct = null; change(r.data);
    let result; assert.doesNotThrow(() => { result = parseEnvelope(r, REGISTRY['tushare-stock-basic'], 'sh600519'); }); assert.equal(result.reason, 'INVALID_ENVELOPE');
  }
  const { validEvents } = load('events');
  for (const id of [{ toString: null }, ['123']]) {
    const item = { id, code: 'sz000001', title: '公告', publisher: 'CNINFO', publishedAt: '2026-10-23T00:00:00+08:00', eventAt: null, url: 'https://static.cninfo.com.cn/finalpage/2026-10-23/123.PDF', kind: 'filing', verifiedIssuer: true };
    let valid; assert.doesNotThrow(() => { valid = validEvents({ items: [item], searchLinks: [], coverage: {}, sourceStatus: 'complete' }); }); assert.equal(valid, false);
  }
});
test('unexpected validation errors settle fake child close once as INVALID_ENVELOPE', async () => {
  const { EventEmitter } = require('node:events'); const { PassThrough } = require('node:stream');
  const { createPythonWorker } = load('python-worker'); const context = load('context'); const original = context.validContext;
  const child = new EventEmitter(); child.pid = 123; child.stdout = new PassThrough(); const ac = new AbortController(); let thrown = null;
  context.validContext = () => { throw Error('token=SECRET'); };
  try {
    const worker = createPythonWorker({ root: '/trusted/root', executable: '/trusted/python', spawn: () => child, kill: () => {} });
    const pending = worker({ code: 'sh600519', part: 'context', channel: 'tushare-stock-basic', budgetMs: 1000, signal: ac.signal });
    child.stdout.write(JSON.stringify(contextSample()));
    try { child.emit('close', 0); } catch (e) { thrown = e; ac.abort(); child.emit('close', null); }
    const r = await pending; assert.equal(thrown, null); assert.equal(r.reason, 'INVALID_ENVELOPE'); assert.equal(JSON.stringify(r).includes('SECRET'), false);
    assert.equal(child.listenerCount('close'), 0); assert.equal(child.stdout.listenerCount('data'), 0);
  } finally { context.validContext = original; }
});
test('context releases Python permit before bounded legacy work and preserves verified comparison', async () => {
  const { createResearchProviders } = load('providers'); const { createScheduler } = load('scheduler'); const { createLimiter } = load('limiter');
  const kd = require('./kd-providers.cjs'); const original = { createProviders: kd.createProviders, createTransport: kd.createTransport };
  const limiter = createLimiter({ maxConcurrent: 1, perProvider: 1 }); let legacyCalls = 0; let timeout;
  kd.createTransport = options => { timeout = options.timeoutMs; return () => { throw Error('no network'); }; };
  kd.createProviders = options => ({ handle: async () => { legacyCalls++; assert.equal(limiter.stats().active, 0); assert.ok(options.timeoutMs <= 3000); return { status: 200, body: { ok: true, data: { code: 'sh600519', industry: '不应覆盖申万分类' } } }; } });
  try {
    const api = createResearchProviders({ scheduler: createScheduler({ limiter }), worker: async r => { assert.equal(limiter.stats().active, 1); assert.ok(r.budgetMs <= 12000); return contextSample(); } });
    const r = await api.handle('/api/research', new URLSearchParams('code=sh600519&part=context'));
    assert.equal(r.status, 200); assert.equal(r.body.data.stockReturnPct, 1); assert.equal(r.body.data.industry.code, '801120.SI');
    assert.equal(r.body.provenance.fetchedAt, contextSample().provenance.fetchedAt); assert.equal(legacyCalls, 1); assert.ok(timeout <= 3000);
  } finally { Object.assign(kd, original); }
});
test('new worker channels reject cross-part and mismatched identity envelopes', async () => {
  const { createPythonWorker } = load('python-worker'); const { REGISTRY } = load('registry');
  const { EventEmitter } = require('node:events'); const { PassThrough } = require('node:stream');
  const registry = { ...REGISTRY, 'tushare-stock-basic': { ...REGISTRY['tushare-stock-basic'], accepted: true }, 'cninfo-filings': { ...REGISTRY['cninfo-filings'], accepted: true } };
  let spawned = 0; let child;
  const w = createPythonWorker({ root: '/trusted/root', executable: '/trusted/python', registry, spawn: () => {
    spawned++; child = new EventEmitter(); child.pid = 123; child.stdout = new PassThrough(); return child;
  } });
  for (const [part, channel] of [['events', 'tushare-stock-basic'], ['context', 'cninfo-filings'], ['prices', 'cninfo-filings']]) assert.equal((await w({ code: 'sh600519', part, channel, budgetMs: 1000 })).reason, 'INVALID_REQUEST');
  assert.equal(spawned, 0);
  const meta = registry['tushare-stock-basic'];
  const data = { securityKind: 'stock', industry: null, stockReturnPct: null, industryReturnPct: null, indexReturnPct: null, comparisonDate: null, frontRowEvidence: [], coverageReasons: [], identity: { code: 'sz000001', tsCode: '000001.SZ', name: '平安银行', exchange: 'SZSE', market: '主板', listDate: '1991-04-03', listStatus: 'L', provider: 'Tushare' } };
  const provenance = { dataset: 'context', frequency: 'reference', universeId: null, timestampPrecision: 'unknown', provider: 'Tushare', channel: meta.channel, upstreamOrigin: null, methodologyVersion: meta.methodologyVersion, tradeDate: null, asOf: null, fetchedAt: '2026-10-26T08:50:00+08:00', dataMode: 'unverified', stale: true, unit: 'none', adjustment: 'none', expected: 1, received: 1, complete: false };
  const p = w({ code: 'sh600519', part: 'context', channel: meta.channel, budgetMs: 1000 });
  child.stdout.write(JSON.stringify({ status: 'partial', data, provenance })); child.emit('close', 0);
  assert.equal((await p).reason, 'INVALID_ENVELOPE');
});
test('context preserves provider board ID; undated comparisons remain null', () => {
  const { mergeLegacyContext } = load('context'); assert.equal(typeof mergeLegacyContext, 'function');
  const context = { securityKind: 'stock', industry: null, stockReturnPct: null, industryReturnPct: null, indexReturnPct: null, comparisonDate: null, frontRowEvidence: [] };
  const result = mergeLegacyContext(context, { code: 'sh600519', industry: '白酒', industryCode: 'BK0896' }, null, 'sh600519');
  assert.deepEqual(result.industry, { code: 'BK0896', name: '白酒', provider: 'Eastmoney', membershipAsOf: null });
  assert.equal(result.stockReturnPct, null); assert.equal(result.comparisonDate, null); assert.deepEqual(result.frontRowEvidence, []);
  assert.equal(mergeLegacyContext(context, { industry: '白酒' }, null, 'sh600519').industry, null);
});
test('official navigation fallback is not a fabricated event', () => {
  const { unavailableEvents, safeOfficialUrl } = load('events'); assert.equal(typeof unavailableEvents, 'function');
  const r = unavailableEvents('bj920001', 'SOURCE_UNAVAILABLE', []);
  assert.equal(r.body.state, 'unavailable'); assert.equal(r.body.data, null);
  assert.equal(r.body.navigation.items, undefined); assert.match(r.body.navigation.searchLinks[0].url, /^https:\/\/www.bse.cn\//);
  for (const u of ['https://127.0.0.1/a', 'https://static.cninfo.com.cn/finalpage/../x.pdf', 'https://static.cninfo.com.cn/finalpage/a.pdf?token=x']) assert.equal(safeOfficialUrl(u), null);
});
test('official event envelope binds expected code, PDF ID and actual publication time', () => {
  const { parseEnvelope } = load('python-envelope'); const { REGISTRY } = load('registry'); const m = REGISTRY['cninfo-filings'];
  const body = { status: 'ok', data: { items: [{ id: '123', code: 'sz000001', title: '公告', publisher: 'CNINFO', publishedAt: '2026-10-23T00:00:00+08:00', eventAt: null, url: 'https://static.cninfo.com.cn/finalpage/2026-10-23/123.PDF', kind: 'filing', verifiedIssuer: true }], searchLinks: [], coverage: { start: '2026-09-26', end: '2026-10-26', lookbackDays: 30, reportedTotal: 1, received: 1, complete: true, truncated: false, pagesFetched: 1 }, sourceStatus: 'complete' },
    provenance: { ...contextSample().provenance, dataset: 'events', frequency: 'event', provider: 'CNINFO', upstreamOrigin: 'CNINFO', channel: m.channel, methodologyVersion: m.methodologyVersion, complete: true } };
  assert.equal(parseEnvelope(body, m, 'sz000001').status, 'ok');
  for (const change of [r => { r.data.items[0].url = 'https://static.cninfo.com.cn/finalpage/2026-10-23/wrong.PDF'; }, r => { r.data.items[0].code = 'sh600519'; }, r => { r.data.items[0].publishedAt = '2026-10-26T23:00:00+08:00'; }, r => { r.provenance.fetchedAt = '2026-99-99T08:00:00+08:00'; }]) {
    const r = structuredClone(body); change(r); assert.equal(parseEnvelope(r, m, 'sz000001').reason, 'INVALID_ENVELOPE');
  }
});
test('registered context/events routes use scheduler and worker; health remains passive', async () => {
  const { createResearchProviders } = load('providers'); const calls = [];
  const health = {}; const scheduler = { health: () => health, select: async (_key, cs) => {
    const c = cs[0]; const r = await c.run({ channel: c.channel, budgetMs: 12000 }); health[c.channel] = { lastStatus: 'error' }; return r;
  } };
  const api = createResearchProviders({ scheduler, worker: async r => { calls.push(r); return { status: 'error', reason: 'SOURCE_UNAVAILABLE' }; } });
  for (const part of ['context', 'events']) {
    const result = await api.handle('/api/research', new URLSearchParams({ code: 'sh600519', part }));
    assert.equal(result.body.state, 'unavailable'); assert.notEqual(result.body.reason, 'CAPABILITY_NOT_READY');
  }
  assert.deepEqual(calls.map(c => c.channel), ['tushare-stock-basic', 'cninfo-filings']);
  const count = calls.length; const h = await api.handle('/api/research-health', new URLSearchParams());
  assert.equal(calls.length, count); assert.equal(h.body.data.channels.find(c => c.channel === 'cninfo-filings').status, 'error');
});
test('unsupported official scope never starts a worker or poisons CNINFO health', async () => {
  const { createResearchProviders } = load('providers'); let calls = 0;
  const api = createResearchProviders({ worker: async () => { calls++; throw Error('must not run'); } });
  for (const code of ['bj920964', 'bj920001', 'bj920002', 'sh000001', 'sz600519']) {
    const r = await api.handle('/api/research', new URLSearchParams({ code, part: 'events' }));
    assert.equal(r.status, 503); assert.equal(r.body.data, null); assert.deepEqual(r.body.attempts, []);
    assert.equal(r.body.reason, code.startsWith('bj') ? 'UNSUPPORTED_MARKET' : 'INSTRUMENT_TYPE_UNVERIFIED');
  }
  assert.equal(calls, 0); const h = await api.handle('/api/research-health', new URLSearchParams());
  const cn = h.body.data.channels.find(c => c.channel === 'cninfo-filings'); assert.equal(cn.status, 'not_checked'); assert.equal(cn.failures, 0);
});
