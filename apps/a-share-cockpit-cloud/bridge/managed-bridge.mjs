import {readKey} from './managed-runtime.mjs';
import {createBridge} from './bridge.mjs';
try {
  if (process.argv.length !== 3) throw Error('INVALID_ARGUMENTS');
  const server = createBridge({key:await readKey(process.argv[2])});
  server.on('error',()=>{process.exitCode=1;});
  server.listen(8878,'127.0.0.1');
  for (const signal of ['SIGTERM','SIGINT']) process.once(signal,()=>{server.closeAllConnections();server.close(()=>process.exit(0));});
} catch { process.exitCode=1; }
