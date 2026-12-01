import test from 'node:test';
import assert from 'node:assert/strict';
const m=await import('./cockpit-proxy.mjs').catch(()=>({}));
const email='owner@example.invalid';
const hash=Buffer.from(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(email))).toString('hex');
const env={KD_OWNER_EMAIL_SHA256:hash,KD_BRIDGE_URL:'https://example.invalid',KD_BRIDGE_KEY:'a'.repeat(64)};
function request(path='/',options={}){return new Request('https://site.example'+path,{...options,headers:{'oai-authenticated-user-email':email,...options.headers}});}
test('missing owner identity or configuration is denied before reading bridge',async()=>{
  assert.equal(typeof m.proxyRequest,'function');
  for(const [r,e] of [[new Request('https://site.example/'),env],[request('/',{headers:{'oai-authenticated-user-email':'other@example.invalid'}}),env],[request(),{}]]){
    const out=await m.proxyRequest(r,e,()=>{throw Error('must not fetch');}); assert.ok([401,403,503].includes(out.status));
  }
});
test('no write, arbitrary path or query can reach upstream',async()=>{
  for(const r of [request('/',{method:'POST'}),request('/api/scan'),request('/.env.local'),request('/api/cockpit/market?force=1'),request('/?url=https://evil.invalid')]){
    const out=await m.proxyRequest(r,env,()=>{throw Error('must not fetch');});assert.ok([400,404,405].includes(out.status));
  }
});
test('bridge URL must be HTTPS exact quick-tunnel origin',async()=>{
  for(const url of ['https://example.invalid','https://evil.invalid','https://example.invalid','https://example.invalid/path']){
    assert.equal((await m.proxyRequest(request(),{...env,KD_BRIDGE_URL:url},()=>{throw Error('never');})).status,503);
  }
});
test('successful response preserves body, strips credentials and private headers',async()=>{
  let seen;
  const out=await m.proxyRequest(request('/?view=1&tab=live',{headers:{cookie:'private',authorization:'attacker'}}),env,async(url,init)=>{
    seen={url,init};return new Response('dashboard',{headers:{'content-type':'text/html','set-cookie':'bad','location':'https://evil.invalid','server':'private'}});
  });
  assert.equal(await out.text(),'dashboard');assert.equal(seen.url,'https://example.invalid/?view=1&tab=live');
  assert.equal(seen.init.headers.authorization,'Bearer '+env.KD_BRIDGE_KEY);assert.equal(seen.init.headers.cookie,undefined);assert.equal(seen.init.redirect,'manual');
  assert.equal(out.headers.get('set-cookie'),null);assert.equal(out.headers.get('location'),null);assert.match(out.headers.get('cache-control'),/no-store/);
});
test('network error and redirect yield safe offline result not fake data',async()=>{
  for(const f of [async()=>{throw Error(env.KD_BRIDGE_KEY);},async()=>new Response(null,{status:302,headers:{location:'https://evil.invalid'}})]){
    const out=await m.proxyRequest(request('/api/cockpit/market'),env,f);assert.equal(out.status,502);assert.ok(!(await out.text()).includes(env.KD_BRIDGE_KEY));
  }
});
const navigationHeaders={accept:'text/html,application/xhtml+xml;q=0.9','sec-fetch-mode':'navigate','sec-fetch-dest':'document','sec-fetch-site':'cross-site'};
test('offline owner HTML navigation shows a safe mobile page and retries the same allowed route',async()=>{
 for(const path of ['/v2','/v2/research','/?view=1&tab=live','/index.html']) {
  for(const fetcher of [async()=>{throw Error('PRIVATE '+env.KD_BRIDGE_KEY);},async()=>new Response('PRIVATE',{status:503}),async()=>new Response(null,{status:302,headers:{location:'https://evil.invalid'}})]) {
   const out=await m.proxyRequest(request(path,{headers:navigationHeaders}),env,fetcher);
   assert.equal(out.status,502);assert.match(out.headers.get('content-type'),/^text\/html/);
   const body=await out.text();assert.match(body,/<html lang="zh-CN">/);assert.match(body,/name="viewport"/);
   assert.match(body,/服务暂时离线/);assert.match(body,/未加载行情数据/);assert.match(body,/刷新重试/);
   assert.ok(body.includes('href="'+path.replaceAll('&','&amp;')+'"'));
   assert.doesNotMatch(body,/<script|PRIVATE|trycloudflare|owner@example|<iframe/i);assert.ok(!body.includes(env.KD_BRIDGE_KEY));
   assert.equal(out.headers.get('location'),null);assert.match(out.headers.get('cache-control'),/private, no-store/);
   assert.equal(out.headers.get('x-content-type-options'),'nosniff');assert.equal(out.headers.get('referrer-policy'),'no-referrer');assert.equal(out.headers.get('x-frame-options'),'DENY');
   assert.match(out.headers.get('content-security-policy'),/frame-ancestors 'none'/);assert.match(out.headers.get('content-security-policy'),/script-src 'none'/);
  }
 }
});
test('missing bridge configuration gets a safe navigation page but remains a 503',async()=>{
 const out=await m.proxyRequest(request('/v2/review',{headers:navigationHeaders}),{...env,KD_BRIDGE_URL:''},()=>{assert.fail('must not fetch');});
 assert.equal(out.status,503);assert.match(out.headers.get('content-type'),/^text\/html/);assert.match(await out.text(),/服务暂时离线/);
});
test('offline API, asset and non-document requests retain their JSON contract',async()=>{
 for(const [path,headers] of [['/v2/api/news',{...navigationHeaders,'sec-fetch-site':'same-origin'}],['/v2/assets/index-Ab12.js',{...navigationHeaders,'sec-fetch-site':'same-origin'}],['/v2',{}],['/v2',{...navigationHeaders,accept:'application/json'}],['/v2',{...navigationHeaders,accept:'text/html;q=0'}]]) {
  const out=await m.proxyRequest(request(path,{headers}),env,async()=>{throw Error('PRIVATE');});
  assert.equal(out.status,502);assert.match(out.headers.get('content-type'),/^application\/json/);assert.deepEqual(await out.json(),{error:'BRIDGE_OFFLINE',readOnly:true});
 }
});
test('offline navigation does not bypass identity, write, path or origin gates',async()=>{
 const cases=[
  [new Request('https://site.example/v2',{headers:navigationHeaders}),401],
  [request('/v2',{headers:{...navigationHeaders,'oai-authenticated-user-email':'other@example.invalid'}}),403],
  [request('/v2',{method:'POST',headers:navigationHeaders}),405],
  [request('/v2/unknown',{headers:navigationHeaders}),404],
  [request('/?url=https://evil.invalid',{headers:navigationHeaders}),404],
  [request('/v2',{headers:{...navigationHeaders,origin:'https://evil.invalid'}}),403],
 ];
 for(const [r,status] of cases) {
  const out=await m.proxyRequest(r,env,()=>{assert.fail('must not fetch');});
  assert.equal(out.status,status);assert.match(out.headers.get('content-type'),/^application\/json/);
 }
});
test('offline and rejected HEAD requests have no body',async()=>{
 for(const [path,e,headers] of [['/v2',env,navigationHeaders],['/v2', {...env,KD_BRIDGE_URL:''},navigationHeaders],['/v2/api/news',env,{}],['/bad',env,{}],['/v2',env,{'oai-authenticated-user-email':'other@example.invalid'}]]) {
  const out=await m.proxyRequest(request(path,{method:'HEAD',headers}),e,async()=>{throw Error('PRIVATE');});
  assert.ok(out.status>=400);assert.equal(await out.text(),'');
 }
});
test('overlarge response is bounded',async()=>{
 const out=await m.proxyRequest(request('/api/cockpit/market'),env,async()=>new Response('x',{headers:{'content-length':'40000000'}})); assert.equal(out.status,502);
});
test('owner may navigate from external links but cross-site API reads remain blocked',async()=>{
 const headers={'sec-fetch-site':'cross-site','sec-fetch-mode':'navigate','sec-fetch-dest':'document'};
 for(const path of ['/?view=1&tab=live','/index.html'])assert.equal((await m.proxyRequest(request(path,{headers}),env,async()=>new Response('dashboard'))).status,200);
 for(const path of ['/api/cockpit/market','/snapshot.'+'a'.repeat(64)+'.json'])assert.equal((await m.proxyRequest(request(path,{headers}),env,()=>{throw Error('never');})).status,403);
 assert.equal((await m.proxyRequest(request('/',{headers:{...headers,'sec-fetch-mode':'cors'}}),env,()=>{throw Error('never');})).status,403);
});
test('hosted runtime gets a read-only presentation record without writes or upstream calls',async()=>{
 const out=await m.proxyRequest(request('/api/presentation'),env,()=>{throw Error('never');});
 assert.equal(out.status,200);
 assert.deepEqual(await out.json(),{presentation:{},revision:0,updatedAt:null,canEdit:false,readOnly:true});
 assert.equal(await (await m.proxyRequest(request('/api/presentation',{method:'HEAD'}),env)).text(),'');
});
test('hosted snapshot maps to the existing integrity-checked snapshot without modifying bytes',async()=>{
 const snapshot='{"id":"fixture","queries":{"evidence":{"rows":[{"value":null}]}}}';
 let target;
 const out=await m.proxyRequest(request('/api/snapshot'),env,async(url)=>{target=url;return new Response(snapshot,{headers:{'content-type':'application/json'}});});
 assert.equal(out.status,200);assert.equal(target,env.KD_BRIDGE_URL+'/api/cockpit/snapshot');assert.equal(await out.text(),snapshot);
 const head=await m.proxyRequest(request('/api/snapshot/head'),env,()=>{throw Error('never');});
 assert.equal(head.status,200);assert.deepEqual(await head.json(),{supported:false});
});
test('all hosted bootstrap routes keep owner-only, query-free and read-only restrictions',async()=>{
 for(const path of ['/api/presentation','/api/snapshot','/api/snapshot/head']){
  const noFetch=()=>{throw Error('never');};
  assert.equal((await m.proxyRequest(new Request('https://site.example'+path),env,noFetch)).status,401);
  assert.equal((await m.proxyRequest(request(path,{headers:{'oai-authenticated-user-email':'other@example.invalid'}}),env,noFetch)).status,403);
  for(const method of ['POST','PUT','PATCH','DELETE'])assert.equal((await m.proxyRequest(request(path,{method}),env,noFetch)).status,405);
  assert.equal((await m.proxyRequest(request(path+'?force=1'),env,noFetch)).status,404);
  assert.equal((await m.proxyRequest(request(path,{headers:{'sec-fetch-site':'cross-site'}}),env,noFetch)).status,403);
 }
});
test('V2 owner navigation, assets and API retain namespace and strict CSP',async()=>{
 const headers={'sec-fetch-site':'cross-site','sec-fetch-mode':'navigate','sec-fetch-dest':'document'};
 for(const path of ['/v2','/v2/','/v2/research']) {
  let target;const out=await m.proxyRequest(request(path,{headers}),env,async url=>{target=url;return new Response('V2',{headers:{'content-type':'text/html'}});});
  assert.equal(out.status,200);assert.equal(target,env.KD_BRIDGE_URL+path);assert.match(out.headers.get('content-security-policy'),/script-src 'self'/);assert.match(out.headers.get('content-security-policy'),/connect-src 'self'/);
 }
 for(const path of ['/v2/assets/index-Ab12.js','/v2/api/news']) {
  assert.equal((await m.proxyRequest(request(path,{headers}),env,()=>{throw Error('never');})).status,403);
  assert.equal((await m.proxyRequest(new Request('https://site.example'+path),env,()=>{throw Error('never');})).status,401);
 }
 for(const path of ['/v2/api/stock-search?q=%E9%93%B6%E8%A1%8C','/v2/api/quotes?codes=sh600000%2Cus%24SPX','/v2/assets/index-Ab12.js']) assert.equal((await m.proxyRequest(request(path),env,async()=>new Response('ok'))).status,200,path);
 for(const path of ['/v2/api/scan','/v2/api/news?size=101','/v2/api/news?size=1&size=2','/v2/api/stock-search?q=%FF','/v2/api/stock-search?q=%zz','/v2/api/quotes?url=http://evil.invalid','/v2/assets/index.js.map','/v2/sw.js','/v2//review']) assert.equal((await m.proxyRequest(request(path),env,()=>{throw Error('never');})).status,404,path);
});
test('V2 real provider unavailable metadata survives 503 but bridge failures are sanitized',async()=>{
 const envelope={ok:false,data:null,status:'unavailable',error:'upstream unavailable',meta:{fetchedAt:null,asOf:null,dataMode:'unverified',sources:[],status:'unavailable'}};
 const out=await m.proxyRequest(request('/v2/api/news'),env,async()=>new Response(JSON.stringify(envelope),{status:503,headers:{'content-type':'application/json'}}));
 assert.equal(out.status,503);assert.deepEqual(await out.json(),envelope);
 for(const body of ['secret transport failure',JSON.stringify({error:'UPSTREAM_UNAVAILABLE'})]) {
  const failed=await m.proxyRequest(request('/v2/api/news'),env,async()=>new Response(body,{status:503,headers:{'content-type':'application/json'}}));
  assert.equal(failed.status,502);assert.equal((await failed.text()).includes(body),false);
 }
});
test('Site rejects body headers and raw malicious request targets before forwarding',async()=>{
 for(const headers of [{'content-length':'1'},{'transfer-encoding':'chunked'}]) assert.equal((await m.proxyRequest(request('/v2',{headers}),env,()=>{throw Error('never');})).status,400);
 for(const path of ['/v2/a/../review','/v2/%2e%2e/review','/v2/%2e%2e/api/cockpit/market','/v2/\\review','/v2/api/stock-search?q=x#bad']) {
  const raw={url:'https://site.example'+path,method:'GET',headers:request().headers};
  assert.equal((await m.proxyRequest(raw,env,()=>{throw Error('never');})).status,404,path);
 }
});

