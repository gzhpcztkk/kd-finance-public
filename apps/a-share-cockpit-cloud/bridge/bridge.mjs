import { createServer } from 'node:http';
import { timingSafeEqual } from 'node:crypto';
import { v2Target, v2Mime, V2_CSP } from '../site/lib/v2-policy.mjs';

const FIXED_UPSTREAM = 'http://127.0.0.1:8876';
const MAX_BYTES = 32 * 1024 * 1024;
const READ_PATHS = new Set(['/index.html', '/api/cockpit/market', '/api/cockpit/health', '/api/cockpit/snapshot']);
const TABS = new Set(['market', 'plans', 'coverage', 'live']);

function permittedTarget(raw) {
  // Validate the raw request target before URL normalization can erase traversal.
  if (typeof raw !== 'string' || raw.length > 300 || /[%\\#\x00-\x20\x7f]/.test(raw)) return false;
  if (READ_PATHS.has(raw) || /^\/snapshot\.[a-f0-9]{64}\.json$/.test(raw)) return true;
  if (raw === '/') return true;
  if (!raw.startsWith('/?')) return false;
  const entries = raw.slice(2).split('&');
  const seen = new Set();
  return entries.length <= 2 && entries.every((entry) => {
    const [name, value, extra] = entry.split('=');
    if (extra !== undefined || seen.has(name)) return false;
    seen.add(name);
    return name === 'view' ? value === '1' : name === 'tab' && TABS.has(value);
  });
}

function safeHeaders(type = 'application/json; charset=utf-8') {
  return {
    'content-type': type,
    'cache-control': 'private, no-store',
    'pragma': 'no-cache',
    'x-content-type-options': 'nosniff',
    'referrer-policy': 'no-referrer',
    'x-frame-options': 'DENY',
  };
}

function errorResponse(request, response, status, code) {
  if (response.destroyed) return;
  const body = Buffer.from(JSON.stringify({ error: code }));
  response.writeHead(status, {
    ...safeHeaders(), 'content-length': body.length,
    ...(status === 405 ? { allow: 'GET, HEAD' } : {}),
    ...(status === 429 ? { 'retry-after': '60' } : {}),
    ...([400, 408].includes(status) ? { connection: 'close' } : {}),
  });
  response.end(request.method === 'HEAD' ? undefined : body);
}

// Some HTTP/2 tunnel relays encode bodyless GETs as an empty chunked stream.
// Do not contact upstream until its terminating chunk proves the body is empty.
function confirmEmptyBody(request, signal, timeoutMs) {
  if (!request.headers['transfer-encoding']) return Promise.resolve(0);
  return new Promise((resolve) => {
    const finish = (status) => {
      clearTimeout(timer);
      request.off('data', onData); request.off('end', onEnd);
      request.off('error', onError); request.off('aborted', onError);
      signal.removeEventListener('abort', onAbort);
      request.pause();
      resolve(status);
    };
    const onData = () => finish(400); // First byte rejects; never buffer a body.
    const onEnd = () => finish(0);
    const onError = () => finish(400);
    const onAbort = () => finish(408);
    const timer = setTimeout(onAbort, Math.min(timeoutMs, 2_000));
    timer.unref();
    request.on('data', onData); request.once('end', onEnd);
    request.once('error', onError); request.once('aborted', onError);
    signal.addEventListener('abort', onAbort, { once: true });
    request.resume();
  });
}

/** Fixed-origin, read-only relay. Overrides are bounded deployment/test configuration, never request data. */
export function createBridge({ key, upstream = FIXED_UPSTREAM, v2Upstream = 'http://127.0.0.1:8879', timeoutMs = 40_000, maxBodyBytes = MAX_BYTES, maxConcurrent = 4, rateLimit = 120 } = {}) {
  if (typeof key !== 'string' || !/^[a-f0-9]{64}$/.test(key)) throw new Error('INVALID_BRIDGE_CONFIGURATION');
  for (const target of [upstream, v2Upstream]) {
    if (!/^http:\/\/127\.0\.0\.1:[0-9]{1,5}$/.test(target)) throw new Error('INVALID_BRIDGE_CONFIGURATION');
    const origin = new URL(target);
    if (!origin.port || Number(origin.port) < 1 || Number(origin.port) > 65535) throw new Error('INVALID_BRIDGE_CONFIGURATION');
  }
  for (const [value, max] of [[timeoutMs, 40_000], [maxBodyBytes, MAX_BYTES], [maxConcurrent, 4], [rateLimit, 120]]) {
    if (!Number.isSafeInteger(value) || value < 1 || value > max) throw new Error('INVALID_BRIDGE_CONFIGURATION');
  }
  const expected = Buffer.from(`Bearer ${key}`);
  let active = 0;
  let windowStart = Date.now();
  let accepted = 0;
  const server = createServer({ maxHeaderSize: 8192 }, async (request, response) => {
    request.resume(); // No request body is ever forwarded or buffered.
    const header = request.headers.authorization;
    const incoming = Buffer.from(typeof header === 'string' ? header : '');
    // Node discards duplicate Authorization headers; reject them explicitly.
    const authCount = request.rawHeaders.filter((_value, index) => index % 2 === 0 && request.rawHeaders[index].toLowerCase() === 'authorization').length;
    if (authCount !== 1 || incoming.length !== expected.length || !timingSafeEqual(incoming, expected)) {
      errorResponse(request, response, 401, 'UNAUTHORIZED'); return;
    }
    if (!['GET', 'HEAD'].includes(request.method)) { errorResponse(request, response, 405, 'READ_ONLY'); return; }
    const v2 = v2Target(request.url);
    if (!v2 && !permittedTarget(request.url)) { errorResponse(request, response, 404, 'NOT_FOUND'); return; }
    if ((request.headers['transfer-encoding'] && request.headers['transfer-encoding'].toLowerCase() !== 'chunked') || (request.headers['content-length'] && request.headers['content-length'] !== '0')) {
      errorResponse(request, response, 400, 'BODY_NOT_ALLOWED'); return;
    }
    const now = Date.now();
    if (now - windowStart >= 60_000) { accepted = 0; windowStart = now; }
    if (active >= maxConcurrent || accepted >= rateLimit) { errorResponse(request, response, 429, 'BUSY'); return; }
    active += 1; accepted += 1;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    timer.unref();
    const abort = () => { if (!response.writableEnded) controller.abort(); };
    response.on('close', abort);
    let reader;
    try {
      const bodyStatus = await confirmEmptyBody(request, controller.signal, timeoutMs);
      if (bodyStatus) {
        errorResponse(request, response, bodyStatus, bodyStatus === 408 ? 'REQUEST_TIMEOUT' : 'BODY_NOT_ALLOWED');
        return;
      }
      if (response.destroyed || controller.signal.aborted) return;
      const remote = await fetch((v2 ? v2Upstream : upstream) + request.url, {
        method: request.method,
        headers: { accept: '*/*', 'accept-encoding': 'identity' },
        redirect: 'manual', signal: controller.signal,
      });
      if (remote.status >= 300 && remote.status < 400) throw new Error('UPSTREAM_UNAVAILABLE');
      const declared = remote.headers.get('content-length');
      if (declared && (!/^\d+$/.test(declared) || Number(declared) > maxBodyBytes)) throw new Error('UPSTREAM_UNAVAILABLE');
      const chunks = []; let bytes = 0;
      if (request.method !== 'HEAD' && remote.body) {
        reader = remote.body.getReader();
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          bytes += value.byteLength;
          if (bytes > maxBodyBytes) throw new Error('UPSTREAM_UNAVAILABLE');
          chunks.push(value);
        }
      }
      if (response.destroyed) return;
      const type = remote.headers.get('content-type');
      // Only expected application MIME types survive; never relay cookies or redirects.
      const contentType = v2 ? v2Mime(type) : type && /^(?:text\/html|application\/json)(?:;[^\r\n]*)?$/.test(type) ? type : 'application/octet-stream';
      response.writeHead(remote.status, { ...safeHeaders(contentType), ...(v2 ? { 'content-security-policy': V2_CSP, 'cross-origin-resource-policy': 'same-origin' } : {}), ...(request.method !== 'HEAD' ? { 'content-length': bytes } : declared ? { 'content-length': declared } : {}) });
      response.end(request.method === 'HEAD' ? undefined : Buffer.concat(chunks, bytes));
    } catch {
      controller.abort();
      errorResponse(request, response, 502, 'UPSTREAM_UNAVAILABLE');
    } finally {
      await reader?.cancel().catch(() => {});
      clearTimeout(timer); response.off('close', abort); active -= 1;
    }
  });
  server.headersTimeout = 5_000;
  server.requestTimeout = 10_000;
  server.keepAliveTimeout = 5_000;
  server.maxRequestsPerSocket = 100;
  server.on('clientError', (_error, socket) => { socket.end('HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n'); });
  return server;
}
