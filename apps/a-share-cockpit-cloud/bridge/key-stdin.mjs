// Never print the secret, place it in argv/env, or persist it. Raw TTY mode must
// be active before readiness is emitted, so an orchestrator can safely paste.
export function readKeyFromTTY(input, onReady, timeoutMs = 60_000) {
  if (!input?.isTTY || typeof input.setRawMode !== 'function' || !Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 60_000) return Promise.reject(Error('INVALID_KEY_INPUT'));
  return new Promise((resolve, reject) => {
    const bytes = Buffer.alloc(64); let used = 0; let finished = false; let timer;
    const finish = (valid) => {
      if (finished) return; finished = true;
      clearTimeout(timer); input.pause();
      input.off('data', onData); input.off('end', fail); input.off('error', fail);
      let key;
      if (valid) key = bytes.toString('ascii');
      bytes.fill(0);
      try { input.setRawMode(false); } catch { valid = false; }
      if (valid) resolve(key); else reject(Error('INVALID_KEY_INPUT'));
    };
    const fail = () => finish(false);
    const onData = chunk => {
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      for (let i = 0; i < data.length; i++) {
        const c = data[i];
        if (c === 10 || c === 13) {
          const valid = used === 64 && data.subarray(i).every(value => value === 10 || value === 13);
          data.fill(0); finish(valid); return;
        }
        if (used === 64 || !((c >= 48 && c <= 57) || (c >= 97 && c <= 102))) { data.fill(0); fail(); return; }
        bytes[used++] = c;
      }
      data.fill(0);
    };
    try {
      input.setRawMode(true);
      input.on('data', onData); input.once('end', fail); input.once('error', fail);
      timer = setTimeout(fail, timeoutMs);
      onReady(); input.resume();
    } catch { fail(); }
  });
}
