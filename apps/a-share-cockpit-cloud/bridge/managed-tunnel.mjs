import {spawn} from 'node:child_process';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import {privateDirectory,tunnelOrigin} from './managed-runtime.mjs';
try {
  if (process.argv.length !== 4 || !path.isAbsolute(process.argv[3])) throw Error('INVALID_ARGUMENTS');
  const dir=process.argv[2]; await privateDirectory(dir);
  const target=path.join(dir,'tunnel.json');
  let writes=Promise.resolve();
  const record = data => { writes=writes.then(async()=>{
    const tmp=path.join(dir,`tunnel-${process.pid}.tmp`);
    await fs.writeFile(tmp,JSON.stringify({...data,observedAt:new Date().toISOString()}),{mode:0o600,flag:'wx'});
    await fs.rename(tmp,target);
  });writes.catch(()=>{process.exitCode=1;child?.kill('SIGTERM');}); };
  let child;
  record({state:'starting',url:null});
  await writes;
  child=spawn(process.argv[3],['tunnel','--no-autoupdate','--url','http://127.0.0.1:8878','--protocol','http2','--metrics','127.0.0.1:28878'],{stdio:['ignore','pipe','pipe']});
  let discovered=false;
  for (const stream of [child.stdout,child.stderr]) {
    let tail='';
    stream.setEncoding('utf8');stream.on('data',chunk=>{
      tail=(tail+chunk).slice(-16384);
      const origin=tunnelOrigin(tail);
      if(origin&&!discovered){discovered=true;record({state:'needs_site_sync',url:origin});}
    });
  }
  const end=async()=>{record({state:'offline',url:null});await writes.catch(()=>{});process.exitCode=1;};
  child.once('error',end);child.once('exit',end);
  for(const signal of ['SIGTERM','SIGINT'])process.once(signal,()=>child.kill('SIGTERM'));
} catch { process.exitCode=1; }
