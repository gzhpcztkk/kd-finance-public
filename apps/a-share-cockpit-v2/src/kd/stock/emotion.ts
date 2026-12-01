/** Research hypothesis only. 50% is majority, not trading permission. */
import type { EmotionDay, MarketResearchPayload, ResearchResult, T1Premium } from './types';
export const EMOTION_VERSION = 'emotion-diagnostic-v1';
export interface Day { date: string; breadth: number; seal: number; limitDown: number; height: number; coreReturn: number }
export function classifyCycle(days: Day[]): string {
  if (days.length !== 3) return '证据不足';
  const [a,b,c] = days;
  if (days.some(d => [d.breadth,d.seal,d.limitDown,d.height,d.coreReturn].some(v => !Number.isFinite(v)))) return '证据不足';
  const retreat = (x: Day, y: Day) => y.breadth < .5 && y.breadth < x.breadth && y.seal < x.seal && y.limitDown > x.limitDown && y.coreReturn < 0;
  if (retreat(b,c)) return '退潮';
  if (retreat(a,b) && c.breadth > b.breadth && c.seal > b.seal && c.limitDown <= b.limitDown && c.coreReturn > 0) return '修复';
  if (c.breadth > .5 && c.breadth >= b.breadth && c.seal >= b.seal && c.height >= b.height && c.coreReturn > 0) return '上升';
  if (c.breadth > .5 && (c.seal < b.seal || c.height < b.height || c.coreReturn < 0)) return '分歧';
  return '证据不足';
}

