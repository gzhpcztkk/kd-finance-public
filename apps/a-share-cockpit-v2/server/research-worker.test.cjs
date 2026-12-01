'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const fs = require('node:fs');
const { createPythonWorker } = fs.existsSync(`${__dirname}/research/python-worker.cjs`) ? require('./research/python-worker.cjs') : {};
const tick = () => new Promise(resolve => setImmediate(resolve));
function fixture() {
  const child = new EventEmitter(); child.pid = 12345; child.stdout = new PassThrough();
  const kills = []; const spawns = [];
  return { child, kills, spawns, worker: () => createPythonWorker({ root: '/trusted/root', executable: '/trusted/python3', spawn: (...args) => { spawns.push(args); return child; }, kill: (...args) => kills.push(args) }) };
}
const request = { code: 'sh600519', part: 'prices', channel: 'tencent-qfq', budgetMs: 1000 };
const output = () => ({ status: 'partial', data: { bars: [{ date: '2026-10-23', open: 1, high: 2, low: 1, close: 2, volumeHands: 3, amountYuan: null }], stockIdentityVerified: false },
  provenance: { dataset: 'prices', frequency: 'daily', universeId: null, timestampPrecision: 'trade_date', provider: 'Tencent', upstreamOrigin: 'Tencent', channel: 'tencent-qfq', methodologyVersion: 'tencent-qfq-volume-display-precision-verified-v3', tradeDate: '2026-10-23', asOf: '2026-10-23', fetchedAt: '2026-10-26T08:00:00+08:00', dataMode: 'latest_close', stale: false, unit: 'CNY', adjustment: 'qfq', expected: 180, received: 1, complete: false }, warnings: [], attempts: [] });

test('trusted absolute configuration and request allowlist precede any spawn', async () => {
  assert.equal(typeof createPythonWorker, 'function');
  assert.throws(() => createPythonWorker({ root: 'relative', executable: '/python' }), /INVALID_CONFIG/);
  const f = fixture(); const worker = f.worker();
  for (const changes of [{ code: 'sh600519;id' }, { part: 'x' }, { channel: 'unknown' }, { channel: 'eastmoney-live', part: 'flow' }, { budgetMs: Infinity }]) {
    assert.equal((await worker({ ...request, ...changes })).reason, 'INVALID_REQUEST');
  }
  assert.equal(f.spawns.length, 0);
});

test('market worker uses fixed separate module argv and null identity only', async () => {
  const f = fixture(); const worker = f.worker();
  const promise = worker({code:null,part:'market',channel:'tushare-emotion',budgetMs:1000});
  assert.equal(f.spawns.length,1);
  assert.deepEqual(f.spawns[0][1],['-B','-m','data_sources.cockpit_emotion','--days','3']);
  f.child.stdout.write(JSON.stringify({status:'error',reason:'TIMEOUT'}));f.child.emit('close',1);
  assert.equal((await promise).reason,'TIMEOUT');
  const bad = fixture();assert.equal((await bad.worker()({code:'sh600519',part:'market',channel:'tushare-emotion',budgetMs:1000})).reason,'INVALID_REQUEST');
  assert.equal(bad.spawns.length,0);
});

test('Python runs fixed argv without shell, bytes/no-stderr boundary, and original provenance', async () => {
  const f = fixture(); const p = f.worker()(request);
  const [exe, args, opts] = f.spawns[0]; assert.equal(exe, '/trusted/python3');
  assert.deepEqual(args, ['-B', '-m', 'data_sources.cockpit_research', 'sh600519', 'prices', '--channel', 'tencent-qfq']);
  assert.equal(opts.shell, false); assert.equal(opts.detached, true); assert.equal(opts.cwd, '/trusted/root');
  assert.deepEqual(opts.stdio, ['ignore', 'pipe', 'ignore']); assert.equal(opts.env.PYTHONDONTWRITEBYTECODE, '1');
  f.child.stdout.write(JSON.stringify(output())); f.child.emit('close', 0);
  const r = await p; assert.equal(r.data.bars[0].volumeHands, 3); assert.equal(r.provenance.fetchedAt, output().provenance.fetchedAt);
  assert.equal(f.child.listenerCount('error'), 0); assert.equal(f.child.stdout.listenerCount('data'), 0);
});

test('worker overwrites inherited research budget with the bounded actual attempt share',async()=>{
 const previous=process.env.KD_RESEARCH_BUDGET_MS;process.env.KD_RESEARCH_BUDGET_MS='999999';
 try{
  const f=fixture();const pending=f.worker()({...request,budgetMs:2345.6});
  assert.equal(f.spawns[0][2].env.KD_RESEARCH_BUDGET_MS,'2345');
  f.child.stdout.write(JSON.stringify(output()));f.child.emit('close',0);await pending;
 }finally{if(previous===undefined)delete process.env.KD_RESEARCH_BUDGET_MS;else process.env.KD_RESEARCH_BUDGET_MS=previous;}
});

