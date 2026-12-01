'use strict';
const controlledError = code => Object.assign(new Error(code), { code });
function createLimiter({ maxConcurrent = 4, perProvider = 2, now = Date.now, setTimeout: later = setTimeout, clearTimeout: cancel = clearTimeout } = {}) {
  let active = 0; const providers = new Map(); const queue = []; const owners = new WeakMap();
  const fits = item => active < maxConcurrent && item.resources.every(p => (providers.get(p) || 0) < perProvider) &&
    (!item.owner || ((owners.get(item.owner)?.active || 0) < item.maxConcurrent && item.resources.every(p => (owners.get(item.owner)?.providers.get(p) || 0) < item.perProvider)));
  function drain() {
    for (const item of [...queue]) {
      if (item.signal?.aborted) { item.rejectWith('ABORTED'); continue; }
      if (now() >= item.deadline) { item.rejectWith('TIMEOUT'); continue; }
      if (!fits(item)) continue;
      item.cleanup(); active++;
      for (const p of item.resources) providers.set(p, (providers.get(p) || 0) + 1);
      let own;
      if (item.owner) {
        own = owners.get(item.owner) || { active: 0, providers: new Map() }; owners.set(item.owner, own); own.active++;
        for (const p of item.resources) own.providers.set(p, (own.providers.get(p) || 0) + 1);
      }
      let released = false;
      item.resolve(() => {
        if (released) return;
        released = true; active--;
        for (const p of item.resources) { const n = providers.get(p) - 1; if (n) providers.set(p, n); else providers.delete(p); }
        if (own) { own.active--; for (const p of item.resources) { const n = own.providers.get(p) - 1; if (n) own.providers.set(p, n); else own.providers.delete(p); } }
        drain();
      });
    }
  }
  function acquire(resources, { signal, deadline = Infinity, owner, maxConcurrent: localMax = maxConcurrent, perProvider: localProvider = perProvider } = {}) {
    return new Promise((resolve, reject) => {
      let timer;
      const item = { resources: [...new Set(resources)], signal, deadline, resolve, owner, maxConcurrent: localMax, perProvider: localProvider,
        cleanup() { const i = queue.indexOf(item); if (i >= 0) queue.splice(i, 1); signal?.removeEventListener('abort', abort); if (timer !== undefined) cancel(timer); },
        rejectWith(code) { item.cleanup(); reject(controlledError(code)); },
      };
      const abort = () => item.rejectWith('ABORTED');
      queue.push(item); signal?.addEventListener('abort', abort, { once: true });
      if (Number.isFinite(deadline)) timer = later(() => item.rejectWith('TIMEOUT'), Math.max(0, deadline - now()));
      drain();
    });
  }
  return { acquire, stats: () => ({ active, providers: Object.fromEntries(providers), queued: queue.length }) };
}
// Shared by every V2 controller and legacy transport in THIS Node process only.
const sharedLimiter = createLimiter();
function providerForHostname(hostname) {
  if (hostname.endsWith('.eastmoney.com')) return 'eastmoney';
  if (hostname.endsWith('.gtimg.cn') || hostname.endsWith('.qq.com')) return 'tencent';
  if (hostname.endsWith('.sina.com.cn') || hostname.endsWith('.sinajs.cn')) return 'sina';
  if (hostname.endsWith('.awtmt.com')) return 'wscn';
  if (hostname === 'quote.cnbc.com') return 'cnbc';
  return 'unknown';
}
module.exports = { createLimiter, sharedLimiter, providerForHostname };
