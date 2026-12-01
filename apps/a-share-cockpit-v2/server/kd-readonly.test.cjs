"use strict";
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const target = path.join(__dirname, 'kd-readonly.cjs');
test('readonly server factory exists without starting a server', () => assert.equal(fs.existsSync(target), true));
const api = fs.existsSync(target) ? require(target) : {};
test('industry members authority forwards only exact validated THS query with GET', async t=>{
  const seen=[];const raw=JSON.stringify({readOnly:true,code:'881101.TI',state:'unavailable',fetchedAt:null,asOf:null,rows:[],note:'成员未验证'});
  const {port}=await setup(t,{authorityFetch:async url=>{seen.push(url);return new Response(raw);}});
  assert.equal((await request(port,'/v2/api/cockpit/industry-members?code=881101.TI')).body,raw);
  for(const suffix of ['', '?code=sh600000','?code=881101.TI&code=881102.TI','?code=881101.TI&url=http://evil','?code=881101.TI%0A','?code=881101.TI;curl'])
    assert.equal((await request(port,'/api/cockpit/industry-members'+suffix)).status,400);
  assert.equal((await request(port,'/api/cockpit/industry-members?code=881101.TI',{method:'HEAD'})).status,405);
  assert.deepEqual(seen,['http://127.0.0.1:8876/api/cockpit/industry-members?code=881101.TI']);
});
async function setup(t, options = {}) {
  const server = api.createReadonlyServer(options);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => { server.closeAllConnections(); server.close(resolve); }));
  return { server, port: server.address().port };
}
function request(port, url, { method = 'GET', headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, path: url, method, headers }, res => {
      let body = ''; res.on('data', c => { body += c; });
      res.on('end', () => resolve({ status: res.statusCode, body, headers: res.headers }));
    });
    req.on('error', reject); req.end();
  });
}
test('GET works; HEAD, POST, hostile hosts/origins/fetch sites never invoke provider', async t => {
  let calls = 0;
  const { port } = await setup(t, { providers: { handle: async () => { calls++; return { status: 200, body: { ok: true, data: [1] } }; }, has: () => true } });
  assert.equal((await request(port, '/api/quotes?codes=sh600000')).status, 200);
  assert.equal((await request(port, '/api/quotes', { method: 'HEAD' })).body, '');
  for (const opts of [{ method: 'POST' }, { headers: { host: 'evil.test' } }, { headers: { origin: 'https://evil.test' } }, { headers: { 'sec-fetch-site': 'cross-site' } }]) {
    assert.ok((await request(port, '/api/quotes', opts)).status >= 400);
  }
  assert.equal(calls, 1);
});
test('Python authority body and status are proxied unchanged to exact fixed URLs', async t => {
  const seen = [];
  const raw = '{"breadth":{"rise":321},"as_of":"2026-10-23"}';
  const { port } = await setup(t, { authorityFetch: async url => { seen.push(url); return new Response(raw, { status: 200 }); } });
  assert.equal((await request(port, '/api/cockpit/market')).body, raw);
  assert.equal((await request(port, '/api/cockpit/health')).body, raw);
  assert.deepEqual(seen, ['http://127.0.0.1:8876/api/cockpit/market', 'http://127.0.0.1:8876/api/cockpit/health']);
  assert.equal((await request(port, '/api/cockpit/market?url=http://evil.test')).status, 400);
  await request(port, '/api/cockpit/health', { method: 'HEAD' });
  assert.equal(seen.length, 2);
});
test('static SPA only for known routes; traversal and symlinks rejected', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kd-static-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  fs.writeFileSync(path.join(root, 'index.html'), '<main>V2</main>');
  fs.symlinkSync('/etc/passwd', path.join(root, 'leak.txt'));
  const { port } = await setup(t, { distDir: root });
  assert.equal((await request(port, '/')).body, '<main>V2</main>');
  assert.equal((await request(port, '/review')).status, 200);
  for (const url of ['/unknown', '/server/index.cjs', '/leak.txt', '/%2e%2e/etc/passwd', '/a/../index.html', '/%zz', '//evil.test']) {
    assert.ok((await request(port, url)).status >= 400, url);
  }
});
test('safe static security headers and sanitized provider/authority failures', async t => {
  const { port } = await setup(t, { providers: { handle: async () => { throw Error('SECRET credential'); }, has: () => true }, authorityFetch: async () => { throw Error('SECRET credential'); } });
  for (const url of ['/api/quotes', '/api/cockpit/market']) {
    const r = await request(port, url);
    assert.ok(r.status >= 500);
    assert.equal(r.body.includes('SECRET'), false);
    assert.equal(r.headers['x-content-type-options'], 'nosniff');
    assert.equal(r.headers['access-control-allow-origin'], undefined);
  }
});
test('oversized URLs, unexpected parameters and encoded paths fail closed', async t => {
  const { port } = await setup(t);
  for (const url of ['/api/quotes?codes=x&url=https://evil.test', '/api/%71uotes?codes=sh600000', '/api/quotes?codes=' + 'x'.repeat(5000)]) {
    assert.ok((await request(port, url)).status >= 400);
  }
});
test('V2 namespace strips only one validated prefix and preserves provider envelopes', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kd-prefix-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  fs.writeFileSync(path.join(root, 'index.html'), '<main>V2</main>');
  fs.mkdirSync(path.join(root, 'assets'));
  fs.writeFileSync(path.join(root, 'assets/index-abc123.js'), 'export {}');
  const seen = [];
  const envelope = { ok: false, data: null, status: 'unavailable', meta: { dataMode: 'unverified', sources: [] } };
  const { port } = await setup(t, { distDir: root, providers: { has: route => route === '/api/stock-search', handle: async (route, query) => { seen.push([route, query.get('q')]); return { status: 503, body: envelope }; } } });
  for (const url of ['/v2', '/v2/', '/v2/review']) assert.equal((await request(port, url)).body, '<main>V2</main>');
  assert.match((await request(port, '/v2/assets/index-abc123.js')).headers['content-type'], /javascript/);
  const result = await request(port, '/v2/api/stock-search?q=%E9%93%B6%E8%A1%8C');
  assert.equal(result.status, 503); assert.deepEqual(JSON.parse(result.body), envelope);
  assert.deepEqual(seen, [['/api/stock-search', '银行']]);
  for (const url of ['/v2/../api/stock-search?q=x', '/v2/%2e%2e/', '/v2//review', '/v2/v2/review', '/v2/api/stock-search?q=%FF']) assert.ok((await request(port, url)).status >= 400, url);
});
test('final gateway rejects malformed and duplicate queries, including unavailable providers', async t => {
  const { port } = await setup(t);
  for (const url of ['/v2/api/gold/history?days=1&days=2', '/v2/api/gold?url=http://evil.invalid', '/v2/api/chem-spot?id=javascript%3Aalert(1)', '/v2/api/ai-infra?extra=1', '/v2/api/health?bad=%00', '/v2/api/health?x=%C0%AF']) assert.equal((await request(port, url)).status, 400, url);
  assert.equal((await request(port, '/v2/api/gold/history?days=30')).status, 503);
});