test('private research trio requires exact keys and canonical code; legacy optional defaults remain',async()=>{
 for(const path of ['/v2/api/research?code=sh600519&part=prices','/v2/api/research?code=bj920001&part=context','/v2/api/research-market?days=3','/v2/api/research-health','/v2/api/news']) {
  assert.equal((await m.proxyRequest(request(path),env,async()=>new Response('ok'))).status,200,path);
  assert.equal((await m.proxyRequest(new Request('https://site.example'+path),env,()=>{throw Error('never');})).status,401);
 }
 for(const path of ['/api/research?code=sh600519&part=prices','/v2/api/research','/v2/api/research?code=sh600519','/v2/api/research?part=prices','/v2/api/research?code=SH600519&part=prices','/v2/api/research?code=sh600519&part=x','/v2/api/research?code=sh600519&part=prices&part=prices','/v2/api/research?code=sh600519%00&part=prices','/v2/api/research?code=sh600519%2Csz000001&part=prices','/v2/api/research?code='+ 'x'.repeat(5000)+'&part=prices','/v2/api/research-market','/v2/api/research-market?days=03','/v2/api/research-health?probe=1','/v2/research?code=sh600519']) {
  assert.equal((await m.proxyRequest(request(path),env,()=>{throw Error('never');})).status,404,path);
 }
});