test('abort kills only own group and does not settle/release before child close', async () => {
  const f = fixture(); const ac = new AbortController(); let done = false;
  const p = f.worker()({ ...request, signal: ac.signal }).then(r => { done = true; return r; });
  ac.abort(); await tick(); assert.deepEqual(f.kills, [[-12345, 'SIGKILL']]); assert.equal(done, false);
  f.child.emit('close', null); assert.equal((await p).reason, 'ABORTED'); assert.equal(f.child.listenerCount('close'), 0);
});

test('stdout cap kills and awaits close; malformed, nonzero, error output never leaks private text', async () => {
  const f = fixture(); let done = false; const p = f.worker()(request).then(r => { done = true; return r; });
  f.child.stdout.write(Buffer.alloc(2 * 1024 * 1024 + 1)); await tick(); assert.equal(done, false);
  assert.deepEqual(f.kills, [[-12345, 'SIGKILL']]); f.child.emit('close', 1); assert.equal((await p).reason, 'OUTPUT_LIMIT');
  for (const [text, code, reason] of [['token=SECRET https://private', 0, 'INVALID_JSON'], ['{}', 0, 'INVALID_ENVELOPE'], [JSON.stringify({ status: 'error', reason: 'token=SECRET', data: null }), 0, 'SOURCE_UNAVAILABLE'], ['token=SECRET', 1, 'PROCESS_EXIT']]) {
    const next = fixture(); const pending = next.worker()(request); next.child.stdout.write(text); next.child.emit('close', code);
    const result = await pending; assert.equal(result.reason, reason); assert.ok(!JSON.stringify(result).includes('SECRET'));
  }
});

test('spawn errors settle once without leaking exception; timeout uses remaining attempt budget', async () => {
  const f = fixture(); f.child.pid = undefined;
  const p = f.worker()(request); f.child.emit('error', Error('token=SECRET')); assert.equal((await p).reason, 'SPAWN_ERROR');
  const g = fixture(); let timer; let cleared = 0;
  const worker = createPythonWorker({ root: '/trusted', executable: '/python', spawn: () => g.child, kill: (...x) => g.kills.push(x), setTimeout: (fn, ms) => { assert.equal(ms, 27); timer = fn; return 1; }, clearTimeout: () => { cleared++; } });
  const q = worker({ ...request, budgetMs: 27 }); timer(); assert.deepEqual(g.kills, [[-12345, 'SIGKILL']]); g.child.emit('close', null); assert.equal((await q).reason, 'TIMEOUT'); assert.equal(cleared, 1);
});

test('success schema rejects unbounded rows and arbitrary credential strings', async () => {
  for (const modify of [r => { r.data.bars = Array(181).fill(r.data.bars[0]); }, r => { r.provenance.asOf = 'https://private?token=SECRET'; }, r => { r.data.secret = 'SECRET'; }]) {
    const f = fixture(); const p = f.worker()(request); const r = output(); modify(r); f.child.stdout.write(JSON.stringify(r)); f.child.emit('close', 0);
    const result = await p; assert.equal(result.reason, 'INVALID_ENVELOPE'); assert.ok(!JSON.stringify(result).includes('SECRET'));
  }
});

test('exposed Retry-After metadata survives controlled error normalization', async () => {
  const f = fixture(); const p = f.worker()(request);
  f.child.stdout.write(JSON.stringify({ status: 'error', reason: 'RATE_LIMITED', data: null, retryAfterMs: 180000 })); f.child.emit('close', 0);
  assert.equal((await p).retryAfterMs, 180000);
});

test('all three daily flow definitions retain supplier fields without averaging', async () => {
  for (const channel of ['tushare-dc', 'tushare-moneyflow', 'tushare-ths']) {
    const { REGISTRY } = require('./research/registry.cjs'); const meta = REGISTRY[channel];
    const f = fixture(); const p = f.worker()({ ...request, part: 'flow', channel });
    const provenance = { ...output().provenance, dataset: 'flow', channel, provider: 'Tushare', upstreamOrigin: meta.upstreamOrigin, methodologyVersion: meta.methodologyVersion, adjustment: 'none', expected: 20 };
    const row = { date: '2026-10-23', mainNetYuan: null, mainNetPct: null, largeNetYuan: null, extraLargeNetYuan: null, buyYuan: null, sellYuan: null };
    if (channel === 'tushare-moneyflow') Object.assign(row, { netYuan: 0, netDefinition: 'supplier active-order L2 net; not bucket difference or main net', supplierBucketsYuan: { buy_sm: 0, sell_sm: null } });
    if (channel === 'tushare-ths') Object.assign(row, { netYuan: -3, netDefinition: 'THS supplier net; not asserted equivalent to Eastmoney main net', supplierBucketsYuan: { lgNet: 0 } });
    const data = { snapshot: null, snapshotProvenance: null, series: [{ methodologyVersion: meta.methodologyVersion, provenance, rows: [row] }] };
    f.child.stdout.write(JSON.stringify({ status: 'partial', data, provenance })); f.child.emit('close', 0);
    assert.deepEqual((await p).data, data);
  }
});

