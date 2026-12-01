"use strict";

const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { createProviders, readBounded } = require('./kd-providers.cjs');
const { createResearchProviders, RESEARCH_ROUTES, unavailableResearch } = require('./research/providers.cjs');
const SPA = new Set(['/', '/mainline', '/news', '/review', '/research', '/ai', '/goods', '/gold', '/fin']);
const MEMBERS = '/api/cockpit/industry-members';
const AUTHORITY = new Set(['/api/cockpit/market', '/api/cockpit/health', MEMBERS]);
// Providers intentionally do not execute these integrations in readonly mode.
// They still need parameter validation at the public namespaced gateway.
const UNAVAILABLE_QUERIES = {
  '/api/spot-table': {}, '/api/chem-spot': { id: v => /^[A-Za-z0-9_.$-]{1,32}$/.test(v), name: v => v.length > 0 && v.length <= 40 && /^[\p{L}\p{N} ._-]+$/u.test(v) },
  '/api/treasury-history': {}, '/api/gold': {}, '/api/gold/history': { days: v => /^\d{1,5}$/.test(v) && +v >= 1 && +v <= 1000 },
  '/api/aa-models': {}, '/api/spend-index': {}, '/api/ai-infra': {}, '/api/openrouter-usage': {},
};
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.webp': 'image/webp' };
const security = {
  'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
  'Cross-Origin-Resource-Policy': 'same-origin', 'X-Frame-Options': 'DENY',
  'Cache-Control': 'no-store', 'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
  'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
};
function createReadonlyServer({ distDir = path.join(__dirname, '..', 'dist'), providers = createProviders(), research = createResearchProviders(), authorityFetch = globalThis.fetch, authorityTimeoutMs = 18000, maxConcurrent = 12 } = {}) {
  let active = 0;
  const authorityInflight = new Map(); const authorityCache = new Map();
  const send = (res, status, body, type = 'application/json; charset=utf-8', head = false) => {
    const bytes = Buffer.isBuffer(body) ? body : Buffer.from(typeof body === 'string' ? body : JSON.stringify(body));
    res.writeHead(status, { ...security, 'Content-Type': type, 'Content-Length': bytes.length });
    res.end(head ? undefined : bytes);
  };
  const error = (res, status, message, head) => send(res, status, { ok: false, data: null, status: 'unavailable', error: message }, undefined, head);
  const proxyAuthority = async route => {
    const hit = authorityCache.get(route);
    if (hit && Date.now() < hit.until) return hit.value;
    if (authorityInflight.has(route)) return authorityInflight.get(route);
    const promise = (async () => {
      const controller = new AbortController();
      let timer;
      try {
        const value = await Promise.race([
          (async () => {
            const response = await authorityFetch(`http://127.0.0.1:8876${route}`, { method: 'GET', redirect: 'error', signal: controller.signal, headers: { Accept: 'application/json' } });
            const bytes = await readBounded(response);
            JSON.parse(bytes.toString('utf-8')); // No transformation, no recalculation.
            return { status: response.status, bytes };
          })(),
          new Promise((_, reject) => { timer = setTimeout(() => { controller.abort(); reject(Error('unavailable')); }, authorityTimeoutMs); }),
        ]);
        if (!route.startsWith(MEMBERS)) authorityCache.set(route, { value, until: Date.now() + 2000 });
        return value;
      } finally { clearTimeout(timer); controller.abort(); authorityInflight.delete(route); }
    })();
    authorityInflight.set(route, promise); return promise;
  };
  const server = http.createServer({ maxHeaderSize: 8192 }, async (req, res) => {
    const head = req.method === 'HEAD';
    try {
      const port = server.address()?.port;
      const allowedHosts = new Set([`127.0.0.1:${port}`, `localhost:${port}`]);
      if (!allowedHosts.has(req.headers.host) || (req.headers.origin && req.headers.origin !== `http://${req.headers.host}`) || (req.headers['sec-fetch-site'] && !['same-origin', 'none'].includes(req.headers['sec-fetch-site']))) return error(res, 403, 'request denied', head);
      if (!['GET', 'HEAD'].includes(req.method)) { res.setHeader('Allow', 'GET, HEAD'); return error(res, 405, 'readonly endpoint', head); }
      if (req.headers['transfer-encoding'] || (req.headers['content-length'] && req.headers['content-length'] !== '0')) return error(res, 400, 'invalid request', head);
      if (!req.url || req.url.length > 4096 || !req.url.startsWith('/') || req.url.startsWith('//') || /[\x00-\x20\x7f\\#]/.test(req.url) || /%(?![0-9a-f]{2})/i.test(req.url)) return error(res, 400, 'invalid request', head);
      const rawPath = req.url.split('?')[0];
      if (rawPath.includes('%') || rawPath.includes('//') || rawPath.split('/').some(part => part === '.' || part === '..')) return error(res, 400, 'invalid path', head);
      try { decodeURIComponent(req.url); } catch { return error(res, 400, 'invalid parameters', head); }
      const prefixed = rawPath === '/v2' || rawPath.startsWith('/v2/');
      const normalized = prefixed ? (rawPath.slice(3) || '/') + req.url.slice(rawPath.length) : req.url;
      const url = new URL(normalized, `http://${req.headers.host}`);
      const queryKeys = [...url.searchParams.keys()];
      if (new Set(queryKeys).size !== queryKeys.length) return error(res, 400, 'invalid parameters', head);
      if (prefixed && ['/api/chain-parse', '/api/mystery-select'].includes(url.pathname)) return error(res, 404, 'endpoint unavailable', head);
      const unavailableSchema = UNAVAILABLE_QUERIES[url.pathname];
      if (prefixed && unavailableSchema && [...url.searchParams].some(([name, value]) => !Object.hasOwn(unavailableSchema, name) || !unavailableSchema[name](value))) return error(res, 400, 'invalid parameters', head);
      if (RESEARCH_ROUTES.has(url.pathname)) {
        if (!research.has(url.pathname)) return error(res, 404, 'endpoint unavailable', head);
        try { research.validate(url.pathname, url.searchParams); } catch { return error(res, 400, 'invalid parameters', head); }
        // HEAD validates availability of the route, not the freshness of data.
        if (head) return send(res, 200, '', undefined, true);
        const code = url.searchParams.get('code');
        if (active >= maxConcurrent) { const busy = unavailableResearch(code, 'BUSY'); return send(res, busy.status, busy.body); }
        const controller = new AbortController();
        const abort = () => controller.abort();
        const close = () => { if (!res.writableEnded) abort(); };
        req.once('aborted', abort); res.once('close', close); active++;
        try {
          if (req.aborted || res.destroyed) controller.abort();
          const result = await research.handle(url.pathname, url.searchParams, { signal: controller.signal });
          if (!res.destroyed) return send(res, result.status, result.body);
        } catch {
          const failed = unavailableResearch(code);
          if (!res.destroyed) return send(res, failed.status, failed.body);
        } finally { active--; req.removeListener('aborted', abort); res.removeListener('close', close); }
        return;
      }
      if (AUTHORITY.has(url.pathname)) {
        const members = url.pathname === MEMBERS;
        if (members ? queryKeys.length!==1 || queryKeys[0]!=='code' || !/^[0-9]{6}\.TI$/.test(url.searchParams.get('code')) || url.searchParams.get('code').length!==9 : !!url.search) return error(res, 400, 'invalid parameters', head);
        if (members && head) return error(res, 405, 'GET only', true);
        if (head) return send(res, 200, '', undefined, true);
        if (active >= maxConcurrent) return error(res, 503, 'busy; retry later');
        active++;
        try { const result = await proxyAuthority(url.pathname + (members ? '?code='+url.searchParams.get('code') : '')); return send(res, result.status, result.bytes); }
        finally { active--; }
      }
      if (url.pathname.startsWith('/api/')) {
        if (!providers.has(url.pathname)) return error(res, 404, 'endpoint unavailable', head);
        if (head) {
          if (!providers.has(url.pathname)) return error(res, 404, 'endpoint unavailable', true);
          try { providers.validate?.(url.pathname, url.searchParams); } catch { return error(res, 400, 'invalid parameters', true); }
          return send(res, 200, '', undefined, true);
        }
        if (active >= maxConcurrent) return error(res, 503, 'busy; retry later');
        active++;
        try { const result = await providers.handle(url.pathname, url.searchParams); return send(res, result.status, result.body); }
        finally { active--; }
      }
      if (url.search) return error(res, 400, 'invalid parameters', head);
      if (prefixed && !SPA.has(url.pathname) && !/^\/assets\/index-[A-Za-z0-9_-]{4,64}\.(?:js|css)$/.test(url.pathname)) return error(res, 404, 'not found', head);
      const relative = SPA.has(url.pathname) ? 'index.html' : url.pathname.slice(1);
      if (!relative || relative.split('/').some(part => !part || part.startsWith('.'))) return error(res, 404, 'not found', head);
      const type = TYPES[path.extname(relative)];
      if (!type) return error(res, 404, 'not found', head);
      // Check every component, including dist, to reject symlinks and directories.
      let file = path.resolve(distDir);
      if ((await fs.lstat(file)).isSymbolicLink()) return error(res, 404, 'not found', head);
      const parts = relative.split('/');
      for (const part of parts) {
        file = path.join(file, part);
        if ((await fs.lstat(file)).isSymbolicLink()) return error(res, 404, 'not found', head);
      }
      const stat = await fs.stat(file);
      if (!stat.isFile() || stat.size > 12 * 1024 * 1024) return error(res, 404, 'not found', head);
      if (head) { res.writeHead(200, { ...security, 'Content-Type': type, 'Content-Length': stat.size }); return res.end(); }
      return send(res, 200, await fs.readFile(file), type);
    } catch (e) {
      if (!res.headersSent) error(res, ['ENOENT', 'ENOTDIR'].includes(e?.code) ? 404 : 503, req.url?.startsWith('/api/') ? 'upstream unavailable' : 'not found', head);
      else res.destroy();
    }
  });
  server.requestTimeout = 25000; server.headersTimeout = 10000; server.keepAliveTimeout = 3000; server.maxConnections = 64;
  const listen = server.listen.bind(server);
  server.listen = (port = 8879, host = '127.0.0.1', callback) => {
    if (host !== '127.0.0.1' || !Number.isInteger(port) || port < 0 || port > 65535) throw Error('loopback only');
    return listen(port, host, callback);
  };
  return server;
}
if (require.main === module) {
  const server = createReadonlyServer();
  server.on('error', () => { console.error('KD readonly gateway unavailable (check port 8879).'); process.exitCode = 1; });
  server.listen(8879, '127.0.0.1', () => console.log('KD V2 readonly: http://127.0.0.1:8879'));
}
module.exports = { createReadonlyServer };
