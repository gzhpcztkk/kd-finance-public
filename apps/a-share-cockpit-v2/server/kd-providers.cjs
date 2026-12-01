"use strict";

// Deliberately independent of index.cjs, fetch-any/curl, persistence and .env.
const { AsyncLocalStorage } = require('node:async_hooks');
const path = require('node:path');
const format = require('./lib/format.cjs');
const netutil = require('./lib/netutil.cjs');
const { sharedLimiter, providerForHostname } = require('./research/limiter.cjs');
const HOSTS = new Set([
  'qt.gtimg.cn', 'ifzq.gtimg.cn', 'web.ifzq.gtimg.cn', 'proxy.finance.qq.com',
  'hq.sinajs.cn', 'stock2.finance.sina.com.cn', 'vip.stock.finance.sina.com.cn',
  'suggest3.sinajs.cn', 'zhibo.sina.com.cn', 'api-one-wscn.awtmt.com',
  'push2delay.eastmoney.com', 'push2.eastmoney.com', 'push2his.eastmoney.com',
  'datacenter.eastmoney.com', 'datacenter-web.eastmoney.com',
  'emweb.securities.eastmoney.com', 'searchadapter.eastmoney.com', 'quote.cnbc.com',
]);
const unavailable = (status = 503, error = 'upstream unavailable') => ({
  status, body: { ok: false, data: null, status: 'unavailable', error,
    meta: { fetchedAt: null, asOf: null, dataMode: 'unverified', sources: [], status: 'unavailable' } },
});
const clean = value => JSON.parse(JSON.stringify(value)); // NaN/Infinity become null, never fabricated zero.
const finite = value => value !== null && value !== '' && Number.isFinite(Number(value));
const num = value => finite(value) ? Number(value) : NaN;
const safeUrl = value => {
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
};
const plain = value => String(value || '').replace(/<[^>]*>/g, '').trim();

async function readBounded(response, maxBytes = 4 * 1024 * 1024) {
  if (Number(response.headers.get('content-length')) > maxBytes) {
    await response.body?.cancel().catch(() => {});
    throw Error('unavailable');
  }
  if (!response.body) return Buffer.alloc(0);
  const reader = response.body.getReader();
  const chunks = []; let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > maxBytes) throw Error('unavailable');
      chunks.push(Buffer.from(value));
    }
  } finally { await reader.cancel().catch(() => {}); }
  return Buffer.concat(chunks);
}

function createTransport({ fetchImpl = globalThis.fetch, timeoutMs = 6500, maxBytes = 4 * 1024 * 1024, maxConcurrent = 8, limiter = sharedLimiter } = {}) {
  let active = 0;
  return async function fetchText(raw, options = {}) {
    const url = new URL(raw);
    if (url.protocol !== 'https:' || !HOSTS.has(url.hostname) || url.port || url.username || url.password || active >= maxConcurrent) throw Error('unavailable');
    options.signal?.throwIfAborted();
    active++;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Math.min(options.timeout || timeoutMs, timeoutMs));
    const signal = options.signal ? AbortSignal.any([controller.signal, options.signal]) : controller.signal;
    let release;
    try {
      // Deadline begins before queueing. One permit covers fetch AND body read;
      // cancellation cannot free it while an underlying fetch is still active.
      release = await limiter.acquire([providerForHostname(url.hostname)], { signal });
      signal.throwIfAborted();
      const headers = { 'User-Agent': 'KD-Readonly-Market/2', Accept: '*/*' };
      if (safeUrl(options.referer)) headers.Referer = options.referer;
      const response = await fetchImpl(url.href, { method: 'GET', redirect: 'error', signal, headers });
      if (!response.ok) {
        await response.body?.cancel().catch(() => {});
        throw Error('unavailable');
      }
      const bytes = await readBounded(response, maxBytes);
      return new TextDecoder(options.gbk || options.encoding === 'gbk' ? 'gbk' : 'utf-8').decode(bytes);
    } finally { if (release) release(); clearTimeout(timer); active--; }
  };
}

