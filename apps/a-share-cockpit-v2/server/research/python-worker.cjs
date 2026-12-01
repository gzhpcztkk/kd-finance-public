'use strict';
const path = require('node:path');
const childProcess = require('node:child_process');
const { REGISTRY } = require('./registry.cjs');
const { parseEnvelope } = require('./python-envelope.cjs');
const failure = reason => ({ status: 'error', reason, data: null, provenance: null, warnings: [], attempts: [] });
function createPythonWorker({ root, executable, spawn = childProcess.spawn, kill = process.kill.bind(process), registry = REGISTRY,
  setTimeout: later = setTimeout, clearTimeout: cancel = clearTimeout } = {}) {
  if (typeof root !== 'string' || !path.isAbsolute(root) || typeof executable !== 'string' || !path.isAbsolute(executable)) throw Error('INVALID_CONFIG');
  return function run({ code, part, channel, signal, budgetMs } = {}) {
    const meta = Object.hasOwn(registry, channel || '') ? registry[channel] : null;
    const market = part === 'market' && code === null && channel === 'tushare-emotion';
    if (!(market || /^(sh|sz|bj)\d{6}$/.test(code) && ['prices', 'flow', 'context', 'events'].includes(part)) || !meta?.accepted || meta.dataset !== part || !Number.isFinite(budgetMs) || budgetMs <= 0 || budgetMs > 12000) return Promise.resolve(failure('INVALID_REQUEST'));
    if (signal?.aborted) return Promise.resolve(failure('ABORTED'));
    return new Promise(resolve => {
      let child; let timer; let stopped; let settled = false; let bytes = 0; const chunks = [];
      const killGroup = () => {
        if (Number.isSafeInteger(child?.pid) && child.pid > 0) { try { kill(-child.pid, 'SIGKILL'); } catch { /* Already gone; never broaden target. */ } }
      };
      const stop = reason => { if (stopped || settled) return; stopped = reason; chunks.length = 0; killGroup(); };
      const abort = () => stop('ABORTED');
      const data = chunk => { if (stopped) return; const b = Buffer.from(chunk); bytes += b.length; if (bytes > 2 * 1024 * 1024) stop('OUTPUT_LIMIT'); else chunks.push(b); };
      const finish = value => {
        if (settled) return; settled = true;
        if (timer !== undefined) cancel(timer); signal?.removeEventListener('abort', abort);
        child?.stdout?.removeListener('data', data); child?.removeListener('error', onError); child?.removeListener('exit', onExit); child?.removeListener('close', close);
        resolve(value);
      };
      const onError = () => { if (!child?.pid) finish(failure('SPAWN_ERROR')); else stop('SPAWN_ERROR'); };
      // Kill any remaining descendants when the leader exits, including success.
      const onExit = () => killGroup();
      const close = exitCode => {
        killGroup();
        if (stopped) return finish(failure(stopped));
        let parsed;
        try { parsed = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks))); }
        catch { return finish(failure(exitCode === 0 ? 'INVALID_JSON' : 'PROCESS_EXIT')); }
        // Python's normal safe-error protocol exits 1. Preserve only its
        // controlled error envelope, never promote nonzero output to success.
        if (exitCode !== 0 && (exitCode !== 1 || parsed?.status !== 'error')) return finish(failure('PROCESS_EXIT'));
        try { finish(parseEnvelope(parsed, meta, code)); }
        catch { finish(failure('INVALID_ENVELOPE')); }
      };
      try {
        const args = market ? ['-B','-m','data_sources.cockpit_emotion','--days','3'] : ['-B', '-m', 'data_sources.cockpit_research', code, part, '--channel', channel];
        child = spawn(executable, args, {
          cwd: root, shell: false, detached: true, stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1',
            ...(!market ? { KD_RESEARCH_BUDGET_MS: String(Math.floor(budgetMs)) } : {}) },
        });
        child.on('error', onError); child.on('exit', onExit); child.on('close', close); child.stdout.on('data', data);
        signal?.addEventListener('abort', abort, { once: true });
        timer = later(() => stop('TIMEOUT'), budgetMs);
        if (signal?.aborted) abort();
      } catch { if (child?.pid) stop('SPAWN_ERROR'); else finish(failure('SPAWN_ERROR')); }
    });
  };
}
module.exports = { createPythonWorker };
