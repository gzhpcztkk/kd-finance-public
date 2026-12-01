"use strict";
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const target = path.join(__dirname, 'kd-providers.cjs');
test('readonly provider factory exists', () => assert.equal(fs.existsSync(target), true));
const api = fs.existsSync(target) ? require(target) : {};
const run = (p, route, query = '') => p.handle(route, new URLSearchParams(query));

test('board constituent validator accepts observed Tencent pt codes and rejects malformed variants', () => {
  assert.doesNotThrow(() => api.createProviders().validate('/api/board-stocks', new URLSearchParams('code=pt01801737&n=30')));
  for (const code of ['pt0180173','pt018017371','pt0180173x','pt01801737%26url=x']) {
    assert.throws(() => api.createProviders().validate('/api/board-stocks', new URLSearchParams(`code=${code}&n=30`)));
  }
});
test('global indices accept only the two known symbolic Hong Kong index codes',()=>{
  const p=api.createProviders();
  assert.doesNotThrow(()=>p.validate('/api/quotes',new URLSearchParams('codes=hkHSI,hkHSTECH,usINX,whUSDCNY')));
  assert.throws(()=>p.validate('/api/quotes',new URLSearchParams('codes=hkARBITRARY')));
});

test('allowlist rejects unknown, duplicate, injected and oversized parameters before upstream', async () => {
  let calls = 0;
  const p = api.createProviders({ fetchText: async () => { calls++; return '{}'; } });
  for (const q of ['codes=sh600000&url=https://evil.test', 'codes=sh600000&codes=sz000001', 'codes=__proto__', 'codes=sh600000%26x=1', `codes=${Array(101).fill('sh600000').join(',')}`]) {
    assert.equal((await run(p, '/api/quotes', q)).status, 400);
  }
  assert.equal(calls, 0);
});
test('unknown and unsafe optional APIs are explicitly unavailable', async () => {
  const p = api.createProviders({ fetchText: async () => { throw new Error('must not fetch'); } });
  for (const route of ['/api/chain-parse', '/api/hosting/account', '/api/openrouter-usage', '/api/spot-table']) {
    const r = await run(p, route);
    assert.equal(r.body.ok, false);
    assert.equal(r.body.data, null);
    assert.equal(r.body.status, 'unavailable');
  }
});
test('Tencent quote shape retained, absent numbers not zero, unknown source time not retrieval time', async () => {
  const fields = Array(45).fill(''); fields[1] = '测试'; fields[3] = '10'; fields[4] = '9';
  const p = api.createProviders({ fetchText: async () => `v_sh600000="${fields.join('~')}";` });
  const r = await run(p, '/api/quotes', 'codes=sh600000');
  assert.equal(r.body.ok, true);
  assert.equal(r.body.data.sh600000.price, 10);
  assert.equal(r.body.data.sh600000.turnover, null);
  assert.equal(r.body.meta.asOf, null);
  assert.equal(r.body.meta.dataMode, 'unverified');
  assert.match(r.body.meta.fetchedAt, /^\d{4}-/);
});
test('overlapping quote requests retain retrieval provenance rather than invent a fresh cache timestamp', async () => {
  const fields = Array(45).fill(''); fields[1] = '测试'; fields[3] = '10'; fields[4] = '9'; fields[30] = '20261023150000';
  const p = api.createProviders({ fetchText: async () => `v_sh600000="${fields.join('~')}";` });
  await run(p, '/api/quotes', 'codes=sh600000,sz000001');
  const r = await run(p, '/api/quotes', 'codes=sh600000');
  assert.deepEqual(r.body.meta.sources, ['qt.gtimg.cn']);
  assert.equal(r.body.data.sh600000.time, '20261023150000');
});
test('shared upstream quote chunks explicitly flag unknown waiting-request provenance', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const fields = Array(45).fill(''); fields[1] = '测试'; fields[3] = '10'; fields[4] = '9';
  const codes = Array.from({ length: 61 }, (_, i) => `sz${String(i + 1).padStart(6, '0')}`);
  const p = api.createProviders({ fetchText: async url => {
    await gate;
    return decodeURIComponent(url.split('q=')[1]).split(',').map(code => `v_${code}="${fields.join('~')}";`).join('');
  } });
  const first = run(p, '/api/quotes', `codes=${codes.join(',')}`);
  const second = run(p, '/api/quotes', `codes=${codes.slice(0, 60).join(',')}`);
  release();
  const [, waiting] = await Promise.all([first, second]);
  assert.equal(Object.keys(waiting.body.data).length, 60);
  assert.deepEqual(waiting.body.meta.sources, []);
  assert.equal(waiting.body.meta.fetchedAt, null);
  assert.equal(waiting.body.meta.status, 'degraded');
});
test('quotes missing price or previous close are unavailable, never zero-price records', async () => {
  const fields = Array(45).fill(''); fields[1] = '测试';
  const p = api.createProviders({ fetchText: async () => `v_sh600000="${fields.join('~')}";` });
  assert.equal((await run(p, '/api/quotes', 'codes=sh600000')).body.ok, false);
});
test('empty upstream is unavailable rather than fabricated empty success', async () => {
  const p = api.createProviders({ fetchText: async () => '{}' });
  for (const route of ['/api/quotes', '/api/boards', '/api/minute', '/api/finance-main', '/api/finance-board']) {
    const q = route === '/api/quotes' ? 'codes=sh600000' : route.includes('main') || route.includes('minute') ? 'code=sh600000' : '';
    assert.equal((await run(p, route, q)).body.ok, false, route);
  }
});
test('news fallback labels actual WSCN provenance and preserves canonical URL and timestamp', async () => {
  const p = api.createProviders({ fetchText: async url => {
    if (url.includes('zhibo.sina')) throw new Error('blocked');
    return JSON.stringify({ data: { items: [{ id: 42, title: '标题', content_text: '简讯正文', display_time: 1790000000, uri: 'https://wallstreetcn.com/livenews/42' }] } });
  } });
  const r = await run(p, '/api/news', 'size=60');
  assert.equal(r.body.ok, true);
  const n = r.body.data[0];
  assert.equal(n.source, '华尔街见闻');
  assert.equal(n.canonicalUrl, 'https://wallstreetcn.com/livenews/42');
  assert.equal(n.briefContent, '简讯正文');
  assert.equal(n.time, new Date(1790000000000).toISOString());
});
test('unsafe news links are null, Sina source does not become WSCN', async () => {
  const p = api.createProviders({ fetchText: async () => JSON.stringify({ result: { data: { feed: { list: [{ id: 7, rich_text: '【标题】内容', create_time: '2026-10-23 15:00:00', url: 'javascript:alert(1)' }] } } } }) });
  const n = (await run(p, '/api/news')).body.data[0];
  assert.equal(n.source, '新浪财经');
  assert.equal(n.url, null);
  assert.equal(n.title, '标题');
  assert.equal(n.content, '内容');
});
test('cache preserves original fetchedAt and bounds entry count', async () => {
  let calls = 0;
  const p = api.createProviders({ cacheLimit: 2, fetchText: async () => { calls++; return JSON.stringify({ data: [{ bd_code: 'bk1', bd_name: '板块', bd_zdf: '1' }] }); } });
  const a = await run(p, '/api/boards', 'n=1');
  const b = await run(p, '/api/boards', 'n=1');
  assert.equal(a.body.meta.fetchedAt, b.body.meta.fetchedAt);
  assert.equal(calls, 1);
  await run(p, '/api/boards', 'n=2'); await run(p, '/api/boards', 'n=3');
  assert.ok(p.cacheSize() <= 2);
});
test('existing sector UI large bounded requests are supported, excessive requests rejected', async () => {
  const p = api.createProviders({ fetchText: async () => JSON.stringify({ data: [{ bd_code: 'bk1', bd_name: '板块' }] }) });
  assert.equal((await run(p, '/api/boards', 'type=01&n=300')).status, 200);
  assert.equal((await run(p, '/api/boards', 'type=02&n=1000')).status, 200);
  assert.equal((await run(p, '/api/boards', 'n=1001')).status, 400);
});
test('unsupported BTC does not break supported futures in the same original UI request', async () => {
  const p = api.createProviders({ fetchText: async () => 'v_hf_GC="2000,0,0,0,2020,1980,15:00:00,1990,1995,0,0,0,2026-10-23,黄金";' });
  const r = await run(p, '/api/futures', 'list=hf_GC,BTCUSDT');
  assert.equal(r.body.ok, true);
  assert.equal(r.body.data.hf_GC.price, 2000);
  assert.deepEqual(r.body.meta.unavailableCodes, ['BTCUSDT']);
});
test('malformed domestic and global futures are unavailable rather than fabricated zero quotes', async () => {
  const domestic = Array(18).fill(''); domestic[0] = '沪金';
  const global = Array(14).fill(''); global[0] = 'bad'; global[13] = '黄金';
  for (const [code, text] of [['nf_AU0', `hq_str_nf_AU0="${domestic.join(',')}";`], ['hf_GC', `v_hf_GC="${global.join(',')}";`]]) {
    const p = api.createProviders({ fetchText: async () => text });
    const r = await run(p, '/api/futures', `list=${code}`);
    assert.equal(r.body.ok, false, code);
    assert.equal(r.body.data, null, code);
  }
});
test('domestic quote cannot invent previous settlement from current price', async () => {
  const fields = Array(18).fill(''); fields[0] = '沪金'; fields[8] = '800';
  const p = api.createProviders({ fetchText: async () => `hq_str_nf_AU0="${fields.join(',')}";` });
  assert.equal((await run(p, '/api/futures', 'list=nf_AU0')).body.ok, false);
});
test('mixed invalid futures are excluded with explicit unavailable codes', async () => {
  const fields = Array(18).fill(''); fields[0] = '沪金';
  const p = api.createProviders({ fetchText: async () => `hq_str_nf_AU0="${fields.join(',')}";v_hf_GC="2000,0,0,0,2020,1980,15:00:00,1990,1995,0,0,0,2026-10-23,黄金";` });
  const r = await run(p, '/api/futures', 'list=hf_GC,nf_AU0');
  assert.equal(r.body.ok, true);
  assert.equal(r.body.data.nf_AU0, undefined);
  assert.deepEqual(r.body.meta.unavailableCodes, ['nf_AU0']);
});
test('minute missing previous close retains real curve but marks baseline null and degraded', async () => {
  const p = api.createProviders({ fetchText: async () => JSON.stringify({ data: { sh600000: { data: { data: ['0930 10 1'] } } } }) });
  const r = await run(p, '/api/minute', 'code=sh600000');
  assert.equal(r.body.ok, true);
  assert.equal(r.body.data.prec, null);
  assert.equal(r.body.meta.status, 'degraded');
});
test('timeout and overload are bounded and never leak upstream errors', async () => {
  const p = api.createProviders({ timeoutMs: 30, maxConcurrent: 1, fetchText: async () => new Promise(() => {}) });
  const pending = run(p, '/api/boards');
  const overloaded = await run(p, '/api/boards', 'n=2');
  assert.equal(overloaded.status, 503);
  const timed = await pending;
  assert.equal(timed.body.ok, false);
  assert.equal(timed.body.error, 'upstream unavailable');
});
test('batch minute preserves successful rows and explicitly marks missing rows', async () => {
  const p = api.createProviders({ fetchText: async url => url.includes('sh600000') ? JSON.stringify({ data: { sh600000: { data: { prec: 9, data: ['0930 10 1'] } } } }) : '{}' });
  const r = await run(p, '/api/batch-minute', 'codes=sh600000,sz000001');
  assert.equal(r.body.ok, true);
  assert.equal(r.body.data.sh600000.points[0].p, 10);
  assert.equal(r.body.data.sz000001, null);
  assert.deepEqual(r.body.meta.unavailableCodes, ['sz000001']);
});
test('bounded transport rejects arbitrary targets, redirects and excessive response bodies', async () => {
  let calls = 0;
  const fetchText = api.createTransport({ maxBytes: 8, fetchImpl: async (_url, options) => { calls++; assert.equal(options.redirect, 'error'); return new Response('123456789'); } });
  await assert.rejects(fetchText('https://evil.test/'));
  await assert.rejects(fetchText('http://127.0.0.1:8876/'));
  await assert.rejects(fetchText('https://qt.gtimg.cn/'));
  assert.equal(calls, 1);
});