const QUOTE = /^(?:(?:sh|sz|bj|nq)\d{6}|hk(?:\d{5}|HSI|HSTECH)|us[A-Za-z0-9._]{1,16}|wh[A-Za-z]{3,12})$/;
const STOCK = /^(?:sh|sz|bj|nq)\d{6}$/;
const FUTURE = /^(?:hf|nf)_[A-Za-z0-9]{1,12}$/;
const FUTURE_UI = /^(?:(?:hf|nf)_[A-Za-z0-9]{1,12}|BTCUSDT)$/;
const BOARD = /^(?:pt\d{8}|BK\d{4}|(?:bk|bkh|bkn|hy|gn)[A-Za-z0-9]{1,16})$/;
const required = (regex, fallback) => ({ check: v => regex.test(v), fallback });
const choice = (values, fallback) => ({ check: v => values.includes(v), fallback });
const integer = (max, fallback, min = 1) => ({ check: v => /^\d{1,5}$/.test(v) && +v >= min && +v <= max, fallback: String(fallback) });
const csv = (regex, max, fallback) => ({ check: v => v.split(',').length <= max && v.split(',').every(x => regex.test(x)), fallback });
const period = { check: v => /^20\d{2}-(?:03-31|06-30|09-30|12-31)$/.test(v), fallback: '' };
const schemas = {
  '/api/quotes': { codes: csv(QUOTE, 100) },
  '/api/minute': { code: required(QUOTE, 'sh000001') },
  '/api/batch-minute': { codes: csv(QUOTE, 30) },
  '/api/boards': { type: choice(['01', '02'], '01'), dir: choice(['0', '1'], '0'), n: integer(1000, 30) },
  '/api/board-stocks': { code: required(BOARD), dir: choice(['up', 'down'], 'down'), n: integer(400, 12) },
  '/api/futures': { list: csv(FUTURE_UI, 30, 'hf_GC,hf_XAU,hf_SI,hf_CAD,hf_CL,hf_VX,nf_AU0') },
  '/api/future-minute': { code: required(FUTURE_UI) },
  '/api/batch-fmin': { codes: csv(FUTURE_UI, 20) },
  '/api/future-daily': { code: required(FUTURE), n: integer(1000, 400) },
  '/api/rank': { sort: choice(['changepercent', 'amount', 'turnoverratio'], 'changepercent'), asc: choice(['0', '1'], '0'), n: integer(100, 30) },
  '/api/moneyflow': { n: integer(100, 20) },
  '/api/board-moneyflow': { code: required(/^BK\d{4}$/), n: integer(100, 15) },
  '/api/board-flow': { n: integer(30, 20) },
  '/api/stock-flows': { codes: csv(STOCK, 100) },
  '/api/stock-flow': { code: required(STOCK) },
  '/api/stock-boards': { code: required(STOCK) },
  '/api/finance-main': { code: required(/^(?:(?:sh|sz|bj|nq))?\d{6}$/) },
  '/api/finance-board': { period }, '/api/finance-forecast': { period },
  '/api/stock-search': { q: { check: v => v.length <= 40 && /^[\p{L}\p{N} ._-]+$/u.test(v) } },
  '/api/news': { page: integer(20, 1), size: integer(100, 40) },
  '/api/treasuries': {}, '/api/health': {},
};
const OPTIONAL = new Set(['/api/spot-table', '/api/chem-spot', '/api/treasury-history', '/api/gold', '/api/gold/history', '/api/aa-models', '/api/spend-index', '/api/ai-infra', '/api/openrouter-usage', '/api/mystery-select', '/api/chain-parse']);
function validate(route, query) {
  const schema = schemas[route];
  if (!schema) return null;
  const result = Object.create(null);
  for (const [key, value] of query) {
    if (!Object.hasOwn(schema, key) || Object.hasOwn(result, key) || !schema[key].check(value)) throw Error('invalid');
    result[key] = value;
  }
  for (const [key, rule] of Object.entries(schema)) {
    if (!Object.hasOwn(result, key)) {
      if (rule.fallback === undefined) throw Error('invalid');
      result[key] = rule.fallback;
    }
  }
  return result;
}

