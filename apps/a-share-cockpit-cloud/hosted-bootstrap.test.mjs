import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { loadHostedSnapshot } from '../a-share-cockpit/src/hosted-query-bootstrap.js';
import { proxyRequest } from './site/lib/cockpit-proxy.mjs';

// Exercise the actual protected hosted loader, without modifying or disabling it.
const email='owner@example.invalid';
const hash=Buffer.from(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(email))).toString('hex');
const env={KD_OWNER_EMAIL_SHA256:hash,KD_BRIDGE_URL:'https://example.invalid',KD_BRIDGE_KEY:'a'.repeat(64)};
test('actual hosted loader boots complete reviewed snapshot alongside presentation',async()=>{
 const raw=await readFile(new URL('../a-share-cockpit/src/data.json',import.meta.url),'utf8');
 const reviewed=JSON.parse(raw);
 for(const seed of [reviewed,{...reviewed,_dataAppQueryLoading:{version:1,snapshotSha256:'b'.repeat(64)}}]){
  const request=(path)=>proxyRequest(new Request('https://example.invalid'+path,{headers:{'oai-authenticated-user-email':email,'sec-fetch-site':'same-origin'}}),env,async target=>{
   assert.equal(target,env.KD_BRIDGE_URL+'/api/cockpit/snapshot');
   return new Response(raw,{headers:{'content-type':'application/json'}});
  });
  const [loaded,presentation]=await Promise.all([loadHostedSnapshot(seed,{request}),request('/api/presentation')]);
  assert.equal(presentation.status,200);assert.equal((await presentation.json()).canEdit,false);
  assert.equal(loaded.deferred,false);assert.deepEqual(loaded.snapshot,reviewed);
  assert.ok(Object.keys(loaded.snapshot.queries).length>0);
 }
});
