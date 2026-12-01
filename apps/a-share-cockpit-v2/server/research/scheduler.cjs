'use strict';
const { REGISTRY } = require('./registry.cjs');
const { sharedLimiter } = require('./limiter.cjs');
const REASONS = new Set(['TIMEOUT', 'ABORTED', 'PERMISSION_DENIED', 'RATE_LIMITED', 'COOLDOWN', 'SOURCE_UNAVAILABLE', 'INVALID_REQUEST', 'INVALID_JSON', 'INVALID_ENVELOPE', 'OUTPUT_LIMIT', 'SPAWN_ERROR', 'PROCESS_EXIT']);
const reasonOf = value => REASONS.has(value) ? value : 'SOURCE_UNAVAILABLE';
const errorResult = reason => ({ status: 'error', data: null, reason, attempts: [], results: [] });
// Shanghai civil day + conservative intraday session partitions. No calendar
// claim: completedDate remains caller-provided verified calendar identity.
function sessionAt(ms) {
  const iso = new Date(ms + 8 * 3600000).toISOString(); const hhmm = iso.slice(11, 16);
  const phase = hhmm < '09:15' ? 'pre' : hhmm < '11:30' ? 'am' : hhmm < '13:00' ? 'break' : hhmm < '15:00' ? 'pm' : 'close';
  return `${iso.slice(0, 10)}:${phase}`;
}
function createScheduler({ now = Date.now, budgetMs = 12000, maxConcurrent = 4, perProvider = 2, registry = REGISTRY,
  limiter = sharedLimiter,
  setTimeout: later = setTimeout, clearTimeout: cancel = clearTimeout, cacheLimit = 256 } = {}) {
  const cache = new Map(); const inflight = new Map(); const health = new Map(); const denied = new Set(); const owner = {};
  const state = channel => { if (!health.has(channel)) health.set(channel, { failures: 0, cooldownUntil: 0, probing: false, lastAttemptAt: null, lastStatus: null, reason: null }); return health.get(channel); };
  const cacheKey = (key, candidates, options) => JSON.stringify([key, sessionAt(now()), candidates.map(c => [c.channel, registry[c.channel]?.methodologyVersion]),
    options.identity?.completedDate ?? null, options.identity?.adjustment ?? null, options.identity?.methodologyVersion ?? null, Boolean(options.check)]);
  function put(key, value, ttl, session) {
    if (session !== sessionAt(now())) return;
    cache.delete(key); cache.set(key, { value, expires: now() + ttl });
    while (cache.size > Math.min(cacheLimit, 256)) cache.delete(cache.keys().next().value);
  }
  async function attempt(c, deadline, sharedSignal) {
    const meta = registry[c.channel]; const h = state(c.channel);
    const blockedReason = () => denied.has(meta.permission) ? 'PERMISSION_DENIED' : h.cooldownUntil > now() || h.probing ? 'COOLDOWN' : null;
    const initialBlock = blockedReason();
    if (initialBlock) return errorResult(initialBlock);
    const controller = new AbortController();
    let timedOut = false; let release; let operation; let abortListener; let probe = false;
    let underlyingSettled = true; let outcomeRecorded = false;
    // Both barriers must open before waking another queued operation. On an
    // abort race health can be recorded first, but the real worker still owns
    // its permit (and half-open claim) until close settles its promise.
    const releaseWhenSafe = () => {
      if (!release || !underlyingSettled || !outcomeRecorded) return;
      if (probe) h.probing = false;
      const done = release; release = null; done();
    };
    const onAbort = () => controller.abort();
    sharedSignal.addEventListener('abort', onAbort, { once: true });
    const timer = later(() => { timedOut = true; controller.abort(); }, Math.max(0, deadline - now()));
    let result; let actualAttempt = false;
    try {
      if (sharedSignal.aborted) controller.abort();
      release = await limiter.acquire(meta.resources || [meta.provider], { signal: controller.signal, deadline, owner, maxConcurrent, perProvider });
      if (now() >= deadline) { timedOut = true; throw Error('TIMEOUT'); }
      controller.signal.throwIfAborted();
      // Queueing is not admission: permissions/cooldowns can change while we
      // wait. Claim half-open ownership only after this second atomic check.
      const admissionBlock = blockedReason();
      if (admissionBlock) result = errorResult(admissionBlock);
      else {
        probe = h.cooldownUntil > 0;
        if (probe) h.probing = true;
        actualAttempt = true; h.lastAttemptAt = now(); underlyingSettled = false;
        operation = Promise.resolve().then(() => c.run({ signal: controller.signal, budgetMs: Math.max(1, deadline - now()), deadline, channel: c.channel }));
        const settled = () => { underlyingSettled = true; releaseWhenSafe(); };
        operation.then(settled, settled);
        const aborted = new Promise(resolve => {
          abortListener = () => resolve(errorResult(timedOut ? 'TIMEOUT' : 'ABORTED'));
          if (controller.signal.aborted) abortListener(); else controller.signal.addEventListener('abort', abortListener, { once: true });
        });
        result = await Promise.race([operation, aborted]);
      }
    } catch (e) { result = errorResult(timedOut ? 'TIMEOUT' : sharedSignal.aborted ? 'ABORTED' : reasonOf(e?.code)); }
    finally {
      cancel(timer); sharedSignal.removeEventListener('abort', onAbort);
      if (abortListener) controller.signal.removeEventListener('abort', abortListener);
    }
    if (!result || !['ok', 'partial', 'error'].includes(result.status)) result = errorResult('INVALID_ENVELOPE');
    if (result.status === 'error') result = { ...errorResult(reasonOf(result.reason)), retryAfterMs: Number.isFinite(result.retryAfterMs) && result.retryAfterMs > 0 ? result.retryAfterMs : undefined };
    if (actualAttempt) {
      h.lastStatus = result.status; h.reason = result.status === 'error' ? result.reason : null;
      if (result.status !== 'error') { h.failures = 0; h.cooldownUntil = 0; }
      else if (result.reason !== 'ABORTED') {
        h.failures++;
        if (result.reason === 'PERMISSION_DENIED') denied.add(meta.permission);
        if (h.failures >= 3 || probe || result.reason === 'RATE_LIMITED') h.cooldownUntil = now() + Math.max(60000, result.retryAfterMs || 0);
      }
    }
    outcomeRecorded = true; releaseWhenSafe();
    return result;
  }
  async function work(key, candidates, options, signal, deadline) {
    const results = []; const attempts = []; let selected;
    for (let i = 0; i < candidates.length && !signal.aborted; i++) {
      if (now() >= deadline) break;
      // Reserve an equal share of remaining budget for each remaining fallback/check.
      const attemptDeadline = now() + Math.floor((deadline - now()) / (candidates.length - i));
      const c = candidates[i]; const r = await attempt(c, attemptDeadline, signal);
      attempts.push({ channel: c.channel, status: r.status, ...(r.status === 'error' ? { reason: reasonOf(r.reason) } : {}) });
      if (r.status !== 'error' && r.data !== null && r.data !== undefined) {
        const retained = { ...r, channel: c.channel }; results.push(retained);
        const usable = r.provenance?.stale === false && ['live', 'intraday_snapshot', 'latest_close'].includes(r.provenance?.dataMode);
        if (!selected || (usable && !selected.current)) selected = { result: retained, current: usable };
        if (usable && !options.check) break;
      }
    }
    if (signal.aborted) return errorResult('ABORTED');
    return selected ? { ...selected.result, attempts, results, retainedHistorical: !selected.current } : { ...errorResult(now() >= deadline ? 'TIMEOUT' : attempts.at(-1)?.reason || 'SOURCE_UNAVAILABLE'), attempts };
  }
  function subscribe(entry, signal) {
    return new Promise(resolve => {
      const consumer = {}; entry.consumers.add(consumer); let settled = false;
      const finish = value => { if (settled) return; settled = true; signal?.removeEventListener('abort', abort); entry.consumers.delete(consumer); resolve(value); };
      const abort = () => { finish(errorResult('ABORTED')); if (!entry.consumers.size) entry.controller.abort(); };
      signal?.addEventListener('abort', abort, { once: true });
      if (signal?.aborted) abort(); else entry.promise.then(finish);
    });
  }
  function select(key, input, options = {}) {
    if (options.signal?.aborted) return Promise.resolve(errorResult('ABORTED'));
    const seen = new Set();
    const candidates = (Array.isArray(input) ? input : []).filter(c => {
      if (!c || typeof c.run !== 'function' || !Object.hasOwn(registry, c.channel) || !registry[c.channel].accepted || seen.has(c.channel)) return false;
      seen.add(c.channel); return true;
    }).slice(0, 3);
    const id = cacheKey(key, candidates, options); const hit = cache.get(id);
    if (hit && hit.expires > now()) { cache.delete(id); cache.set(id, hit); return Promise.resolve(structuredClone(hit.value)); }
    cache.delete(id);
    let entry = inflight.get(id);
    if (!entry || entry.controller.signal.aborted) {
      entry = { controller: new AbortController(), consumers: new Set() }; const session = sessionAt(now());
      // Server-owned caller deadline includes time before scheduler admission;
      // it may shorten but never extend this scheduler's existing budget.
      const deadline = Math.min(now() + budgetMs, Number.isFinite(options.deadline) ? options.deadline : Infinity);
      entry.promise = Promise.resolve().then(() => work(key, candidates, options, entry.controller.signal, deadline)).catch(() => errorResult('SOURCE_UNAVAILABLE')).then(value => {
        if (!entry.controller.signal.aborted) put(id, structuredClone(value), value.status === 'error' ? 3000 : key.startsWith('flow:') ? 30000 : 5000, session);
        return value;
      }).finally(() => { if (inflight.get(id) === entry) inflight.delete(id); });
      inflight.set(id, entry);
    }
    return subscribe(entry, options.signal);
  }
  return { select, cacheSize: () => cache.size, inflightSize: () => inflight.size,
    health: () => Object.fromEntries([...health].map(([c, h]) => [c, { ...h }])),
    integrationLimits: Object.freeze(['Python Retry-After metadata is not exposed by every transport; absent values are not inferred.']) };
}
module.exports = { createScheduler };
