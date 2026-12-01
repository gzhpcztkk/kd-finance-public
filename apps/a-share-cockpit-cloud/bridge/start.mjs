import { randomBytes } from 'node:crypto';
import { createBridge } from './bridge.mjs';
import { readKeyFromTTY } from './key-stdin.mjs';

const stdinMode = process.argv.length === 3 && process.argv[2] === '--key-stdin';
try {
  if (process.argv.length > 2 && !stdinMode) throw Error('INVALID_ARGUMENTS');
  // Legacy first setup emits a new key privately. Restart mode never emits it.
  const key = stdinMode
    ? await readKeyFromTTY(process.stdin, () => process.stdout.write(JSON.stringify({ event: 'key_input_ready', host: '127.0.0.1', port: 8878 }) + '\n'))
    : randomBytes(32).toString('hex');
  const server = createBridge({ key });
  server.on('error', () => { process.stderr.write('BRIDGE_START_FAILED\n'); process.exitCode = 1; });
  server.listen(8878, '127.0.0.1', () => {
    process.stdout.write(JSON.stringify({ event: 'ready', host: '127.0.0.1', port: 8878, ...(stdinMode ? {} : { key }) }) + '\n');
  });
  for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => { server.closeAllConnections(); server.close(() => process.exit(0)); });
} catch { process.stderr.write('BRIDGE_START_FAILED\n'); process.exitCode = 1; }
