'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const load = name => fs.existsSync(`${__dirname}/research/${name}.cjs`) ? require(`./research/${name}.cjs`) : {};
const { createScheduler } = load('scheduler');
const { createLimiter } = load('limiter');
const { REGISTRY } = load('registry');
const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
const registry = Object.freeze(Object.fromEntries(['a', 'b', 'c', 'd'].map(channel => [channel,
  Object.freeze({ dataset: 'flow', channel, provider: channel, resources: [channel], permission: channel, accepted: true, methodologyVersion: channel, upstreamOrigin: null })])));
const current = (data = 0) => ({ status: 'ok', data, provenance: { stale: false, dataMode: 'latest_close', asOf: '2026-10-23', tradeDate: '2026-10-23', fetchedAt: 'original' } });
const fail = (reason = 'TIMEOUT') => ({ status: 'error', data: null, reason });
const candidate = (channel, run) => ({ channel, run });
function clock() {
  let time = 0; const timers = new Map(); let id = 0;
  return { now: () => time, setTimeout(fn, ms) { timers.set(++id, { at: time + ms, fn }); return id; }, clearTimeout(i) { timers.delete(i); },
    async advance(ms) { time += ms; for (const [i, t] of [...timers]) if (t.at <= time) { timers.delete(i); t.fn(); } await tick(); } };
}

test('production registry is immutable, explicit about scope, and excludes unqualified live flow', () => {
  assert.ok(REGISTRY);
  assert.ok(Object.isFrozen(REGISTRY));
  assert.equal(REGISTRY['eastmoney-live'].accepted, false);
  assert.deepEqual(REGISTRY['tencent-qfq'].resources, ['tencent', 'tushare']);
  for (const r of Object.values(REGISTRY)) { assert.ok(Object.isFrozen(r)); assert.ok(r.evidenceScope.includes('identity')); }
  assert.equal(REGISTRY['tushare-moneyflow'].upstreamOrigin, null);
});

test('ordered bounded selection preserves zero and sanitizes failures', async () => {
  assert.equal(typeof createScheduler, 'function');
  const calls = []; const s = createScheduler({ registry, limiter: createLimiter() });
  const r = await s.select('flow:sh600519', [candidate('a', async o => { calls.push(['a', o.budgetMs]); return fail(); }), candidate('b', async o => { calls.push(['b', o.budgetMs]); return current(); })]);
  assert.equal(r.data, 0); assert.deepEqual(calls.map(x => x[0]), ['a', 'b']);
  assert.ok(calls[0][1] <= 6000);
  assert.equal(r.attempts[0].reason, 'TIMEOUT');
  assert.equal(r.results.length, 1);
});

test('rejects unknown/unaccepted channels and only runs three unique accepted candidates', async () => {
  const s = createScheduler({ registry, limiter: createLimiter() }); let calls = 0;
  const r = await s.select('flow:x', ['unknown', 'a', 'a', 'b', 'c', 'd'].map(c => candidate(c, async () => { calls++; return fail('https://secret'); })));
  assert.equal(calls, 3); assert.equal(r.attempts.length, 3);
  assert.ok(!JSON.stringify(r).includes('secret'));
  const p = createScheduler();
  assert.equal((await p.select('flow:x', [candidate('eastmoney-live', async () => current())])).data, null);
});

test('current wins over retained historical; check results remain separate and unaveraged', async () => {
  const s = createScheduler({ registry, limiter: createLimiter() });
  const historical = { ...current(9), status: 'partial', provenance: { stale: true, dataMode: 'historical', tradeDate: '2026-10-22' } };
  const r = await s.select('flow:x', [candidate('a', async () => historical), candidate('b', async () => current(0)), candidate('c', async () => current(7))], { check: true });
  assert.equal(r.data, 0); assert.equal(r.results.length, 3);
  assert.deepEqual(r.results.map(x => x.data), [9, 0, 7]);
  assert.equal((await s.select('flow:old', [candidate('a', async () => historical)])).data, 9);
});

test('attempt deadlines reserve fallback budget and include queue time', async () => {
  const c = clock(); const limiter = createLimiter(c); const calls = [];
  const s = createScheduler({ ...c, registry, limiter, budgetMs: 120 });
  const pending = s.select('flow:x', [candidate('a', o => { calls.push('a'); return new Promise(resolve => o.signal.addEventListener('abort', () => resolve(fail()), { once: true })); }), candidate('b', async () => { calls.push('b'); return current(); })]);
  await tick(); await c.advance(60); const r = await pending;
  assert.deepEqual(calls, ['a', 'b']); assert.equal(r.data, 0);
  const release = await limiter.acquire(['a']); const release2 = await limiter.acquire(['a']);
  const queued = s.select('flow:queued', [candidate('a', async () => { throw Error('must not start'); })]);
  await tick(); await c.advance(120); assert.equal((await queued).attempts[0].reason, 'TIMEOUT'); release(); release2();
});

