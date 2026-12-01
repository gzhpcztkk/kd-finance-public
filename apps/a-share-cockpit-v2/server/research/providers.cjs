'use strict';
const path = require('node:path');
const { isDeepStrictEqual } = require('node:util');
const { REGISTRY } = require('./registry.cjs');
const { createPythonWorker } = require('./python-worker.cjs');
const { createScheduler } = require('./scheduler.cjs');
const { parseEnvelope } = require('./python-envelope.cjs');
const { comparable, independentOrigins } = require('./contracts.cjs');

const RESEARCH_ROUTES = new Set(['/api/research', '/api/research-market', '/api/research-health']);
const REASONS = new Set(['SOURCE_UNAVAILABLE', 'CAPABILITY_NOT_READY', 'BUSY', 'TIMEOUT', 'ABORTED', 'PERMISSION_DENIED', 'RATE_LIMITED', 'COOLDOWN',
  'INVALID_REQUEST', 'INVALID_JSON', 'INVALID_ENVELOPE', 'OUTPUT_LIMIT', 'SPAWN_ERROR', 'PROCESS_EXIT', 'UNSUPPORTED_MARKET', 'INSTRUMENT_TYPE_UNVERIFIED']);
const reasonOf = reason => REASONS.has(reason) ? reason : 'SOURCE_UNAVAILABLE';
const channels = Object.freeze({ prices: ['tencent-qfq', 'tushare-qfq'], flow: ['tushare-dc', 'tushare-ths', 'tushare-moneyflow'], context: ['tushare-stock-basic'], events: ['cninfo-filings'], market: ['tushare-emotion'] });
function unavailableResearch(code = null, reason = 'SOURCE_UNAVAILABLE', attempts = []) {
  return { status: 503, body: { ok: true, schemaVersion: 1, code, state: 'unavailable', data: null, provenance: null,
    attempts: safeAttempts(attempts), verification: 'not_comparable', reason: reasonOf(reason) } };
}
function safeAttempts(attempts) {
  return (Array.isArray(attempts) ? attempts : []).filter(a => Object.hasOwn(REGISTRY, a?.channel) && REGISTRY[a.channel].accepted).slice(0, 3)
    .map(a => ({ channel: a.channel, status: ['ok', 'partial', 'error'].includes(a.status) ? a.status : 'error', reason: a.reason ? reasonOf(a.reason) : null }));
}
function validateResearch(route, params) {
  if (!RESEARCH_ROUTES.has(route) || !(params instanceof URLSearchParams)) throw Error('INVALID_REQUEST');
  const entries = [...params]; const names = entries.map(([name]) => name);
  const required = route === '/api/research' ? ['code', 'part'] : route === '/api/research-market' ? ['days'] : [];
  if (names.length !== required.length || new Set(names).size !== names.length || !names.every(name => required.includes(name))) throw Error('INVALID_REQUEST');
  if (route === '/api/research' && (!/^(sh|sz|bj)\d{6}$/.test(params.get('code')) || !['prices', 'flow', 'events', 'context'].includes(params.get('part')))) throw Error('INVALID_REQUEST');
  if (route === '/api/research-market' && params.get('days') !== '3') throw Error('INVALID_REQUEST');
}
function comparisonData(r) {
  return r.provenance?.dataset === 'prices' ? r.data?.bars : {
    snapshot: r.data?.snapshot, series: r.data?.series?.map(s => ({ methodologyVersion: s.methodologyVersion, rows: s.rows })),
  };
}
function componentRecords(results, code) {
  // Reuse the registered envelope validator; expose only its exact provenance
  // contract, never raw source data/errors/URLs or scheduler implementation fields.
  return results.flatMap(result => {
    const meta = REGISTRY[result?.provenance?.channel];
    if (!meta?.accepted) return [];
    const checked = parseEnvelope({ status: result.status, data: result.data, provenance: result.provenance }, meta, code);
    return checked.status === 'error' ? [] : [checked];
  }).slice(0, 3);
}
function priceDifferences(code, records) {
  const differences = [];
  for (let i = 0; i < records.length; i++) for (let j = i + 1; j < records.length; j++) {
    const left = records[i]; const right = records[j];
    if (left.provenance.dataset !== 'prices' || right.provenance.dataset !== 'prices' || verificationOf(code, [left, right]) !== 'conflict') continue;
    const pair = { leftChannel: left.provenance.channel, rightChannel: right.provenance.channel };
    const byDate = new Map(right.data.bars.map(bar => [bar.date, bar]));
    let difference;
    for (const bar of left.data.bars) {
      const other = byDate.get(bar.date); if (!other) continue;
      for (const field of ['open', 'high', 'low', 'close', 'volumeHands', 'amountYuan']) {
        if (typeof bar[field] === 'number' && Number.isFinite(bar[field]) && typeof other[field] === 'number' && Number.isFinite(other[field]) && bar[field] !== other[field] && Number.isFinite(other[field] - bar[field])) {
          difference = { state: 'conflict', ...pair, date: bar.date, field, leftValue: bar[field], rightValue: other[field], delta: other[field] - bar[field] }; break;
        }
      }
      if (difference) break;
    }
    differences.push(difference ?? { state: 'not_comparable', ...pair, reason: 'NO_ALIGNED_NUMERIC_DIFFERENCE' });
  }
  return differences.slice(0, 3);
}
// A transport is not an origin. Compare definitions/date/unit/adjustment first,
// then actual data; unknown origins can never establish independent agreement.
function verificationOf(code, results) {
  if (!results.length) return 'not_comparable';
  if (results.length === 1) return 'single_origin';
  let allComparable = true; let independentMatch = false;
  for (let i = 0; i < results.length; i++) for (let j = i + 1; j < results.length; j++) {
    const a = results[i]; const b = results[j];
    const sameScope = ['dataset', 'frequency', 'timestampPrecision', 'universeId', 'asOf'].every(k => a.provenance?.[k] === b.provenance?.[k]);
    if (!sameScope || !comparable({ ...a.provenance, code }, { ...b.provenance, code })) { allComparable = false; continue; }
    if (!isDeepStrictEqual(comparisonData(a), comparisonData(b))) return 'conflict';
    if (independentOrigins([a.provenance, b.provenance]) >= 2) independentMatch = true;
  }
  return !allComparable ? 'not_comparable' : independentMatch ? 'independent_match' : 'single_origin';
}
const normalizeFlowRow = row => ({ ...row, ...Object.fromEntries(['mainNetYuan', 'mainNetPct', 'largeNetYuan', 'extraLargeNetYuan', 'buyYuan', 'sellYuan'].map(k => [k, row[k] ?? null])) });
function flowPayload(results, selected) {
  const snapshotOwner = selected.data.snapshot ? selected : results.find(r => r.data.snapshot);
  return { snapshot: snapshotOwner ? normalizeFlowRow(snapshotOwner.data.snapshot) : null, snapshotProvenance: snapshotOwner?.data.snapshotProvenance ?? null,
    // Supplier definitions stay in separate series; never sum/average them.
    series: results.flatMap(r => r.data.series.map(s => ({ methodologyVersion: s.methodologyVersion, provenance: s.provenance, rows: s.rows.map(normalizeFlowRow) }))).slice(0, 3) };
}
function createResearchProviders({ worker = createPythonWorker({ root: path.resolve(__dirname, '../../../..'), executable: '/opt/homebrew/bin/python3' }), scheduler = createScheduler(), handlers = {} } = {}) {
  const run = async request => {
    try { return parseEnvelope(await worker(request), REGISTRY[request.channel], request.code); }
    catch { return { status: 'error', data: null, reason: 'SOURCE_UNAVAILABLE' }; }
  };
  async function handle(route, params, { signal } = {}) {
    const deadline = Date.now() + 12000;
    validateResearch(route, params);
    // Only real consumer cancellation reaches scheduler.subscribe. Its own
    // attempt deadline records TIMEOUT and retains earlier successful checks.
    const handlerSignal = () => {
      const timeout = AbortSignal.timeout(Math.max(1, deadline - Date.now()));
      return signal ? AbortSignal.any([signal, timeout]) : timeout;
    };
    const code = params.get('code'); const part = route === '/api/research-market' ? 'market' : params.get('part');
    try {
      if (route === '/api/research-health') {
        const actual = scheduler.health();
        const data = { channels: Object.values(REGISTRY).map(meta => {
          const h = actual[meta.channel];
          return { channel: meta.channel, dataset: meta.dataset, provider: meta.envelopeProvider, upstreamOrigin: meta.upstreamOrigin,
            methodologyVersion: meta.methodologyVersion, accepted: meta.accepted, evidenceScope: meta.evidenceScope,
            status: ['ok', 'partial', 'error'].includes(h?.lastStatus) ? h.lastStatus : 'not_checked',
            lastAttemptAt: Number.isFinite(h?.lastAttemptAt) ? h.lastAttemptAt : null,
            reason: h?.reason ? reasonOf(h.reason) : null,
            failures: Number.isSafeInteger(h?.failures) && h.failures >= 0 ? h.failures : 0,
            cooldownUntil: Number.isFinite(h?.cooldownUntil) ? h.cooldownUntil : null };
        }) };
        return { status: 200, body: { ok: true, schemaVersion: 1, code: null, state: 'partial', data, provenance: null, attempts: [], verification: 'not_comparable' } };
      }
      const capability = route === '/api/research-market' ? 'market' : part;
      // Known non-supported scopes are not upstream failures. Never let three
      // BSE lookups open CNINFO's circuit for otherwise supported SH/SZ issuers.
      if (capability === 'events' && !/^(?:sh6\d{5}|sz[03]\d{5})$/.test(code)) return require('./events.cjs').unavailableEvents(code,
        code.startsWith('bj') ? 'UNSUPPORTED_MARKET' : 'INSTRUMENT_TYPE_UNVERIFIED', []);
      if (!['prices', 'flow', 'context', 'events', 'market'].includes(capability)) {
        // Only server-trusted future implementations may extend these fixed
        // capabilities. Query values never select a module, URL or executable.
        if (typeof handlers[capability] === 'function') return await handlers[capability]({ code, days: capability === 'market' ? 3 : undefined, signal: handlerSignal() });
        return unavailableResearch(code, 'CAPABILITY_NOT_READY');
      }
      if (typeof handlers[capability] === 'function') return await handlers[capability]({ code, signal: handlerSignal() });
      const result = await scheduler.select(`${part}:${code}`, channels[part].map(channel => ({ channel, run: options => run({ ...options, code, part }) })), {
        signal, deadline, check: true, identity: { completedDate: null, adjustment: part === 'prices' ? 'qfq' : 'none', methodologyVersion: `registered-${part}-v1` },
      });
      const attempts = safeAttempts(result.attempts);
      if (result.status === 'error' || !result.data || !result.results?.length) return part === 'events' ? require('./events.cjs').unavailableEvents(code, result.reason, attempts) : unavailableResearch(code, result.reason, attempts);
      const successful = result.results;
      const components = componentRecords(successful, code);
      const verification = verificationOf(code, successful);
      const partial = result.status === 'partial' || result.retainedHistorical || attempts.some(a => a.status !== 'ok') || successful.some(r =>
        r.status !== 'ok' || r.provenance.stale || !r.provenance.complete || !['live', 'intraday_snapshot', 'latest_close'].includes(r.provenance.dataMode));
      let data = part === 'flow' ? flowPayload(successful, result) : result.data;
      if (part === 'prices') {
        const identityOK = result.data.stockIdentityVerified === true &&
          require('./price-identity.cjs').validPriceIdentity(result.data.identityEvidence, code, result.provenance, result.data.bars);
        data = { ...result.data, stockIdentityVerified: identityOK, identityEvidence: identityOK ? result.data.identityEvidence : null };
      }
      if (part === 'context' && Date.now() < deadline && !signal?.aborted) {
        const { createProviders, createTransport } = require('../kd-providers.cjs');
        const timeoutMs = Math.max(1, Math.min(3000, deadline - Date.now()));
        const abort = AbortSignal.timeout(Math.max(1, deadline - Date.now()));
        const boundedSignal = signal ? AbortSignal.any([signal, abort]) : abort;
        const transport = createTransport({ timeoutMs }); let requests = 0;
        const legacy = createProviders({ timeoutMs, fetchText: (url, options) => {
          if (++requests > 2) throw Error('unavailable');
          return transport(url, { ...options, signal: options?.signal ? AbortSignal.any([options.signal, boundedSignal]) : boundedSignal });
        } });
        data = await require('./context.cjs').legacyContext(data, code, { signal: boundedSignal, deadline, legacy });
      }
      return { status: 200, body: { ok: true, schemaVersion: 1, code, state: verification === 'conflict' ? 'conflict' : partial ? 'partial' : 'ok',
        data,
        provenance: result.provenance, components: components.map(record => ({ ...record.provenance })),
        ...(part === 'prices' && verification === 'conflict' ? { comparisons: priceDifferences(code, components) } : {}), attempts, verification } };
    } catch { return unavailableResearch(code); }
  }
  return { has: route => RESEARCH_ROUTES.has(route), validate: validateResearch, handle };
}
module.exports = { createResearchProviders, validateResearch, unavailableResearch, verificationOf, RESEARCH_ROUTES };