test('normal exit-one safe errors retain permission and rate limit metadata; never accept nonzero success', async () => {
  for (const reason of ['PERMISSION_DENIED', 'RATE_LIMITED']) {
    const f = fixture(); const p = f.worker()(request);
    f.child.stdout.write(JSON.stringify({ status: 'error', reason, data: null, provenance: null, warnings: [], attempts: [], retryAfterMs: 180000 })); f.child.emit('close', 1);
    const r = await p; assert.equal(r.reason, reason); assert.equal(r.retryAfterMs, 180000);
  }
  for (const text of [JSON.stringify(output()), '{}', 'token=SECRET https://private']) {
    const f = fixture(); const p = f.worker()(request); f.child.stdout.write(text); f.child.emit('close', 1);
    const r = await p; assert.equal(r.reason, 'PROCESS_EXIT'); assert.equal(r.data, null); assert.ok(!JSON.stringify(r).includes('SECRET'));
  }
});

test('worker binds provider and explicit origin to registry and requires provenance contract fields', async () => {
  for (const key of Object.keys(output().provenance)) {
    const f = fixture(); const p = f.worker()(request); const body = output(); delete body.provenance[key];
    f.child.stdout.write(JSON.stringify(body)); f.child.emit('close', 0);
    assert.equal((await p).reason, 'INVALID_ENVELOPE', `missing ${key}`);
  }
  for (const change of [{ provider: 'Eastmoney' }, { provider: 'Tushare' }, { upstreamOrigin: 'THS' }, { upstreamOrigin: 'Eastmoney' }, { upstreamOrigin: null }]) {
    const f = fixture(); const p = f.worker()(request); const body = output(); Object.assign(body.provenance, change);
    f.child.stdout.write(JSON.stringify(body)); f.child.emit('close', 0); assert.equal((await p).reason, 'INVALID_ENVELOPE');
  }
});

test('real worker-to-scheduler permission blocks equivalent alias without disabling Tencent fallback', async () => {
  const { REGISTRY } = require('./research/registry.cjs'); const { createScheduler } = require('./research/scheduler.cjs'); const { createLimiter } = require('./research/limiter.cjs');
  const registry = { ...REGISTRY, alias: { ...REGISTRY['tushare-qfq'], channel: 'alias' } }; const calls = [];
  const worker = createPythonWorker({ root: '/trusted', executable: '/python', registry, kill: () => {}, spawn: (_exe, args) => {
    const child = new EventEmitter(); child.pid = 12345; child.stdout = new PassThrough(); const channel = args.at(-1); calls.push(channel);
    queueMicrotask(() => { child.stdout.write(JSON.stringify(channel === 'tencent-qfq' ? output() : { status: 'error', reason: 'PERMISSION_DENIED', data: null, provenance: null, warnings: [], attempts: [] })); child.emit('close', channel === 'tencent-qfq' ? 0 : 1); });
    return child;
  } });
  const s = createScheduler({ registry, limiter: createLimiter() });
  const candidates = ['tushare-qfq', 'alias', 'tencent-qfq'].map(channel => ({ channel, run: opts => worker({ ...opts, code: request.code, part: 'prices' }) }));
  const r = await s.select('prices:sh600519', candidates);
  assert.equal(r.attempts[0].reason, 'PERMISSION_DENIED'); assert.equal(r.attempts[1].reason, 'PERMISSION_DENIED');
  assert.equal(r.channel, 'tencent-qfq'); assert.deepEqual(calls, ['tushare-qfq', 'tencent-qfq']);
  const next = await s.select('prices:another', [candidates[0]]); assert.equal(next.attempts[0].reason, 'PERMISSION_DENIED'); assert.equal(calls.length, 2);
});

test('successful verified Tencent method emits fixed unit evidence code, never raw warning text', async () => {
  const f = fixture(); const p = f.worker()(request); const body = output(); body.warnings = ['token=SECRET https://private'];
  f.child.stdout.write(JSON.stringify(body)); f.child.emit('close', 0); const r = await p;
  assert.ok(r.warnings.includes('TENCENT_VOLUME_HANDS_SAME_STOCK_DATE_VERIFIED_V3')); assert.ok(!JSON.stringify(r).includes('SECRET'));
});