test('same-key consumers deduplicate; one cancellation leaves others alive; all cancellations abort work', async () => {
  const s = createScheduler({ registry, limiter: createLimiter() }); const gate = deferred(); let calls = 0; let signal;
  const candidates = [candidate('a', async o => { calls++; signal = o.signal; return gate.promise; })];
  const a = new AbortController(); const b = new AbortController();
  const p = s.select('flow:x', candidates, { signal: a.signal }); const q = s.select('flow:x', candidates, { signal: b.signal });
  await tick(); a.abort(); assert.equal((await p).reason, 'ABORTED'); assert.equal(signal.aborted, false);
  gate.resolve(current()); assert.equal((await q).data, 0); assert.equal(calls, 1); assert.equal(s.inflightSize(), 0);
  const d = new AbortController(); const all = s.select('flow:y', [candidate('a', o => new Promise(resolve => { o.signal.addEventListener('abort', () => resolve(fail('ABORTED'))); }))], { signal: d.signal });
  await tick(); d.abort(); assert.equal((await all).reason, 'ABORTED'); await tick(); assert.equal(s.inflightSize(), 0);
});

test('cache TTLs, LRU cap, temporal identity, midnight and provenance preservation', async () => {
  let time = Date.parse('2026-10-23T06:00:00Z'); let calls = 0;
  const s = createScheduler({ registry, limiter: createLimiter({ now: () => time }), now: () => time });
  const cs = [candidate('a', async () => { calls++; return current(); })];
  const a = await s.select('flow:x', cs, { identity: { completedDate: '2026-10-23', adjustment: null, methodologyVersion: 'a' } });
  time += 29999; const b = await s.select('flow:x', cs, { identity: { completedDate: '2026-10-23', adjustment: null, methodologyVersion: 'a' } });
  assert.equal(calls, 1); assert.equal(a.provenance.fetchedAt, b.provenance.fetchedAt);
  time++; await s.select('flow:x', cs); assert.equal(calls, 2);
  await s.select('flow:x', cs, { identity: { completedDate: '2026-10-24' } }); assert.equal(calls, 3);
  time += 86400000; await s.select('flow:x', cs, { identity: { completedDate: '2026-10-24' } }); assert.equal(calls, 4);
  for (let i = 0; i < 260; i++) await s.select(`flow:${i}`, cs);
  assert.equal(s.cacheSize(), 256);
  let qcalls = 0; const q = [candidate('a', async () => { qcalls++; return current(); })];
  await s.select('quote:x', q); time += 5000; await s.select('quote:x', q); assert.equal(qcalls, 2);
  let fcalls = 0; const f = [candidate('b', async () => { fcalls++; return fail(); })];
  await s.select('flow:failure', f); time += 2999; await s.select('flow:failure', f); assert.equal(fcalls, 1);
  time++; await s.select('flow:failure', f); assert.equal(fcalls, 2);
});

test('three failures cool down, one user-driven half-open probe, Retry-After extends pause', async () => {
  let time = 0; let calls = 0; const s = createScheduler({ registry, limiter: createLimiter({ now: () => time }), now: () => time });
  const cs = [candidate('a', async () => { calls++; return fail(); })];
  for (let i = 0; i < 3; i++) await s.select(`flow:${i}`, cs);
  await s.select('flow:blocked', cs); assert.equal(calls, 3); assert.equal(s.health().a.failures, 3);
  time = 60000; const gate = deferred(); const probe = [candidate('a', async () => { calls++; return gate.promise; })];
  const p = s.select('flow:probe', probe); await tick();
  assert.equal((await s.select('flow:other', probe)).attempts[0].reason, 'COOLDOWN'); gate.resolve(current()); await p; assert.equal(calls, 4);
  await s.select('flow:429', [candidate('b', async () => ({ ...fail('RATE_LIMITED'), retryAfterMs: 120000 }))]);
  time += 60000; assert.equal((await s.select('flow:429other', [candidate('b', async () => current())])).attempts[0].reason, 'COOLDOWN');
});