const researchFailure=(code='sh600519')=>({ok:true,schemaVersion:1,code,state:'unavailable',data:null,provenance:null,attempts:[{channel:'tencent-qfq',status:'error',reason:'TIMEOUT'}],verification:'not_comparable',reason:'SOURCE_UNAVAILABLE'});
test('context/events 503 channels are narrow and never accepted for another part',async()=>{
 for(const [part,channel] of [['context','tushare-stock-basic'],['events','cninfo-filings']]) {
  const body={...researchFailure(),attempts:[{channel,status:'error',reason:'SOURCE_UNAVAILABLE'}]};
  const upstream=async()=>new Response(JSON.stringify(body),{status:503,headers:{'content-type':'application/json'}});
  assert.equal((await m.proxyRequest(request('/v2/api/research?code=sh600519&part='+part),env,upstream)).status,503);
  for(const wrong of ['prices','flow',part==='context'?'events':'context'])assert.equal((await m.proxyRequest(request('/v2/api/research?code=sh600519&part='+wrong),env,upstream)).status,502);
 }
});
test('market history failure keeps its registered channel only without leaking extra fields',async()=>{
 const envelope={...researchFailure(null),attempts:[{channel:'tushare-emotion',status:'error',reason:'TIMEOUT'}]};
 const upstream=body=>async()=>new Response(JSON.stringify(body),{status:503,headers:{'content-type':'application/json'}});
 const out=await m.proxyRequest(request('/v2/api/research-market?days=3'),env,upstream({...envelope,secret:'PRIVATE'}));
 assert.equal(out.status,503);assert.deepEqual(await out.json(),envelope);
 for(const channel of ['tencent-qfq','tushare-stock-basic','cninfo-filings','https://PRIVATE']){
  const wrong={...envelope,attempts:[{channel,status:'error',reason:'TIMEOUT'}]};
  const denied=await m.proxyRequest(request('/v2/api/research-market?days=3'),env,upstream(wrong));
  assert.equal(denied.status,502);assert.equal((await denied.text()).includes('PRIVATE'),false);
 }
 for(const part of ['prices','flow','events','context']){
  assert.equal((await m.proxyRequest(request('/v2/api/research?code=sh600519&part='+part),env,upstream({...envelope,code:'sh600519'}))).status,502);
 }
});
test('events fallback navigation is fixed by validated code, never copied from bridge',async()=>{
 for(const code of ['sh600519','sz000001','bj920964']) {
  const body={...researchFailure(code),attempts:[],navigation:{searchLinks:[{url:'https://127.0.0.1/?token=PRIVATE',label:'PRIVATE'}]}};
  const out=await m.proxyRequest(request('/v2/api/research?code='+code+'&part=events'),env,async()=>new Response(JSON.stringify(body),{status:503,headers:{'content-type':'application/json'}}));
  const r=await out.json();assert.equal(out.status,503);assert.equal(r.data,null);assert.equal(r.navigation.sourceStatus,'source_unavailable');
  assert.ok(r.navigation.searchLinks.length>0);assert.ok(r.navigation.searchLinks.every(l=>/^https:\/\/www\.(?:cninfo\.com\.cn|sse\.com\.cn|szse\.cn|bse\.cn)\//.test(l.url)));
  assert.equal(JSON.stringify(r).includes('PRIVATE'),false);assert.equal(r.navigation.items,undefined);
 }
});
test('unsupported official scopes preserve named safe gaps with zero attempts',async()=>{
 for(const [code,reason,status] of [['bj920964','UNSUPPORTED_MARKET','unsupported_market'],['sh000001','INSTRUMENT_TYPE_UNVERIFIED','instrument_unverified']]) {
  const body={...researchFailure(code),attempts:[],reason};
  const out=await m.proxyRequest(request('/v2/api/research?code='+code+'&part=events'),env,async()=>new Response(JSON.stringify(body),{status:503,headers:{'content-type':'application/json'}}));
  assert.equal(out.status,503);const r=await out.json();assert.equal(r.reason,reason);assert.equal(r.navigation.sourceStatus,status);assert.deepEqual(r.attempts,[]);
 }
});
test('only genuine route-specific research unavailable contract keeps 503 with sanitized fields',async()=>{
 for(const [path,code] of [['/v2/api/research?code=sh600519&part=prices','sh600519'],['/v2/api/research-market?days=3',null],['/v2/api/research-health',null]]) {
  const envelope=researchFailure(code); if(path.includes('research-market'))envelope.attempts=[{channel:'tushare-emotion',status:'error',reason:'TIMEOUT'}]; const out=await m.proxyRequest(request(path),env,async()=>new Response(JSON.stringify({...envelope,secret:'PRIVATE'}),{status:503,headers:{'content-type':'application/json'}}));
  assert.equal(out.status,503);assert.deepEqual(await out.json(),envelope);
 }
 for(const body of ['<html>PRIVATE</html>','not JSON',JSON.stringify({error:'PRIVATE'}),JSON.stringify({...researchFailure(),ok:false}),JSON.stringify({...researchFailure(),code:'sz000001'}),JSON.stringify({...researchFailure(),reason:'token=PRIVATE'}),JSON.stringify({...researchFailure(),attempts:[{channel:'https://PRIVATE',status:'error',reason:'TIMEOUT'}]})]) {
  const out=await m.proxyRequest(request('/v2/api/research?code=sh600519&part=prices'),env,async()=>new Response(body,{status:503,headers:{'content-type':'application/json'}}));
  assert.equal(out.status,502);assert.equal((await out.text()).includes('PRIVATE'),false);
 }
 const wrongRoute=await m.proxyRequest(request('/v2/api/news'),env,async()=>new Response(JSON.stringify(researchFailure()),{status:503,headers:{'content-type':'application/json'}}));assert.equal(wrongRoute.status,502);
 const wrongPart=await m.proxyRequest(request('/v2/api/research?code=sh600519&part=flow'),env,async()=>new Response(JSON.stringify(researchFailure()),{status:503,headers:{'content-type':'application/json'}}));assert.equal(wrongPart.status,502);
});

test('request cancellation reaches upstream fetch, cancels pending body and releases its reader',async()=>{
 const controller=new AbortController();let seenSignal;let cancelled=0;let stream;
 let started;const began=new Promise(resolve=>{started=resolve;});
 const pending=m.proxyRequest(request('/v2/api/research-health',{signal:controller.signal}),env,async(_url,init)=>{
  seenSignal=init.signal;stream=new ReadableStream({start(c){c.enqueue(new Uint8Array([1]));},cancel(){cancelled++;}});started();return new Response(stream);
 });
 await began;controller.abort();
 const out=await pending;assert.equal(out.status,502);assert.equal(seenSignal.aborted,true);assert.equal(cancelled,1);assert.equal(stream.locked,false);
});

test('read errors and HEAD discard safely cancel and release stream readers',async()=>{
 let cancelled=0;let stream=new ReadableStream({cancel(){cancelled++;}});
 const head=await m.proxyRequest(request('/v2/api/research-health',{method:'HEAD'}),env,async()=>new Response(stream));
 assert.equal(head.status,200);assert.equal(await head.text(),'');assert.equal(cancelled,1);assert.equal(stream.locked,false);
 stream=new ReadableStream({start(c){c.error(Error('PRIVATE'));}});
 const failed=await m.proxyRequest(request('/v2/api/research-health'),env,async()=>new Response(stream));
 assert.equal(failed.status,502);assert.equal((await failed.text()).includes('PRIVATE'),false);assert.equal(stream.locked,false);
});

test('oversized streamed body cancels and releases, aborted requests never fetch and HEAD 503 stays sanitized',async()=>{
 let cancelled=0;const stream=new ReadableStream({start(c){c.enqueue(new Uint8Array(32*1024*1024+1));},cancel(){cancelled++;}});
 const large=await m.proxyRequest(request('/v2/api/research-health'),env,async()=>new Response(stream));assert.equal(large.status,502);assert.equal(cancelled,1);assert.equal(stream.locked,false);
 const ac=new AbortController();ac.abort();assert.equal((await m.proxyRequest(request('/v2/api/research-health',{signal:ac.signal}),env,()=>{throw Error('must not fetch');})).status,502);
 const head=await m.proxyRequest(request('/v2/api/research-health',{method:'HEAD'}),env,async()=>new Response('PRIVATE',{status:503,headers:{'content-type':'application/json'}}));
 assert.equal(head.status,502);assert.equal((await head.text()).includes('PRIVATE'),false);
});