export const EMOTION_UNIVERSE = 'cn-a-non-st-daily-membership-v1';
export const emotionGapLabels: Record<string,string> = {
  ST_MEMBERSHIP_UNAVAILABLE:'当日 ST 成员范围未核验', SUSPENSION_UNAVAILABLE:'停牌清单未核验',
  DAILY_COVERAGE_INCOMPLETE:'日线覆盖不完整', NO_TRADE_UNRESOLVED:'无成交但停牌状态未确认',
  BREADTH_ZERO_DENOMINATOR:'上涨占比分母为零', ACTUAL_LIMITS_INCOMPLETE:'逐股实际涨跌停价不完整',
  SEAL_ZERO_DENOMINATOR:'封板率分母为零', LADDER_UNAVAILABLE:'连板梯队不可用',
  UP_POOL_CONFLICT:'收盘涨停集合与供应商 U 池冲突', DOWN_POOL_CONFLICT:'收盘跌停集合与供应商 D 池冲突',
  PRIOR_BASKET_UNAVAILABLE:'前一交易日预选篮子未核验', SELECTED_RETURN_MISSING:'已选篮子成员缺收益，整体收益不可用',
  RETURN_PRICE_CONFLICT:'供应商涨跌幅与未复权收盘/前收盘价冲突，相关收益不可用',
};
const record = (v: unknown): v is Record<string,unknown> => !!v && typeof v==='object' && !Array.isArray(v);
const finite = (v: unknown): v is number => typeof v==='number' && Number.isFinite(v);
const count = (v: unknown): v is number => finite(v) && Number.isSafeInteger(v) && v>=0 && v<=100000;
const date = (v: unknown): v is string => typeof v==='string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0,10)===v;
const countKeys=['total','covered','up','down','flat','suspended','noTrade','missing'] as const;
function counts(v: unknown) {
  if(!record(v) || !countKeys.every(k=>count(v[k]))) return false;
  const r=v as unknown as import('./types').MarketCounts;
  return r.total>0 && r.covered+r.missing===r.total && r.up+r.down+r.flat+r.suspended+r.noTrade===r.covered;
}
/** Validate optional historical observations without requiring them in older payloads. */
export function validT1Premium(v:unknown,day:EmotionDay):v is T1Premium {
  const keys=['version','basketDate','observationDate','adjustment','sampleCount','missingCount','openMean','closeMean','samples'];
  if(!record(v)||Object.keys(v).length!==keys.length||!keys.every(k=>Object.hasOwn(v,k))||
    v.version!=='prior-fixed-basket-t1-v1'||v.adjustment!=='none'||v.basketDate!==day.basketDate||v.observationDate!==day.date||
    !count(v.sampleCount)||v.sampleCount!==day.basket.length||v.sampleCount>5||!count(v.missingCount)||
    !Array.isArray(v.samples)||v.samples.length!==v.sampleCount) return false;
  const samples=v.samples;
  if(!samples.every((s,i)=>record(s)&&Object.keys(s).length===4&&['code','height','openReturn','closeReturn'].every(k=>Object.hasOwn(s,k))&&
    s.code===day.basket[i].code&&s.height===day.basket[i].height&&s.closeReturn===day.basket[i].return&&
    [s.openReturn,s.closeReturn].every(n=>n===null||finite(n)&&n>-1))) return false;
  if(v.missingCount!==samples.filter(s=>s.openReturn===null||s.closeReturn===null).length||v.closeMean!==day.coreReturn) return false;
  for(const [field,mean] of [['openReturn','openMean'],['closeReturn','closeMean']] as const){
    if(!samples.length||samples.some(s=>s[field]===null)) {if(v[mean]!==null)return false;}
    else if(!finite(v[mean])||Math.abs(v[mean]-samples.reduce((sum,s)=>sum+(s[field] as number),0)/samples.length)>1e-10)return false;
  }
  return true;
}
/** Browser defense-in-depth; full source identity validation is server-owned. */
export function validEmotionPayload(v: unknown): v is MarketResearchPayload {
  if(!record(v) || v.universeId!==EMOTION_UNIVERSE || !date(v.priorDate) || !Array.isArray(v.expectedDates) || v.expectedDates.length!==3 || !v.expectedDates.every(date) ||
    [v.priorDate,...v.expectedDates].some((d,i,arr)=>i>0 && d<=arr[i-1]) || !Array.isArray(v.days) || !v.days.length || v.days.length>3) return false;
  const expected=v.expectedDates as string[];
  return v.days.every((d,i,days)=>{
    if(!record(d) || !date(d.date) || !expected.includes(d.date) || i>0 && d.date<=days[i-1].date || d.universeId!==v.universeId || !counts(d) || !counts(d.allA) ||
      !Array.isArray(d.gaps) || d.gaps.length>Object.keys(emotionGapLabels).length || !d.gaps.every(g=>typeof g==='string' && Object.hasOwn(emotionGapLabels,g)) || typeof d.complete!=='boolean' || d.complete!==(d.gaps.length===0) ||
      !['breadth','seal','coreReturn','height','limitUp','failedClose','limitDown','supplierU','supplierD','supplierZ'].every(k=>d[k]===null || finite(d[k])) ||
      !Array.isArray(d.basket) || d.basket.length>5) return false;
    const r=d as unknown as import('./types').EmotionDay;
    if(!Array.isArray(r.upVerified) || r.upVerified.length>6000 ||
      !r.upVerified.every((u,j)=>record(u) && Object.keys(u).length===2 && typeof u.code==='string' && /^(sh6\d{5}|sz[03]\d{5})$/.test(u.code) &&
        count(u.height) && u.height>=1 && u.height<=3 && (!j || u.code>r.upVerified[j-1].code) &&
        (r.height===null || u.height<=r.height) && (!Array.isArray(r.ladder) || r.ladder.some(l=>record(l) && l.code===u.code && l.height===u.height))) ||
      r.upVerified.length && (!count(r.supplierU) || !count(r.limitUp) || r.supplierU!+r.upVerified.length>r.limitUp!) ||
      r.complete && (!count(r.supplierU) || r.supplierU!+r.upVerified.length!==r.limitUp)) return false;
    if(!Array.isArray(r.downVerifiedCodes) || r.downVerifiedCodes.length>6000 ||
      !r.downVerifiedCodes.every((c,i)=>typeof c==='string' && /^(sh6\d{5}|sz[03]\d{5})$/.test(c) && (!i || c>r.downVerifiedCodes[i-1])) ||
      r.downVerifiedCodes.length && (!count(r.supplierD) || !count(r.limitDown) || r.supplierD!+r.downVerifiedCodes.length>r.limitDown!) ||
      r.complete && (!count(r.supplierD) || r.supplierD!+r.downVerifiedCodes.length!==r.limitDown)) return false;
    const verifiedDown = new Set(r.downVerifiedCodes);
    if(r.upVerified.some(u=>verifiedDown.has(u.code)) ||
      Array.isArray(r.ladder) && r.ladder.some(l=>record(l) && typeof l.code==='string' && verifiedDown.has(l.code))) return false;
    if(r.breadth!==null && Math.abs(r.breadth-r.up/(r.up+r.down))>1e-10 || r.seal!==null && (r.limitUp===null || r.failedClose===null || !Number.isFinite(r.limitUp/(r.limitUp+r.failedClose)) || Math.abs(r.seal-r.limitUp/(r.limitUp+r.failedClose))>1e-10)) return false;
    if(r.basketDate!==null && r.basketDate!==[v.priorDate,...expected][expected.indexOf(r.date)] || new Set(r.basket.map(b=>b?.code)).size!==r.basket.length) return false;
    if(!r.basket.every((b,j)=>record(b) && typeof b.code==='string' && /^(sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})$/.test(b.code) && count(b.height) && b.height>=1 && b.height<=100 && (b.return===null || finite(b.return)) && (j===0 || r.basket[j-1].height>b.height || r.basket[j-1].height===b.height && r.basket[j-1].code<b.code))) return false;
    if(r.coreReturn!==null && (!r.basket.length || r.basketDate===null || r.basket.some(b=>b.return===null) || Math.abs(r.coreReturn-r.basket.reduce((s,b)=>s+(b.return ?? 0),0)/r.basket.length)>1e-10)) return false;
    if(Object.hasOwn(r,'t1Premium')&&!validT1Premium(r.t1Premium,r)) return false;
    return !r.complete || !r.missing && !r.noTrade && ['breadth','seal','coreReturn','height','limitUp','failedClose','limitDown'].every(k=>finite(d[k]));
  });
}
export function diagnoseEmotion(result?: ResearchResult<MarketResearchPayload>) {
  const supporting:string[]=[],refuting:string[]=[],gaps:string[]=[];
  const payload=result?.data;
  if(!payload || !validEmotionPayload(payload)) gaps.push('三日输入缺失或未通过校验，周期能力尚未完成。');
  if(result?.state==='conflict' || result?.verification==='conflict') gaps.push('来源冲突未解决。');
  if(!result?.provenance || !['latest_close','historical'].includes(result.provenance.dataMode)) gaps.push('仅允许已完成交易日；盘中事实不参与周期。');
  if(result?.provenance?.stale) gaps.push('历史快照不是最近完成交易日。');
  const p=result?.provenance, latest=payload?.expectedDates.at(-1);
  const verifiedCurrent = result?.ok===true && result.schemaVersion===1 && result.code===null && result.state==='ok' &&
    ['single_origin','independent_match'].includes(result.verification) && p?.complete===true && p.stale===false && p.dataMode==='latest_close' &&
    p.dataset==='market' && p.frequency==='daily' && p.timestampPrecision==='trade_date' && p.universeId===EMOTION_UNIVERSE &&
    p.unit==='ratio' && p.adjustment==='none' && p.methodologyVersion==='non-st-actual-limits-prior-basket-v3' &&
    p.expected===3 && p.received===3 && date(p.tradeDate) && p.tradeDate===latest && p.asOf===p.tradeDate &&
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(p.fetchedAt) &&
    Number.isFinite(Date.parse(p.fetchedAt)) && p.tradeDate<=p.fetchedAt.slice(0,10);
  if(!verifiedCurrent) gaps.push('来源口径、完整覆盖或最近完成交易日未明确核验；保留事实，不授予周期结论。');
  if(payload && validEmotionPayload(payload)) {
    if(payload.days.length!==3 || !payload.days.every((d,i)=>d.date===payload.expectedDates[i])) gaps.push('连续三个完成交易日覆盖不足。');
    payload.days.forEach(d=>{if(!d.complete) gaps.push(`${d.date}：${d.gaps.map(g=>emotionGapLabels[g]).join('；') || '覆盖不完整'}`);});
    const c=payload.days.at(-1)!,b=payload.days.at(-2);
    if(!c.gaps.includes('ST_MEMBERSHIP_UNAVAILABLE')) {
      if(c.breadth!==null) (c.breadth>.5?supporting:refuting).push(`${c.date} 上涨占比 ${(c.breadth*100).toFixed(1)}%（${c.up}/${c.up+c.down}）${c.breadth>.5?'，上涨占多数':'，上涨未过半'}。`);
      if(b && c.seal!==null && b.seal!==null) (c.seal>=b.seal?supporting:refuting).push(`封板率 ${(b.seal*100).toFixed(1)}% → ${(c.seal*100).toFixed(1)}%。`);
      if(b && c.limitDown!==null && b.limitDown!==null) (c.limitDown<=b.limitDown?supporting:refuting).push(`跌停数 ${b.limitDown} → ${c.limitDown}。`);
      if(b && c.height!==null && b.height!==null) (c.height>=b.height?supporting:refuting).push(`最高连板 ${b.height} → ${c.height}。`);
    }
    if(c.coreReturn!==null) (c.coreReturn>0?supporting:refuting).push(`前日固定 ${c.basket.length} 只篮子等权收益 ${(c.coreReturn*100).toFixed(2)}%。`);
  }
  // Generic uncertainty remains explicitly distinct from a contrary data fact.
  if(!refuting.length) refuting.push('未发现上述指标的即时反向变化；这不证明周期延续或交易胜率。');
  return {cycle:gaps.length?'证据不足':classifyCycle(payload!.days as Day[]),supporting,refuting,gaps,version:EMOTION_VERSION};
}