function createProviders({ fetchText: customFetch, timeoutMs = 12000, maxConcurrent = 4, cacheLimit = 256 } = {}) {
  const transport = customFetch || createTransport();
  const scope = new AsyncLocalStorage();
  const responses = new Map(); const inflight = new Map(); const sourceCache = new Map();
  const cache = { get: key => {
    const hit = sourceCache.get(key);
    const context = scope.getStore();
    if (hit?.data !== undefined && context) {
      for (const source of hit.sources || []) context.sources.add(source);
      context.cachedAt.push(hit.ts);
    }
    return hit;
  } };
  let active = 0;
  const boundedSet = (map, key, value) => { map.delete(key); map.set(key, value); while (map.size > cacheLimit) map.delete(map.keys().next().value); };
  const fetchText = async (url, options = {}) => {
    const context = scope.getStore();
    context?.controller.signal.throwIfAborted();
    const text = await transport(url, { ...options, signal: context?.controller.signal });
    context?.controller.signal.throwIfAborted();
    context?.sources.add(new URL(url).hostname);
    // The inherited domestic parser substitutes bid/ask/price for absent fields.
    // Keep independent raw evidence so those substitutes never become verified quotes.
    if (context) for (const match of text.matchAll(/(?:hq_str_|v_)((?:hf|nf)_[A-Za-z0-9]+)="([^"]*)"/g)) {
      const fields = match[2].split(','); const domestic = match[1].startsWith('nf_');
      const price = num(fields[domestic ? 8 : 0]);
      const settlement = num(fields[domestic ? 10 : 7]);
      const previous = domestic && !(settlement > 0) ? num(fields[5]) : settlement;
      context.futureRaw.set(match[1], { price, previous });
    }
    return text;
  };
  const entry = (data, ttl) => ({ data, ttl, ts: Date.now(), sources: [...(scope.getStore()?.sources || [])] });
  const ctx = {
    ...format, ...netutil, num, fetchText, fetchTextAny: fetchText, curlText: fetchText,
    fetchWithFallback: async (url, options = {}) => {
      const urls = [url, ...(options.hosts || []).map(host => { const u = new URL(url); u.hostname = host; return u.href; })];
      for (const candidate of urls) {
        try { const text = await fetchText(candidate, options); if (!options.accept || options.accept(text)) return text; } catch { /* finite allowlisted fallback */ }
      }
      throw Error('unavailable');
    },
    cache, cacheSet: (key, value) => boundedSet(sourceCache, key, value), entry,
    failEntry: () => ({ ts: 0, failAt: Date.now(), failCount: 1 }), quoteBackoff: () => 5000,
    TTLS: { QUOTE: 5000, STOCK_FLOW: 30000 },
  };
  ctx.qqRank = require('./lib/qq-rank.cjs')(ctx);
  ctx.fetchSinaJson = async (url, options) => JSON.parse(await fetchText(url, options));
  const tencent = require('./sources/tencent.cjs')(ctx);
  // Factory references a proxy env var but our transport never uses it; BTC paths are disabled.
  const futures = require('./sources/futures.cjs')(ctx);
  const em = require('./sources/eastmoney.cjs')(ctx);
  const sina = require('./sources/sina.cjs')(ctx);
  const finance = require('./sources/eastmoney-fin.cjs')(ctx);
  // Only current CNBC quotes; archived treasury history never invoked and receives no fs capability.
  const treasury = require('./sources/treasuries.cjs')({ ...ctx, path });
  const flowInflight = new Map();
  const nonempty = value => {
    if (!value || (Array.isArray(value) ? !value.length : !Object.keys(value).length)) throw Error('unavailable');
    return value;
  };
  const minute = async (code, isFuture) => {
    if (code === 'BTCUSDT') throw Error('unavailable');
    const value = await (isFuture ? futures.handleFutureMinute(code) : tencent.handleMinute(code));
    if (!value.points?.length) throw Error('unavailable');
    const baseline = isFuture ? scope.getStore()?.futureRaw.get(code)?.previous : value.prec;
    return { ...value, prec: Number.isFinite(baseline) && baseline > 0 ? baseline : null };
  };
  const batch = async (codes, isFuture) => {
    const data = Object.create(null);
    // Bounded batches, not N simultaneous outbound requests.
    const remaining = codes.split(',');
    await Promise.all(Array.from({ length: Math.min(3, remaining.length) }, async () => {
      while (remaining.length) {
        const code = remaining.shift();
        try { data[code] = await minute(code, isFuture); } catch { data[code] = null; }
      }
    }));
    if (!Object.values(data).some(Boolean)) throw Error('unavailable');
    return data;
  };
  async function news(q) {
    try {
      const j = JSON.parse(await fetchText(`https://zhibo.sina.com.cn/api/zhibo/feed?page=${q.page}&page_size=${q.size}&zhibo_id=152&tag_id=0`));
      return nonempty((j?.result?.data?.feed?.list || []).map(item => {
        const raw = plain(item.rich_text); const match = raw.match(/^【(.+?)】([\s\S]*)$/);
        const content = match ? match[2].trim() : raw;
        const url = safeUrl(item.url || item.docurl || item.link);
        return { id: item.id, title: match ? match[1] : plain(item.title), content, briefContent: content.slice(0, 280), time: item.create_time || null, source: '新浪财经', url, canonicalUrl: url };
      }).filter(item => item.content || item.title));
    } catch {
      // WSCN API has no equivalent numbered page: do not silently repeat page one.
      if (q.page !== '1') throw Error('unavailable');
      const j = JSON.parse(await fetchText(`https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit=${Math.min(+q.size, 50)}`));
      return nonempty((j?.data?.items || []).map(item => {
        const content = plain(item.content_text || item.content);
        const url = safeUrl(item.uri || item.url);
        const seconds = Number(item.display_time);
        const time = Number.isFinite(seconds) && seconds > 0 && seconds < 1e11 ? new Date(seconds * 1000).toISOString() : null;
        return { id: item.id, title: plain(item.title), content, briefContent: content.slice(0, 280), time, source: '华尔街见闻', url, canonicalUrl: url };
      }).filter(item => item.content || item.title));
    }
  }
  const handlers = {
    '/api/quotes': async q => {
      const data = await tencent.handleQuotes(q.codes);
      return Object.fromEntries(Object.entries(data).filter(([code, row]) => q.codes.split(',').includes(code) && row.name && row.price > 0 && row.prev > 0));
    },
    '/api/minute': q => minute(q.code, false), '/api/batch-minute': q => batch(q.codes, false),
    '/api/boards': q => tencent.handleBoards(q.type, q.dir, q.n),
    '/api/board-stocks': q => tencent.handleBoardStocks(q.code, q.dir, q.n),
    '/api/futures': async q => {
      const data = await futures.handleFutures(q.list.split(',').filter(code => code !== 'BTCUSDT').join(','));
      return Object.fromEntries(Object.entries(data).filter(([code, row]) => {
        const raw = scope.getStore()?.futureRaw.get(code);
        return q.list.split(',').includes(code) && row.name && Number.isFinite(raw?.price) && raw.price > 0 && Number.isFinite(raw?.previous) && raw.previous > 0 && row.price > 0 && row.prev > 0;
      }));
    },
    '/api/future-minute': q => minute(q.code, true), '/api/batch-fmin': q => batch(q.codes, true),
    '/api/future-daily': async q => { const value = await futures.handleFutureDaily(q.code, +q.n); nonempty(value.points); return value; },
    '/api/rank': q => em.handleRank(q.sort, q.asc, q.n),
    '/api/moneyflow': async q => { try { return nonempty(await em.handleMoneyFlowEM(q.n)); } catch { return em.handleMoneyFlow(q.n); } },
    '/api/board-moneyflow': q => em.handleBoardMoneyFlow(q.code, q.n),
    '/api/board-flow': q => em.handleBoardFlow(q.n),
    '/api/stock-flows': q => em.handleStockFlows(q.codes, flowInflight),
    '/api/stock-flow': async q => (await em.handleStockFlows(q.code, flowInflight))[0],
    '/api/stock-boards': async q => { const data = await em.handleStockBoards(q.code); if (!data.industry && !data.concepts.length) throw Error('unavailable'); return data; },
    '/api/finance-main': async q => { const data = await finance.handleFinanceMain(q.code); nonempty(data.reports); return data; },
    '/api/finance-board': async q => { const data = await finance.handleFinanceBoard(finance.validPeriod(q.period)); nonempty(data.stocks); return data; },
    '/api/finance-forecast': async q => { const data = await finance.handleFinanceForecast(finance.validPeriod(q.period)); nonempty(data.items); return data; },
    '/api/stock-search': q => sina.handleStockSearch(q.q), '/api/news': news,
    '/api/treasuries': () => treasury.handleTreasuries(),
    '/api/health': () => ({ status: 'up', mode: 'readonly', authority: '127.0.0.1:8876' }),
  };
  async function handle(route, query) {
    let q;
    try { q = validate(route, query); } catch { return unavailable(400, 'invalid parameters'); }
    if (!q) return unavailable(OPTIONAL.has(route) ? 503 : 404, 'endpoint unavailable in readonly mode');
    const key = route + JSON.stringify(q);
    const hit = responses.get(key);
    if (hit && Date.now() < hit.until) return hit.value;
    if (inflight.has(key)) return inflight.get(key);
    if (active >= maxConcurrent) return unavailable(503, 'busy; retry later');
    active++;
    const context = { controller: new AbortController(), sources: new Set(), cachedAt: [], futureRaw: new Map() };
    const promise = scope.run(context, async () => {
      let timer;
      try {
        const data = await Promise.race([
          handlers[route](q),
          new Promise((_, reject) => { timer = setTimeout(() => { context.controller.abort(); reject(Error('unavailable')); }, timeoutMs); }),
        ]);
        nonempty(data);
        const unavailableCodes = route.includes('batch-') ? Object.keys(data).filter(code => data[code] === null) : [];
        if (route === '/api/quotes' || route === '/api/futures') {
          const requested = (q.codes || q.list).split(',');
          for (const code of requested) if (!data[code]) unavailableCodes.push(code);
        }
        if (route === '/api/stock-flows') for (const code of q.codes.split(',')) if (!data.some(row => row.code === code)) unavailableCodes.push(code);
        const historical = route === '/api/future-daily';
        const asOf = historical ? data.points.at(-1)?.t || null : null;
        const warnings = [];
        if (Object.hasOwn(data, 'prec') && data.prec === null || route.includes('batch-') && Object.values(data).some(row => row && row.prec === null)) warnings.push('分时基准价缺失，保留原曲线但不可计算相对涨跌。');
        const unknownProvenance = route !== '/api/health' && context.sources.size === 0;
        if (unknownProvenance) warnings.push('共享请求未保留本次检索来源与时间，来源及检索时间未核验。');
        if (route === '/api/finance-board') warnings.push('行业聚合仅为原源盈利样本，不代表全市场行业广度。');
        if (['/api/rank', '/api/board-stocks'].includes(route)) warnings.push('腾讯回退成交额可能为成交量×现价估算；时间未验证。');
        if (route === '/api/board-flow' && data.some(row => !row.points?.length)) warnings.push('部分板块分钟资金流不可用。');
        const meta = { fetchedAt: unknownProvenance ? null : new Date(Math.min(Date.now(), ...context.cachedAt)).toISOString(), asOf, dataMode: historical ? 'historical' : 'unverified', sources: [...context.sources], status: unavailableCodes.length || warnings.length ? 'degraded' : 'ok', unavailableCodes, warnings };
        const value = { status: 200, body: clean({ ok: true, data, meta, stale: null, asof: null, source: meta.sources.join('+') || null }) };
        boundedSet(responses, key, { value, until: Date.now() + 5000 });
        return value;
      } catch {
        const value = unavailable(); boundedSet(responses, key, { value, until: Date.now() + 3000 }); return value;
      } finally { clearTimeout(timer); context.controller.abort(); active--; inflight.delete(key); }
    });
    inflight.set(key, promise);
    return promise;
  }
  return { handle, has: route => Object.hasOwn(schemas, route) || OPTIONAL.has(route), validate, cacheSize: () => responses.size };
}
module.exports = { createProviders, createTransport, readBounded, safeUrl };
