import type { Component, IntradayEvidence, Market } from './model';

const MAX_AGE = 120_000;
const count = (n:unknown): n is number => typeof n==='number' && Number.isSafeInteger(n) && n>=0 && n<=100_000;
const finite = (n:unknown): n is number => typeof n==='number' && Number.isFinite(n);
function local(ms:number) { return new Date(ms+8*3600_000).toISOString(); }
function stamp(s:unknown): number {
  return typeof s==='string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(s) ? Date.parse(s) : NaN;
}
function continuous(ms:number) {
  const t=local(ms).slice(11,23);
  return (t>='09:30:00.000' && t<='11:30:00.000') || (t>='13:00:00.000' && t<'14:57:00.000');
}
function session(m:Market|undefined,now:number):string {
  if(!finite(now)) return '暂不能判断';
  const c=m?.calendar,day=local(now).slice(0,10).replaceAll('-','');
  if(c?.status!=='ok' || c.date!==day || typeof c.isOpen!=='boolean') return '暂不能判断';
  if(!c.isOpen) return '非盘中时段';
  if(c.session!==day) return '暂不能判断';
  const t=local(now).slice(11,23);
  if(t>'11:30:00.000' && t<'13:00:00.000') return '午间暂停';
  if(t>='15:00:00.000' || t<'09:15:00.000') return '非盘中时段';
  return continuous(now) ? '' : '非连续交易时段';
}
/** Earliest expiry/session boundary, with a bounded clock-drift recheck. No I/O. */
export function nextEvidenceCheck(m:Market|undefined,now:number):number {
  const day=local(now).slice(0,10);
  const candidates=[now+15_000,Date.parse(`${day}T00:00:00+08:00`)+86400_000,
    ...['09:15:00.000','09:30:00.000','11:30:00.001','13:00:00.000','14:57:00.000','15:00:00.000'].map(t=>Date.parse(`${day}T${t}+08:00`)),
    ...[m?.intraday?.asOf,m?.intraday?.checkedAt,...(m?.components??[]).map(p=>p.quoteVerification?.minTime)].map(s=>stamp(s)+MAX_AGE+1)];
  return Math.min(...candidates.filter(t=>Number.isFinite(t)&&t>now));
}
function range(a:unknown,b:unknown,now:number) {
  const min=stamp(a),max=stamp(b);
  return Number.isFinite(min) && Number.isFinite(max) && min<=max && max<=now && now-min<=MAX_AGE &&
    max-min<=MAX_AGE && local(min).slice(0,10)===local(now).slice(0,10) && continuous(min) && continuous(max);
}
/** Descriptive breadth/index rule only; pools never authorize this result. */
export function intradayView(m:Market|undefined,now:number,stale=false):{label:string;metrics:IntradayEvidence['metrics'];asOf:string|null;latestAsOf:string|null} {
  const empty={label:'暂不能判断',metrics:null,asOf:null,latestAsOf:null};
  if(stale) return empty;
  const phase=session(m,now);if(phase) return {...empty,label:phase};
  const e=m?.intraday,r=e?.metrics,checked=stamp(e?.checkedAt);
  if(!e || e.version!=='intraday-breadth-index-v1' || e.state!=='ok' || !Array.isArray(e.reasons) || e.reasons.length ||
    e.tradeDate!==local(now).slice(0,10) || !r || !Number.isFinite(checked) || checked>now || now-checked>MAX_AGE ||
    !range(e.asOf,e.latestAsOf,now) || stamp(e.latestAsOf)>checked ||
    ![r.up,r.down,r.flat,r.noTrade,r.total,r.indexUp,r.indexDown,r.indexFlat].every(count) ||
    r.total<=0 || r.up+r.down+r.flat+r.noTrade!==r.total || r.up+r.down===0 ||
    r.indexUp+r.indexDown+r.indexFlat!==3 || !finite(r.breadthRatio) || Math.abs(r.breadthRatio-r.up/(r.up+r.down))>1e-10) return empty;
  const label=r.breadthRatio>.5 && r.indexUp>=2 ? '偏强' : r.breadthRatio<.5 && r.indexDown>=2 ? '偏弱' : '信号混合';
  if(label!==e.label) return empty;
  return {label,metrics:r,asOf:e.asOf,latestAsOf:e.latestAsOf};
}
export function poolQuoteView(p:Component|undefined,m:Market|undefined,now:number,stale=false) {
  const empty={label:'报价待核验',verified:0,expected:count(p?.total)?p.total:null,minTime:null as string|null,maxTime:null as string|null};
  const q=p?.quoteVerification;
  if(stale || session(m,now) || !q || !p || !['ok','partial'].includes(p.status??'') || p.stale===true ||
    p.dataMode!=='session_date_verified' || p.asOf!==m?.calendar?.session || !count(p.total) ||
    !count(q.expected) || q.expected!==p.total || !count(q.verified) || q.verified<=0 || q.verified>q.expected ||
    !['verified','partial'].includes(q.state) || q.state==='verified' && (q.verified!==q.expected || p.coverage?.complete!==true || p.status!=='ok' ||
      p.rows?.length!==q.expected || p.coverage?.expected!==q.expected || p.coverage?.received!==q.expected) ||
    !Array.isArray(p.rows) || new Set(p.rows.map(r=>r.code)).size!==p.rows.length ||
    p.rows.filter(r=>r.quoteStatus==='verified').length!==q.verified) return empty;
  const times=p.rows.filter(r=>r.quoteStatus==='verified').map(r=>stamp(r.quoteAsOf));
  if(times.some(t=>!Number.isFinite(t) || t>now) || Math.min(...times)!==stamp(q.minTime) || Math.max(...times)!==stamp(q.maxTime)) return empty;
  const valid=range(q.minTime,q.maxTime,now);
  return {label:valid?(q.state==='verified'?'报价已核验':'报价部分核验'):'报价已过期',verified:q.verified,expected:q.expected,minTime:q.minTime,maxTime:q.maxTime};
}
