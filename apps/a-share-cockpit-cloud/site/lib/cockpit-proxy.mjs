// The Sites owner-only gate runs first; verify its authenticated identity again.
import { v2Target, v2Mime, V2_CSP } from './v2-policy.mjs';
const LIMIT=32*1024*1024;
const baseHeaders={'cache-control':'private, no-store','x-content-type-options':'nosniff','referrer-policy':'no-referrer','x-frame-options':'DENY','content-security-policy':"frame-ancestors 'none'; base-uri 'self'; object-src 'none'"};
function jsonResult(code,status,head){return new Response(head?null:JSON.stringify({error:code,readOnly:true}),{status,headers:{...baseHeaders,'content-type':'application/json; charset=utf-8'}});}
function offlinePage(status,path,head){
  // path is assigned only after owner, route and origin validation. Escape it
  // again for HTML; never interpolate an upstream error, hostname or credential.
  const href=path.replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll("'",'&#39;');
  const body=`<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>服务暂时离线 · KD 只读看板</title>
<style>body{margin:0;background:#f4f6f8;color:#18212b;font-family:system-ui,-apple-system,"PingFang SC",sans-serif;line-height:1.7}main{box-sizing:border-box;width:calc(100% - 32px);max-width:560px;margin:12vh auto;padding:28px;background:#fff;border:1px solid #dce2e8;border-radius:16px}h1{font-size:clamp(24px,6vw,32px);line-height:1.3;margin:16px 0}p{margin:16px 0}.label{font-size:13px;color:#526171}a{display:inline-block;min-height:44px;box-sizing:border-box;padding:10px 20px;border-radius:8px;background:#174c78;color:white;text-decoration:none;font-weight:600}a:focus-visible{outline:3px solid #d17800;outline-offset:4px}.note{font-size:14px;color:#526171}</style></head>
<body><main><div class="label">KD 金融看板 · 私有 · 只读</div><h1>服务暂时离线</h1><p>暂时无法连接数据服务，本页未加载行情数据。请勿将此状态视为行情或交易信号。</p><p>请确认本地数据服务和安全连接已恢复，再刷新重试。无需更改访问权限。</p><a href="${href}">刷新重试</a><p class="note">刷新只会重新读取当前页面，不会执行交易或修改账户。</p></main></body></html>`;
  return new Response(head?null:body,{status,headers:{...baseHeaders,'content-type':'text/html; charset=utf-8','content-security-policy':"default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",'cross-origin-resource-policy':'same-origin'}});
}
async function digest(value){return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))),b=>b.toString(16).padStart(2,'0')).join('');}
function permitted(url){
  if(url.pathname==='/'||url.pathname==='/index.html'){
    const keys=[...url.searchParams.keys()];
    return new Set(keys).size===keys.length&&keys.every(k=>k==='view'?url.searchParams.get(k)==='1':k==='tab'&&['market','plans','coverage','live'].includes(url.searchParams.get(k)));
  }
  return !url.search&&(['/api/cockpit/market','/api/cockpit/snapshot','/api/cockpit/health','/api/presentation','/api/snapshot','/api/snapshot/head'].includes(url.pathname)||/^\/snapshot\.[a-f0-9]{64}\.json$/.test(url.pathname));
}
const researchRoutes=new Set(['/api/research','/api/research-market','/api/research-health']);
const researchChannels=new Set(['tencent-qfq','tushare-qfq','tushare-dc','tushare-ths','tushare-moneyflow','tushare-stock-basic','cninfo-filings','tushare-emotion']);
const researchReasons=new Set(['SOURCE_UNAVAILABLE','CAPABILITY_NOT_READY','BUSY','TIMEOUT','ABORTED','PERMISSION_DENIED','RATE_LIMITED','COOLDOWN','INVALID_REQUEST','INVALID_JSON','INVALID_ENVELOPE','OUTPUT_LIMIT','SPAWN_ERROR','PROCESS_EXIT','UNSUPPORTED_MARKET','INSTRUMENT_TYPE_UNVERIFIED']);
function officialNavigation(code,reason){
 const searchLinks=code.startsWith('bj')?[{publisher:'BSE',label:'北交所官方公告检索（导航，非公告记录）',url:'https://www.bse.cn/disclosure/announcement.html'}]:[
  {publisher:'CNINFO',label:'巨潮资讯官方公告检索（导航，非公告记录）',url:'https://www.cninfo.com.cn/new/disclosure'},
  code.startsWith('sh')?{publisher:'SSE',label:'交易所官方公告检索（导航，非公告记录）',url:'https://www.sse.com.cn/disclosure/listedinfo/announcement/'}:{publisher:'SZSE',label:'交易所官方公告检索（导航，非公告记录）',url:'https://www.szse.cn/disclosure/listed/notice/index.html'}];
 return {searchLinks,sourceStatus:reason==='UNSUPPORTED_MARKET'?'unsupported_market':reason==='INSTRUMENT_TYPE_UNVERIFIED'?'instrument_unverified':'source_unavailable',lookbackDays:30};
}
function researchUnavailable(record,route,url){
  const code=route==='/api/research'?url.searchParams.get('code'):null;
  const part=url.searchParams.get('part');
  const allowedChannels=route==='/api/research'?new Set(part==='prices'?['tencent-qfq','tushare-qfq']:part==='flow'?['tushare-dc','tushare-ths','tushare-moneyflow']:part==='context'?['tushare-stock-basic']:part==='events'?['cninfo-filings']:[]):route==='/api/research-market'?new Set(['tushare-emotion']):researchChannels;
  if(record?.ok!==true||record.schemaVersion!==1||record.code!==code||record.state!=='unavailable'||record.data!==null||record.provenance!==null||record.verification!=='not_comparable'||!Array.isArray(record.attempts)||record.attempts.length>3)return null;
  if(Object.hasOwn(record,'reason')&&!researchReasons.has(record.reason))return null;
  const seen=new Set();const attempts=[];
  for(const a of record.attempts){
    if(!a||!allowedChannels.has(a.channel)||seen.has(a.channel)||a.status!=='error'||!(a.reason===null||researchReasons.has(a.reason)))return null;
    seen.add(a.channel);attempts.push({channel:a.channel,status:a.status,reason:a.reason});
  }
  // Do not forward raw bridge exceptions, unknown fields or credential-bearing
  // strings. ok:true denotes a valid research answer, not source health.
  return {ok:true,schemaVersion:1,code,state:'unavailable',data:null,provenance:null,attempts,verification:'not_comparable',...(Object.hasOwn(record,'reason')?{reason:record.reason}:{}),...(route==='/api/research'&&part==='events'?{navigation:officialNavigation(code,record.reason)}:{})};
}
async function readBody(upstream,signal,head){
  if(head){await upstream.body?.cancel();return null;}
  if(!upstream.body)return null;
  const reader=upstream.body.getReader();const chunks=[];let size=0;let complete=false;
  const abort=()=>{void reader.cancel().catch(()=>{});};
  signal.addEventListener('abort',abort,{once:true});
  try{
    signal.throwIfAborted();
    while(true){
      const {value,done}=await reader.read();signal.throwIfAborted();if(done){complete=true;break;}
      size+=value.byteLength;if(size>LIMIT)throw Error('RESPONSE_TOO_LARGE');chunks.push(value);
    }
    const body=new Uint8Array(size);let offset=0;for(const chunk of chunks){body.set(chunk,offset);offset+=chunk.length;}return body;
  }finally{
    signal.removeEventListener('abort',abort);
    if(!complete){try{await reader.cancel();}catch{/* Stream errors are never exposed. */}}
    reader.releaseLock();
  }
}
export async function proxyRequest(request,env,fetcher=fetch){
  let offlinePath=null;
  const head=request.method==='HEAD';
  const result=(code,status)=>offlinePath!==null&&['BRIDGE_OFFLINE','BRIDGE_NOT_CONFIGURED'].includes(code)?offlinePage(status,offlinePath,head):jsonResult(code,status,head);
  if(!/^[a-f0-9]{64}$/.test(env.KD_OWNER_EMAIL_SHA256||''))return result('NOT_CONFIGURED',503);
  const email=request.headers.get('oai-authenticated-user-email')?.trim().toLowerCase();
  if(!email)return result('SIGN_IN_REQUIRED',401);
  if(await digest(email)!==env.KD_OWNER_EMAIL_SHA256)return result('OWNER_ONLY',403);
  if(!['GET','HEAD'].includes(request.method))return result('READ_ONLY',405);
  if(request.body||request.headers.get('transfer-encoding')||(request.headers.has('content-length')&&request.headers.get('content-length')!=='0'))return result('BODY_NOT_ALLOWED',400);
  // Validate what the runtime exposes before URL normalization. An HTTP runtime
  // may already have normalized its Request URL; the bridge and gateway repeat
  // raw request-target checks independently.
  const raw=request.url.match(/^https:\/\/[^/?#]+(\/[^#]*)?$/)?.[1]||'';
  if(!raw||/[\\#\x00-\x20\x7f]/.test(raw)||raw.split('?')[0].includes('%')||raw.split('?')[0].split('/').some(part=>part==='.'||part==='..'))return result('PATH_NOT_ALLOWED',404);
  const url=new URL(request.url);
  const v2=v2Target(raw);
  if(!v2&&!permitted(url))return result('PATH_NOT_ALLOWED',404);
  const ownerNavigation=(v2?.kind==='spa'||['/','/index.html'].includes(url.pathname))&&request.headers.get('sec-fetch-mode')==='navigate'&&request.headers.get('sec-fetch-dest')==='document';
  if(!ownerNavigation&&!['','same-origin','none'].includes(request.headers.get('sec-fetch-site')||''))return result('SAME_ORIGIN_REQUIRED',403);
  if(request.headers.get('origin')&&request.headers.get('origin')!==url.origin)return result('SAME_ORIGIN_REQUIRED',403);
  const acceptsHtml=(request.headers.get('accept')||'').split(',').some(value=>/^text\/html\s*(?:;|$)/i.test(value.trim())&&!/;\s*q\s*=\s*0(?:\.0*)?\s*(?:;|$)/i.test(value));
  if(ownerNavigation&&acceptsHtml)offlinePath=url.pathname+url.search;
  if(!/^https:\/\/[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com$/.test(env.KD_BRIDGE_URL||'')||!/^[a-f0-9]{64}$/.test(env.KD_BRIDGE_KEY||''))return result('BRIDGE_NOT_CONFIGURED',503);
  // Hosted Data runtime reads these before rendering. This relay has no stored
  // presentation edits; retain authored defaults and explicitly deny editing.
  if(url.pathname==='/api/presentation'||url.pathname==='/api/snapshot/head'){
    const record=url.pathname==='/api/presentation'
      ?{presentation:{},revision:0,updatedAt:null,canEdit:false,readOnly:true}
      :{supported:false}; // The runtime falls back to the complete reviewed snapshot.
    return new Response(request.method==='HEAD'?null:JSON.stringify(record),{headers:{...baseHeaders,'content-type':'application/json; charset=utf-8'}});
  }
  const upstreamPath=url.pathname==='/api/snapshot'?'/api/cockpit/snapshot':url.pathname;
  try{
    const timeout=AbortSignal.timeout(45000);const signal=request.signal?AbortSignal.any([request.signal,timeout]):timeout;
    signal.throwIfAborted();
    const upstream=await fetcher(env.KD_BRIDGE_URL+upstreamPath+url.search,{method:request.method,headers:{authorization:'Bearer '+env.KD_BRIDGE_KEY,accept:'*/*'},redirect:'manual',signal});
    const providerUnavailable=v2?.kind==='api'&&upstream.status===503&&/^application\/json(?:;|$)/.test(upstream.headers.get('content-type')||'');
    if((upstream.status>=300&&upstream.status<400)||upstream.status===401||(upstream.status>=500&&!providerUnavailable)){await upstream.body?.cancel();return result('BRIDGE_OFFLINE',502);}
    if(Number(upstream.headers.get('content-length'))>LIMIT){await upstream.body?.cancel();return result('RESPONSE_TOO_LARGE',502);}
    let body=await readBody(upstream,signal,request.method==='HEAD');
    if(providerUnavailable){
      // A transport outage lacks provider metadata. Only a genuine unavailable
      // envelope may keep 503; never surface arbitrary bridge exception text.
      let record;try{record=JSON.parse(new TextDecoder().decode(body));}catch{return result('BRIDGE_OFFLINE',502);}
      if(researchRoutes.has(v2.route)){
        const safe=researchUnavailable(record,v2.route,url);if(!safe)return result('BRIDGE_OFFLINE',502);body=JSON.stringify(safe);
      }else if(record?.ok!==false||record.data!==null||record.status!=='unavailable'||record.meta?.status!=='unavailable'||!['unverified','live','intraday','latest_close','historical'].includes(record.meta?.dataMode)||!Array.isArray(record.meta?.sources))return result('BRIDGE_OFFLINE',502);
    }
    return new Response(body,{status:upstream.status,headers:{...baseHeaders,...(v2?{'content-security-policy':V2_CSP,'cross-origin-resource-policy':'same-origin'}:{}),'content-type':v2?v2Mime(upstream.headers.get('content-type')):upstream.headers.get('content-type')||'application/octet-stream'}});
  }catch(error){return result(error?.message==='RESPONSE_TOO_LARGE'?'RESPONSE_TOO_LARGE':'BRIDGE_OFFLINE',502);}
}
