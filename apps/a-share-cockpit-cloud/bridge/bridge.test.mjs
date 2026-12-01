import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer, request } from 'node:http';
import { randomBytes } from 'node:crypto';
import { createBridge } from './bridge.mjs';

const key = randomBytes(32).toString('hex');
const auth = { authorization: `Bearer ${key}` };
async function listen(server) {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return `http://127.0.0.1:${server.address().port}`;
}
function close(server) {
  server.closeAllConnections();
  return new Promise((resolve) => server.close(resolve));
}
async function fixture(t, responder, options = {}) {
  const calls = [];
  const upstream = createServer((req, res) => { calls.push({ method: req.method, url: req.url, headers: req.headers }); responder(req, res); });
  const origin = await listen(upstream);
  const bridge = createBridge({ key, upstream: origin, ...options });
  const base = await listen(bridge);
  t.after(async () => { await close(bridge); await close(upstream); });
  return { base, calls };
}
function rawGet(base, path, headers = auth, body) {
  return new Promise((resolve, reject) => {
    const req = request(base, { path, headers }, (res) => {
      const chunks = [];
      res.on('data', (chunk) => chunks.push(chunk));
      res.on('end', () => resolve({ status: res.statusCode, body: Buffer.concat(chunks).toString() }));
    });
    req.on('error', reject); req.end(body);
  });
}

test('empty chunked GET passes, but nonempty chunked GET never reaches upstream', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => res.end('ok'));
  const headers = { ...auth, 'transfer-encoding': 'chunked' };
  assert.equal((await rawGet(base, '/?view=1&tab=live', headers)).status, 200);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].headers['transfer-encoding'], undefined);
  const denied = await rawGet(base, '/?view=1&tab=live', headers, 'x');
  assert.equal(denied.status, 400);
  assert.match(denied.body, /BODY_NOT_ALLOWED/);
  assert.equal(calls.length, 1);
});

test('unfinished chunked body consumes concurrency, times out, and releases capacity', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => res.end('ok'), { maxConcurrent: 1, timeoutMs: 100 });
  let stalled;
  const timedOut = new Promise((resolve, reject) => {
    stalled = request(base, { path: '/', headers: { ...auth, 'transfer-encoding': 'chunked' } }, (res) => {
      res.resume(); res.on('end', () => resolve(res.statusCode));
    });
    stalled.on('error', reject); stalled.flushHeaders();
  });
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal((await rawGet(base, '/')).status, 429);
  assert.equal(calls.length, 0);
  assert.equal(await timedOut, 408);
  stalled.destroy();
  assert.equal((await rawGet(base, '/')).status, 200);
  assert.equal(calls.length, 1);
});

test('authentication precedes route and method handling; failed auth never reaches upstream', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => res.end('secret data'));
  for (const [path, method, headers] of [['/', 'GET', {}], ['/unknown', 'POST', {}], ['/', 'GET', { authorization: 'Bearer wrong' }]]) {
    const response = await fetch(base + path, { method, headers });
    assert.equal(response.status, 401); assert.equal((await response.text()).includes('secret data'), false);
  }
  assert.equal(calls.length, 0);
});

test('allows only exact read routes and narrow root query state', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => { res.setHeader('content-type', 'application/json'); res.end('{"readOnly":true}'); });
  for (const path of ['/', '/index.html', '/?view=1&tab=live', '/?tab=market&view=1', '/api/cockpit/market', '/api/cockpit/health', '/api/cockpit/snapshot', `/snapshot.${'a'.repeat(64)}.json`]) {
    const response = await fetch(base + path, { headers: auth });
    assert.equal(response.status, 200, path);
    assert.equal(response.headers.get('cache-control'), 'private, no-store');
  }
  const count = calls.length;
  for (const path of ['/api/scan', '/.env.local', '/api/cockpit/market?url=https://example.com', '/?view=2', '/?tab=trade', '/?view=1&view=1', '/index.html?view=1', '/%2e%2e/.env.local', '//example.com/', '/api/../api/cockpit/market', '/?view=1#bad']) {
    assert.equal((await rawGet(base, path)).status, 404, path);
  }
  assert.equal(calls.length, count);
});

test('HEAD stays HEAD; writes, bodies and incoming credentials are not forwarded', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => res.end('payload'));
  const response = await fetch(base + '/api/cockpit/market', { method: 'HEAD', headers: { ...auth, cookie: 'sensitive=1', 'x-forwarded-host': 'evil.example', 'x-secret': 'private', origin: 'https://bad.example' } });
  assert.equal(response.status, 200); assert.equal(await response.text(), '');
  assert.equal(calls[0].method, 'HEAD');
  for (const header of ['authorization', 'cookie', 'x-forwarded-host', 'x-secret', 'origin']) assert.equal(calls[0].headers[header], undefined);
  const denied = await fetch(base + '/', { method: 'POST', headers: auth, body: 'never forward' });
  assert.equal(denied.status, 405); assert.equal(calls.length, 1);
});