test('research rejection, capacity and exception cleanup never broaden authority or old provider routing', async t => {
  let resolve; let reached; const began = new Promise(done => { reached = done; }); const seen = [];
  const { port } = await setup(t, { maxConcurrent: 1, research: {
    has: route => { seen.push(route); return true; }, validate: () => {},
    handle: async (_route, params) => { if (params.get('part') === 'flow') throw Error('SECRET'); reached(); return new Promise(done => { resolve = () => done({ status: 200, body: { ok: true } }); }); },
  }, providers: { has: () => false }, authorityFetch: () => { throw Error('authority must not receive research'); } });
  const pending = request(port, '/api/research?code=sh600519&part=prices'); await began;
  const busy = await request(port, '/api/research-health'); assert.equal(busy.status, 503); assert.equal(JSON.parse(busy.body).reason, 'BUSY'); assert.equal(JSON.parse(busy.body).ok, true);
  assert.equal((await request(port, '/api/research-health', { method: 'HEAD' })).status, 200);
  resolve(); await pending;
  for (let i = 0; i < 2; i++) { const failed = await request(port, '/api/research?code=sh600519&part=flow'); assert.equal(failed.status, 503); assert.equal(failed.body.includes('SECRET'), false); assert.equal(JSON.parse(failed.body).reason, 'SOURCE_UNAVAILABLE'); }
  assert.equal((await request(port, '/api/research-extra')).status, 404); assert.equal(seen.includes('/api/research-extra'), false);
});
