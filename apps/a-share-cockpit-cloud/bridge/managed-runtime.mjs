import {constants} from 'node:fs';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import {randomBytes} from 'node:crypto';

export async function privateDirectory(dir) {
  if (!path.isAbsolute(dir)) throw Error('UNSAFE_DIRECTORY');
  const s = await fs.lstat(dir);
  if (!s.isDirectory() || s.isSymbolicLink() || s.uid !== process.getuid() || (s.mode & 0o777) !== 0o700) throw Error('UNSAFE_DIRECTORY');
}
export async function initializeKey(dir) {
  await privateDirectory(dir);
  const file = await fs.open(path.join(dir,'bridge.key'), constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | constants.O_NOFOLLOW, 0o600);
  try { await file.writeFile(randomBytes(32).toString('hex')); } finally { await file.close(); }
}
export async function readKey(dir) {
  await privateDirectory(dir);
  const file = await fs.open(path.join(dir,'bridge.key'), constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const s = await file.stat();
    if (!s.isFile() || s.uid !== process.getuid() || (s.mode & 0o777) !== 0o600 || s.nlink !== 1) throw Error('UNSAFE_KEY');
    if (s.size !== 64) throw Error('INVALID_KEY');
    const key = await file.readFile('utf8');
    if (!/^[a-f0-9]{64}$/.test(key)) throw Error('INVALID_KEY');
    return key;
  } finally { await file.close(); }
}
export function tunnelOrigin(line) {
  return line.match(/(?:^|[\s|])(https:\/\/[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com)(?=[\s|]|$)/)?.[1] ?? null;
}
const xml = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
export function servicePlists({root,node,python,cloudflared,state}) {
  for (const p of [root,node,python,cloudflared,state]) if (!path.isAbsolute(p) || /[\r\n\0]/.test(p)) throw Error('INVALID_PATH');
  const bridge = path.join(root,'apps/a-share-cockpit-cloud/bridge');
  const items = [
    ['v1',[python,'-B','-m','a_share_cockpit.server','--port','8876'],root],
    ['v2',[node,path.join(root,'apps/a-share-cockpit-v2/server/kd-readonly.cjs')],path.join(root,'apps/a-share-cockpit-v2')],
    ['bridge',[node,path.join(bridge,'managed-bridge.mjs'),state],bridge],
    ['tunnel',[node,path.join(bridge,'managed-tunnel.mjs'),state,cloudflared],bridge],
  ];
  return items.map(([name,args,cwd]) => {
    const label = `cc.kd.cockpit.${name}`;
    return {label,xml:`<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>
<key>Label</key><string>${label}</string><key>ProgramArguments</key><array>${args.map(a=>`<string>${xml(a)}</string>`).join('')}</array>
<key>WorkingDirectory</key><string>${xml(cwd)}</string><key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ThrottleInterval</key><integer>30</integer><key>Umask</key><integer>63</integer>
<key>EnvironmentVariables</key><dict><key>PATH</key><string>${xml(path.dirname(node))}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
<key>StandardOutPath</key><string>/dev/null</string><key>StandardErrorPath</key><string>/dev/null</string>
</dict></plist>`};
  });
}