test('permission denial blocks aliases sharing permission and never exposes exception text', async () => {
  const regs = { ...registry, b: { ...registry.b, permission: 'a' } }; let second = 0;
  const s = createScheduler({ registry: regs, limiter: createLimiter() });
  const r = await s.select('flow:x', [candidate('a', async () => fail('PERMISSION_DENIED')), candidate('b', async () => { second++; return current(); })]);
  assert.equal(second, 0); assert.equal(r.attempts[1].reason, 'PERMISSION_DENIED');
  const e = await s.select('flow:error', [candidate('c', async () => { throw Error('token=secret https://private'); })]);
  assert.ok(!JSON.stringify(e).includes('secret'));
});

test('limiter reserves one global and all companion providers atomically, with abortable queue', async () => {
  const l = createLimiter(); const releases = await Promise.all([l.acquire(['tushare', 'tencent']), l.acquire(['tushare']), l.acquire(['sina']), l.acquire(['eastmoney'])]);
  assert.equal(l.stats().active, 4); let started = false;
  const p = l.acquire(['tushare']).then(r => { started = true; return r; });
  releases[2](); await tick(); assert.equal(started, false); releases[0](); const r = await p; r(); releases[1](); releases[3]();
  const a = await l.acquire(['x']); const b = await l.acquire(['x']); const abort = new AbortController();
  const queued = l.acquire(['x'], { signal: abort.signal }); abort.abort(); await assert.rejects(queued, { code: 'ABORTED' }); a(); b(); assert.equal(l.stats().active, 0);
});

test('09:15 and 15:00 boundaries invalidate cache without manufacturing a completed session', async () => {
  let time = Date.parse('2026-10-26T01:14:59Z'); let calls = 0;
  const s = createScheduler({ registry, now: () => time, limiter: createLimiter({ now: () => time }) });
  const cs = [candidate('a', async () => { calls++; return current(); })];
  await s.select('flow:x', cs); time += 1000; const r = await s.select('flow:x', cs);
  assert.equal(calls, 2); assert.equal(r.provenance.tradeDate, '2026-10-23');
  time = Date.parse('2026-10-26T06:59:59Z'); await s.select('flow:x', cs); time += 1000; await s.select('flow:x', cs); assert.equal(calls, 4);
});

test('expired half-open timeout remains a single actual probe until underlying operation settles', async () => {
  const c = clock(); const s = createScheduler({ ...c, registry, limiter: createLimiter(c), budgetMs: 100 });
  for (let i = 0; i < 3; i++) await s.select(`flow:f${i}`, [candidate('a', async () => fail())]);
  await c.advance(60000); const gate = deferred(); let calls = 0;
  const cs = [candidate('a', async () => { calls++; return gate.promise; })];
  const p = s.select('flow:probe', cs); await tick(); await c.advance(100); await p;
  await c.advance(60000); const second = s.select('flow:second', cs); await tick(); await c.advance(100); const q = await second;
  assert.equal(q.attempts[0].reason, 'COOLDOWN'); assert.equal(calls, 1); gate.resolve(fail()); await tick();
});

test('configured smaller controller caps do not create independent global pools', async () => {
  const limiter = createLimiter(); const s = createScheduler({ registry, limiter, maxConcurrent: 1 }); const gates = [deferred(), deferred()]; let calls = 0;
  const cs = [candidate('a', async () => { const i = calls++; return gates[i].promise; })];
  const a = s.select('flow:one', cs); const b = s.select('flow:two', cs); await tick(); assert.equal(calls, 1);
  gates[0].resolve(current()); await a; await tick(); assert.equal(calls, 2); gates[1].resolve(current()); await b;
});

test('total budget starts at select invocation, not a later task microqueue', async () => {
  const c = clock(); let calls = 0;
  const s = createScheduler({ ...c, registry, limiter: createLimiter(c), budgetMs: 100 });
  const p = s.select('flow:queued-before-start', [candidate('a', async () => { calls++; return current(); })]);
  await c.advance(100); const result = await p;
  assert.equal(calls, 0); assert.equal(result.reason, 'TIMEOUT');
});

test('formal intraday snapshot wins over historical; undefined intraday does not displace it', async () => {
  const s = createScheduler({ registry, limiter: createLimiter() });
  const historical = { ...current(9), provenance: { stale: true, dataMode: 'historical' } };
  const r = await s.select('flow:modes', [candidate('a', async () => historical), candidate('b', async () => ({ ...current(7), provenance: { stale: false, dataMode: 'intraday_snapshot' } })), candidate('c', async () => ({ ...current(8), provenance: { stale: false, dataMode: 'intraday' } }))], { check: true });
  assert.equal(r.data, 7); assert.equal(r.retainedHistorical, false);
  const unverified = await s.select('flow:undefined-mode', [candidate('a', async () => historical), candidate('b', async () => ({ ...current(8), provenance: { stale: false, dataMode: 'intraday' } }))]);
  assert.equal(unverified.data, 9); assert.equal(unverified.retainedHistorical, true);
});