test('upstream redirects are rejected and response cookies/locations are stripped', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => { res.writeHead(302, { location: 'https://example.com/', 'set-cookie': 'private=1' }); res.end('redirect'); });
  const response = await fetch(base + '/', { headers: auth });
  assert.equal(response.status, 502); assert.equal(response.headers.get('location'), null); assert.equal(response.headers.get('set-cookie'), null);
  assert.equal(calls.length, 1);
});

test('bounded stream rejects oversized responses even without content length', async (t) => {
  const { base } = await fixture(t, (_req, res) => { res.write('x'.repeat(800)); res.end('x'.repeat(800)); }, { maxBodyBytes: 1024 });
  const response = await fetch(base + '/', { headers: auth });
  assert.equal(response.status, 502); assert.match(await response.text(), /UPSTREAM_UNAVAILABLE/);
});

test('upstream timeout returns sanitized offline error', async (t) => {
  const { base } = await fixture(t, () => {}, { timeoutMs: 40 });
  const response = await fetch(base + '/', { headers: auth });
  assert.equal(response.status, 502); assert.deepEqual(await response.json(), { error: 'UPSTREAM_UNAVAILABLE' });
});

test('authenticated global rate limit rejects excess without upstream calls', async (t) => {
  const { base, calls } = await fixture(t, (_req, res) => res.end('ok'), { rateLimit: 2 });
  for (let index = 0; index < 2; index++) assert.equal((await fetch(base + '/', { headers: auth })).status, 200);
  const response = await fetch(base + '/', { headers: auth });
  assert.equal(response.status, 429); assert.equal(calls.length, 2);
});

test('concurrency limit rejects overflow while active request completes', async (t) => {
  let release, entered;
  const ready = new Promise((resolve) => { entered = resolve; });
  const { base, calls } = await fixture(t, (_req, res) => { release = () => res.end('ok'); entered(); }, { maxConcurrent: 1 });
  const first = fetch(base + '/', { headers: auth }); await ready;
  const second = await fetch(base + '/', { headers: auth });
  assert.equal(second.status, 429); assert.equal(calls.length, 1);
  release(); assert.equal((await first).status, 200);
});

test('invalid keys or non-loopback upstream configuration fail closed', () => {
  for (const invalid of ['', 'short', 'x'.repeat(64)]) assert.throws(() => createBridge({ key: invalid }));
  for (const upstream of ['https://example.com', 'http://localhost:8876', 'http://127.0.0.1:8876/private', 'http://user:password@127.0.0.1:8876']) assert.throws(() => createBridge({ key, upstream }));
});
test('V2 routes use the isolated loopback, preserve MIME and provider 503, strip private headers', async t => {
  const calls = [];
  const v2 = createServer((req, res) => { calls.push({ url: req.url, headers: req.headers }); res.writeHead(req.url.includes('/api/') ? 503 : 200, { 'content-type': req.url.endsWith('.js') ? 'text/javascript; charset=utf-8' : 'application/json', 'set-cookie': 'secret=1' }); res.end('{"ok":false,"data":null,"status":"unavailable","meta":{"dataMode":"unverified"}}'); });
  const v2Origin = await listen(v2); t.after(() => close(v2));
  const { base, calls: v1calls } = await fixture(t, (_req, res) => res.end('V1'), { v2Upstream: v2Origin });
  for (const path of ['/v2', '/v2/review', '/v2/assets/index-Ab12.js', '/v2/api/stock-search?q=%E9%93%B6%E8%A1%8C', '/v2/api/quotes?codes=sh600000%2Cus%24SPX']) {
    const out = await fetch(base + path, { headers: { ...auth, cookie: 'private=1', 'x-forwarded-host': 'bad.invalid' } });
    assert.equal(out.status, path.includes('/api/') ? 503 : 200, path);
    assert.equal(out.headers.get('set-cookie'), null);
    if (path.endsWith('.js')) assert.match(out.headers.get('content-type'), /javascript/);
    assert.match(out.headers.get('content-security-policy'), /connect-src 'self'/);
  }
  assert.equal(v1calls.length, 0); assert.equal(calls.length, 5);
  assert.equal(calls[0].url, '/v2');
  for (const header of ['cookie', 'authorization', 'x-forwarded-host']) assert.equal(calls[0].headers[header], undefined);
  assert.equal(await (await fetch(base + '/', { headers: auth })).text(), 'V1');
  const before = calls.length;
  for (const path of ['/api/quotes?codes=sh600000', '/assets/index-Ab12.js', '/v2/api/scan', '/v2/api/hosting/me', '/v2/api/quotes?codes=x&url=https://evil.test', '/v2/api/news?size=101', '/v2/api/news?size=1&size=2', '/v2/api/stock-search?q=%FF', '/v2/api/stock-search?q=%zz', '/v2/api/stock-search?q=https%3A%2F%2Fevil.test', '/v2/api/%71uotes?codes=sh600000', '/v2/a/../review', '/v2//review', '/v2/index.html', '/v2/assets/.secret.js', '/v2/sw.js', '/v2/assets/index.js.map']) assert.equal((await rawGet(base, path)).status, 404, path);
  assert.equal(calls.length, before);
});
