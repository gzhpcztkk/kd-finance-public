'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const { createTransport } = require('./kd-providers.cjs');
const { createLimiter, sharedLimiter, providerForHostname } = require('./research/limiter.cjs');
const { createScheduler } = require('./research/scheduler.cjs');
const { createPythonWorker } = require('./research/python-worker.cjs');
const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { resolve, promise }; };

test('legacy transports share global four and provider two across instances and research companions', async () => {
  const limiter = createLimiter(); const gates = Array.from({ length: 8 }, deferred); let calls = 0;
  const fetchImpl = async () => { const i = calls++; await gates[i].promise; return new Response('ok'); };
  const a = createTransport({ limiter, fetchImpl }); const b = createTransport({ limiter, fetchImpl });
  const jobs = [a('https://qt.gtimg.cn/a'), b('https://web.ifzq.gtimg.cn/b'), a('https://qt.gtimg.cn/c'),
    a('https://push2.eastmoney.com/a'), b('https://hq.sinajs.cn/a'), a('https://quote.cnbc.com/a')];
  await tick(); assert.equal(calls, 4); assert.equal(limiter.stats().active, 4); assert.equal(limiter.stats().providers.tencent, 2);
  for (const g of gates) g.resolve(); await Promise.all(jobs); assert.equal(limiter.stats().active, 0);
  const x = await limiter.acquire(['tushare']); const y = await limiter.acquire(['tushare']); let ran = false;
  const s = createScheduler({ limiter });
  const research = s.select('prices:sh600519', [{ channel: 'tencent-qfq', run: async () => { ran = true; return { status: 'error', reason: 'SOURCE_UNAVAILABLE' }; } }]);
  await tick(); assert.equal(ran, false); assert.equal(limiter.stats().active, 2);
  x(); await research; y(); assert.equal(limiter.stats().active, 0);
});

test('default controllers and default legacy transports use the same singleton', async () => {
  const releases = await Promise.all(Array.from({ length: 4 }, (_, i) => sharedLimiter.acquire([`held-${i}`])));
  let calls = 0; const fetchText = createTransport({ fetchImpl: async () => { calls++; return new Response('ok'); } });
  const legacy = fetchText('https://qt.gtimg.cn/'); const s1 = createScheduler(); const s2 = createScheduler({ maxConcurrent: 1 });
  const candidates = [{ channel: 'tushare-dc', run: async () => { calls++; return { status: 'error', reason: 'SOURCE_UNAVAILABLE' }; } }];
  const one = s1.select('flow:one', candidates); const two = s2.select('flow:two', candidates);
  await tick(); assert.equal(calls, 0); releases.forEach(r => r()); await Promise.all([legacy, one, two]); assert.equal(calls, 3);
});

test('queued legacy timeout counts queue time, aborted noncooperative fetch retains permit until done', async () => {
  const limiter = createLimiter(); const x = await limiter.acquire(['tencent']); const y = await limiter.acquire(['tencent']); let calls = 0;
  const transport = createTransport({ limiter, timeoutMs: 15, fetchImpl: async () => { calls++; return new Response('ok'); } });
  await assert.rejects(transport('https://qt.gtimg.cn/')); assert.equal(calls, 0); x(); y();
  const gate = deferred(); const ac = new AbortController();
  const stuck = createTransport({ limiter, fetchImpl: async () => { calls++; await gate.promise; return new Response('ok'); } });
  const job = stuck('https://qt.gtimg.cn/', { signal: ac.signal }); await tick(); ac.abort(); await tick();
  assert.equal(limiter.stats().active, 1); gate.resolve(); await job.catch(() => {}); assert.equal(limiter.stats().active, 0);
});

test('scheduler abort response does not free a Python permit until its group closes', async () => {
  const limiter = createLimiter(); const child = new EventEmitter(); child.pid = 12345; child.stdout = new PassThrough(); const kills = [];
  const worker = createPythonWorker({ root: '/trusted', executable: '/python', spawn: () => child, kill: (...x) => kills.push(x) });
  const s = createScheduler({ limiter }); const ac = new AbortController();
  const pending = s.select('prices:sh600519', [{ channel: 'tencent-qfq', run: opts => worker({ ...opts, code: 'sh600519', part: 'prices' }) }], { signal: ac.signal });
  await tick(); assert.deepEqual(limiter.stats().providers, { tencent: 1, tushare: 1 }); ac.abort(); await pending; await tick();
  assert.deepEqual(kills, [[-12345, 'SIGKILL']]); assert.equal(limiter.stats().active, 1);
  child.emit('close', null); await tick(); assert.equal(limiter.stats().active, 0);
});

test('provider mappings align legacy hostnames and registered provider IDs', () => {
  assert.equal(providerForHostname('web.ifzq.gtimg.cn'), 'tencent'); assert.equal(providerForHostname('proxy.finance.qq.com'), 'tencent');
  assert.equal(providerForHostname('push2.eastmoney.com'), 'eastmoney'); assert.equal(providerForHostname('hq.sinajs.cn'), 'sina');
});

for (const [name, status, headers] of [['HTTP 429', 429, {}], ['oversized content-length', 200, { 'content-length': '100' }]]) {
  test(`${name} response retains outbound permit until body cancellation completes`, async () => {
    const limiter = createLimiter(); const gate = deferred(); let cancellationStarted = false; let settled = false;
    const body = new ReadableStream({ cancel() { cancellationStarted = true; return gate.promise; } });
    const transport = createTransport({ limiter, maxBytes: 8, fetchImpl: async () => new Response(body, { status, headers }) });
    const job = transport('https://qt.gtimg.cn/').then(() => { settled = true; }, () => { settled = true; });
    await tick(); const observed = { cancellationStarted, settled, active: limiter.stats().active };
    gate.resolve(); await job;
    assert.equal(observed.cancellationStarted, true); assert.equal(observed.settled, false); assert.equal(observed.active, 1); assert.equal(limiter.stats().active, 0);
  });
}
