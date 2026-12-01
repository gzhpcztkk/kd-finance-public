import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const script=fileURLToPath(new URL('./managed-tunnel.mjs',import.meta.url));
const until=async(fn)=>{for(let n=0;n<100;n++){const r=await fn();if(r)return r;await new Promise(r=>setTimeout(r,30));}throw Error('TEST_TIMEOUT');};
test('managed tunnel records discovery, suppresses raw logs, and marks shutdown offline',async()=>{
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'kd-tunnel-test-'));await fs.chmod(dir,0o700);
  const fake=path.join(dir,'fake-cloudflared');
  await fs.writeFile(fake,`#!${process.execPath}\nconsole.error('https://example.invalid'); console.error('PRIVATE_FIXTURE_LOG');setInterval(()=>{},1000);process.on('SIGTERM',()=>process.exit(0));`,{mode:0o700});
  const child=spawn(process.execPath,[script,dir,fake],{stdio:['ignore','pipe','pipe']});let output='';child.stdout.on('data',c=>output+=c);child.stderr.on('data',c=>output+=c);
  const exited=new Promise(resolve=>child.once('exit',code=>resolve(code)));
  try {
    const current=await until(async()=>{try{const d=JSON.parse(await fs.readFile(path.join(dir,'tunnel.json'),'utf8'));return d.state==='needs_site_sync'&&d;}catch{return false;}});
    assert.equal(current.url,'https://example.invalid');
    assert.equal((await fs.stat(path.join(dir,'tunnel.json'))).mode&0o777,0o600);
    child.kill('SIGTERM');assert.equal(await exited,1);
    assert.equal(JSON.parse(await fs.readFile(path.join(dir,'tunnel.json'),'utf8')).state,'offline');
    assert.equal(output,'');
  } finally {child.kill('SIGKILL');await fs.rm(dir,{recursive:true,force:true});}
});