test('production qfq permissions are not falsely equated when rejected capability is unknown', async () => {
  const s = createScheduler({ limiter: createLimiter() }); const calls = [];
  const r = await s.select('prices:sh600519', [candidate('tushare-qfq', async () => { calls.push('tushare-qfq'); return fail('PERMISSION_DENIED'); }), candidate('tencent-qfq', async () => { calls.push('tencent-qfq'); return current(); })]);
  assert.deepEqual(calls, ['tushare-qfq', 'tencent-qfq']); assert.equal(r.data, 0);
});

for (const [failureReason, expectedCalls] of [['PERMISSION_DENIED', 1], ['SOURCE_UNAVAILABLE', 3]]) {
  test(`queued production channels recheck ${failureReason} after acquiring a permit`, async () => {
    const limiter = createLimiter(); const first = await limiter.acquire(['tushare']); const second = await limiter.acquire(['tushare']);
    const s = createScheduler({ limiter, maxConcurrent: 1 }); let calls = 0;
    const candidates = [candidate('tencent-qfq', async () => { calls++; return fail(failureReason); })];
    const requests = Array.from({ length: 6 }, (_, i) => s.select(`prices:sh${String(600000 + i)}`, candidates));
    await tick(); assert.equal(limiter.stats().queued, 6); first(); second();
    const results = await Promise.all(requests);
    assert.equal(calls, expectedCalls);
    assert.equal(s.health()['tencent-qfq'].failures, expectedCalls);
    assert.ok(results.slice(expectedCalls).every(r => r.attempts[0].reason === (failureReason === 'PERMISSION_DENIED' ? 'PERMISSION_DENIED' : 'COOLDOWN')));
    assert.equal(limiter.stats().active, 0);
  });
}

test('fresh same-tick subscriber replaces an aborted entry before its work microtask starts', async () => {
  const s = createScheduler({ registry, limiter: createLimiter() }); const ac = new AbortController(); let calls = 0;
  const candidates = [candidate('a', async () => { calls++; return current(); })];
  const old = s.select('flow:cancel-and-retry', candidates, { signal: ac.signal }); ac.abort();
  const fresh = s.select('flow:cancel-and-retry', candidates);
  assert.equal((await old).reason, 'ABORTED'); assert.equal((await fresh).data, 0); assert.equal(calls, 1);
});

test('old aborted cleanup cannot delete its replacement; close still gates the occupied slot', async () => {
  const limiter = createLimiter(); const s = createScheduler({ registry, limiter, maxConcurrent: 1 }); const ac = new AbortController(); const gates = [deferred(), deferred()]; let calls = 0;
  const candidates = [candidate('a', async () => gates[calls++].promise)];
  const old = s.select('flow:replacement', candidates, { signal: ac.signal }); await tick(); ac.abort();
  const fresh = s.select('flow:replacement', candidates); await old; await tick();
  const third = s.select('flow:replacement', candidates); const held = limiter.stats().active;
  gates[0].resolve(fail('ABORTED')); await tick(); gates[1].resolve(current());
  const [a, b] = await Promise.all([fresh, third]);
  assert.equal(held, 1); assert.equal(a.data, 0); assert.equal(b.data, 0); assert.equal(calls, 2); assert.equal(limiter.stats().active, 0); assert.equal(s.inflightSize(), 0);
});

test('queued requests admit only one half-open probe after the cooldown expires', async () => {
  const c = clock(); const limiter = createLimiter(c); const s = createScheduler({ ...c, limiter }); let calls = 0;
  for (let i = 0; i < 3; i++) await s.select(`prices:failure${i}`, [candidate('tencent-qfq', async () => fail())]);
  await c.advance(60000); const first = await limiter.acquire(['tushare']); const second = await limiter.acquire(['tushare']); const probe = deferred();
  const candidates = [candidate('tencent-qfq', async () => { calls++; return probe.promise; })];
  const pending = Array.from({ length: 5 }, (_, i) => s.select(`prices:probe${i}`, candidates)); await tick(); first(); second(); await tick();
  const admitted = calls; probe.resolve(fail()); const results = await Promise.all(pending);
  assert.equal(admitted, 1); assert.equal(calls, 1); assert.ok(results.slice(1).every(r => r.attempts[0].reason === 'COOLDOWN')); assert.equal(s.health()['tencent-qfq'].probing, false);
});

module.exports = { clock, tick, deferred };
