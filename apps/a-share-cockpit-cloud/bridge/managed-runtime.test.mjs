import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
const m = await import('./managed-runtime.mjs').catch(() => ({}));
test('persistent runtime key is stable, private, and not silently replaced', async () => {
  assert.equal(typeof m.initializeKey, 'function');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'kd-key-test-'));
  try {
    await fs.chmod(dir, 0o700);
    await m.initializeKey(dir);
    const first = await m.readKey(dir);
    assert.match(first, /^[a-f0-9]{64}$/);
    assert.equal((await fs.stat(path.join(dir, 'bridge.key'))).mode & 0o777, 0o600);
    await assert.rejects(m.initializeKey(dir));
    assert.equal(await m.readKey(dir), first);
    await fs.chmod(path.join(dir, 'bridge.key'), 0o644);
    await assert.rejects(m.readKey(dir), /UNSAFE/);
  } finally { await fs.rm(dir, {recursive:true,force:true}); }
});
test('key reader rejects symlinks, unsafe directories and malformed files', async () => {
  assert.equal(typeof m.readKey, 'function');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'kd-key-test-'));
  try {
    await fs.chmod(dir,0o700);
    await fs.writeFile(path.join(dir,'target'),'a'.repeat(64),{mode:0o600});
    await fs.symlink('target',path.join(dir,'bridge.key'));
    await assert.rejects(m.readKey(dir));
    await fs.unlink(path.join(dir,'bridge.key'));
    await fs.writeFile(path.join(dir,'bridge.key'),'bad',{mode:0o600});
    await assert.rejects(m.readKey(dir),/INVALID/);
    await fs.chmod(dir,0o755);
    await assert.rejects(m.readKey(dir),/UNSAFE/);
  } finally { await fs.rm(dir,{recursive:true,force:true}); }
});
test('four launch agents are private, persistent and bounded restart jobs without credentials', () => {
  assert.equal(typeof m.servicePlists,'function');
  const jobs = m.servicePlists({root:'/trusted/root',node:'/trusted/node',python:'/trusted/python',cloudflared:'/trusted/cloudflared',state:'/private/state'});
  assert.equal(jobs.length,4);
  for(const job of jobs){
    assert.match(job.xml,/<key>RunAtLoad<\/key><true\/>/);
    assert.match(job.xml,/<key>KeepAlive<\/key><true\/>/);
    assert.match(job.xml,/<key>ThrottleInterval<\/key><integer>30<\/integer>/);
    assert.match(job.xml,/<key>Umask<\/key><integer>63<\/integer>/);
    assert.doesNotMatch(job.xml,/Bearer|KD_BRIDGE_KEY|0\.0\.0\.0/);
  }
});
test('tunnel discovery accepts only exact HTTPS quick tunnel origins', () => {
  assert.equal(typeof m.tunnelOrigin,'function');
  assert.equal(m.tunnelOrigin('INFO | https://example.invalid |'),'https://example.invalid');
  assert.equal(m.tunnelOrigin('https://example.invalid.evil.invalid'),null);
  assert.equal(m.tunnelOrigin('https://example.invalid'),null);
  assert.equal(m.tunnelOrigin('https://example.invalid'),null);
});
