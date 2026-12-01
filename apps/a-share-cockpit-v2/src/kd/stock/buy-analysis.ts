import { detailRequests, read, type Envelope, type Row } from '../model';
import { evaluateStock, type EvaluationInput } from './evaluation';
import { readResearch } from './readResearch';
import { derivePriceMetrics, meanWindow, sumFlowWindow } from './metrics';
import { researchIdentity } from './identity';
import type { ContextPayload, EventsPayload, FlowPayload, MarketResearchPayload, PricesPayload, ResearchResult } from './types';

export type BuyStatus = '条件满足' | '等待触发' | '不符合' | '数据不足';
export const buyDataLabels:Record<string,string>={prices:'价格数据',flow:'资金数据',context:'行业背景',events:'公告',market:'收盘情绪',quote:'行情'};
export interface SwingReference { stop:number; stopDate:string; target:number; targetDate:string; cap:number; net:boolean; reference:number; referenceDate:string }
const positive=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>0;
const date=(s:unknown):s is string=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const timestamp=(s:unknown):s is string=>typeof s==='string'&&Number.isFinite(Date.parse(s));
const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
export interface ResearchReport {
 status:'研究报告已生成'|'研究报告部分生成'|'无可用研究数据';
 price:{date:string;close:number;ma5:number|null;ma25:number|null;trend:string;summary:string}|null;
 volume:{date:string;currentHands:number;previous5MeanHands:number;ratio:number;description:string}|null;
 flows:{date:string;label:string;methodology:string;latest:number;sum5:number|null;sum20:number|null;summary:string}[];
 gaps:string[];
}
/** Independent completed-day facts, not permission and not an intraday forecast. */
function researchReport(input:EvaluationInput, validPrices:boolean, atMs:number):ResearchReport {
 const report:ResearchReport={status:'无可用研究数据',price:null,volume:null,flows:[],gaps:[]};
 const p=input.prices, bars=p?.data?.bars;
 if(validPrices&&bars&&p?.provenance){
  const last=bars.at(-1)!,m=derivePriceMetrics({bars,provenance:p.provenance},{completedThrough:last.date});
  const trend=m.ma5===null||m.ma25===null?'均线样本不足':last.close!>=m.ma5&&m.ma5>m.ma25?'日线偏强':last.close!<m.ma5&&m.ma5<m.ma25?'日线偏弱':'日线分化';
  const explanation=trend==='日线偏强'?'收盘不低于MA5，MA5高于MA25；仅描述已完成日线，不等于买点。':trend==='日线偏弱'?'收盘低于MA5，MA5低于MA25；留意继续走弱风险，不据此推断次日涨跌。':trend==='日线分化'?'收盘与短中期均线方向未一致，等待结构确认。':'尚不足以比较短中期均线。';
  report.price={date:last.date,close:last.close!,ma5:m.ma5,ma25:m.ma25,trend,summary:explanation};
  const previous5=meanWindow(bars.slice(0,-1).map(b=>finite(b.volumeHands)&&b.volumeHands>=0?b.volumeHands:null),5);
  if(finite(last.volumeHands)&&last.volumeHands>=0&&previous5!==null&&previous5>0&&finite(m.volumeToPrevious5Mean))report.volume={date:last.date,currentHands:last.volumeHands,previous5MeanHands:previous5,ratio:m.volumeToPrevious5Mean,description:m.volumeToPrevious5Mean>1?'较前五日均量放大':m.volumeToPrevious5Mean<1?'较前五日均量缩小':'与前五日均量持平'};
  else report.gaps.push('量能：完成日成交量或此前五日均量不足，不能计算量能变化。');
 }else report.gaps.push('价格：同股身份、完整日线或完成日时效未通过核验，暂不形成趋势判断。');
 const fl=input.flow,shanghai=Number.isFinite(atMs)?new Date(atMs+8*3600000).toISOString():'';
 const identityOK=p?.code===input.code&&p.data?.stockIdentityVerified===true||researchIdentity(input.code,input.context,{stale:input.retained?.context})==='stock';
 if(Number.isFinite(atMs)&&identityOK&&fl?.code===input.code&&['ok','partial'].includes(fl.state)&&fl.verification!=='conflict'&&!input.retained?.flow){
  for(const series of fl.data?.series??[]){
   const sp=series.provenance,row=series.rows.at(-1);
   if(!row||sp.dataset!=='flow'||sp.frequency!=='daily'||sp.unit!=='CNY'||sp.adjustment!=='none'||sp.methodologyVersion!==series.methodologyVersion||!series.methodologyVersion.trim()||
    !['latest_close','historical'].includes(sp.dataMode)||sp.stale!==false||sp.timestampPrecision!=='trade_date'||!date(sp.tradeDate)||sp.asOf!==row.date||sp.tradeDate!==row.date||
    sp.tradeDate>shanghai.slice(0,10)||(sp.tradeDate===shanghai.slice(0,10)&&shanghai.slice(11,16)<'15:00')||
    !timestamp(sp.fetchedAt)||Date.parse(sp.fetchedAt)>atMs||Date.parse(sp.asOf)>Date.parse(sp.fetchedAt)||!series.rows.every((r,i)=>date(r.date)&&(!i||r.date>series.rows[i-1].date)))continue;
   const field=finite(row.mainNetYuan)?'mainNetYuan':'netYuan';
   if(!finite(row[field])||field==='netYuan'&&!row.netDefinition?.trim())continue;
   const latest=row[field]!,label=field==='mainNetYuan'?'主力净额':'分类净额（非主力净额）';
   const sum5=sumFlowWindow(series,5,{field}),sum20=sumFlowWindow(series,20,{field});
   const summary=`${label}${latest>0?'净流入':latest<0?'净流出':'持平'}${sum5!==null?`；近5日累计${sum5>0?'净流入':sum5<0?'净流出':'持平'}`:'；近5日覆盖不足'}。资金方向是历史事实，不单独证明后续上涨。`;
   report.flows.push({date:row.date,label,methodology:series.methodologyVersion,latest,sum5,sum20,summary});
  }
 }
 if(!report.flows.length)report.gaps.push('资金：未取得本股可核验的日频净额；不以其他口径、未知值或零补齐。');
 report.status=report.price&&report.volume&&report.flows.length?'研究报告已生成':report.price||report.flows.length?'研究报告部分生成':'无可用研究数据';
 return report;
}

/** Observation only: never manufactures ConfirmedRule or ResearchPlan. */
export function analyzeBuy(input:EvaluationInput, costPerShare?:number) {
 const evaluation=evaluateStock(input), missing:string[]=[], counterevidence=[...evaluation.risks];
 const p=input.prices, provenance=p?.provenance, bars=p?.data?.bars;
 const at=input.evaluatedAt, atMs=timestamp(at)?Date.parse(at):NaN;
 const shanghai=Number.isFinite(atMs)?new Date(atMs+8*3600000).toISOString():'';
 const day=provenance?.tradeDate;
 const valid=!!p&&p.code===input.code&&['ok','partial'].includes(p.state)&&p.verification!=='conflict'&&!input.retained?.prices&&p.data?.stockIdentityVerified===true&&
  !!provenance&&provenance.complete===true&&provenance.expected===bars?.length&&provenance.received===bars?.length&&provenance.dataset==='prices'&&provenance.frequency==='daily'&&provenance.dataMode==='latest_close'&&provenance.stale===false&&provenance.unit==='CNY'&&
  ['none','qfq'].includes(provenance.adjustment??'')&&provenance.timestampPrecision!=='unknown'&&date(day)&&timestamp(provenance.asOf)&&provenance.asOf.slice(0,10)===day&&timestamp(provenance.fetchedAt)&&
  Date.parse(provenance.asOf)<=Date.parse(provenance.fetchedAt)&&Date.parse(provenance.fetchedAt)<=atMs&&day<=shanghai.slice(0,10)&&(day!==shanghai.slice(0,10)||shanghai.slice(11,16)>='15:00')&&
  Array.isArray(bars)&&bars.length>=5&&bars.at(-1)?.date===day&&bars.every((b,i)=>date(b.date)&&(!i||b.date>bars[i-1].date)&&b.date<=day&&
   [b.open,b.high,b.low,b.close].every(positive)&&b.low!<=Math.min(b.open!,b.close!)&&b.high!>=Math.max(b.open!,b.close!)&&b.low!<=b.high!);
 let structure:SwingReference|null=null;
 if(p?.state==='partial')missing.push('辅助价格核验覆盖不足；仅在主日线完整且身份、时效已核验时保留单源结构观察，不视为独立交叉确认。');
 if(!valid) missing.push('日线缺失、未完成、身份 / 时效 / 日期 / OHLC未核验；不提供价格条件。');
 else {
  const lows=bars.flatMap((b,i)=>i>=2&&i<bars.length-2&&[i-2,i-1,i+1,i+2].every(j=>b.low!<bars[j].low!)?[{...b,i}]:[]);
  const highs=bars.flatMap((b,i)=>i>=2&&i<bars.length-2&&[i-2,i-1,i+1,i+2].every(j=>b.high!>bars[j].high!)?[{...b,i}]:[]);
  const defense=lows.filter(b=>bars.slice(b.i+1).every(later=>later.low!>b.low!)).at(-1);
  const reference=bars.at(-1)!.close!;
  const supply=highs.filter(b=>b.high!>reference&&bars.slice(b.i+1).every(later=>later.high!<b.high!)).sort((a,b)=>a.high!-b.high!)[0];
  if(!defense||!supply) missing.push('缺少已完成右侧两柱确认、未破防守低点或第一未突破日线供给；不以均线或区间极值补造。');
  else {
   const stop=defense.low!,target=supply.high!,net=positive(costPerShare);
   const cap=Math.floor(((target+2*stop-3*(net?costPerShare:0))/3+1e-10)*100)/100;
   structure={stop,stopDate:defense.date,target,targetDate:supply.date,cap,net,reference,referenceDate:day!};
   if(!(stop<reference&&reference<=cap&&cap<target)) counterevidence.push('当前完成日参考价不满足 S < E ≤ 上限 < T；第一供给前不足2R，不追价。');
   if(!net) missing.push('费用 / 滑点未提供：仅展示毛2R观察上限，不能作为净2R可执行价格。');
  }
 }
 // Quote is never silently substituted for a daily reference, especially across dates.
 const q=input.quote?.data?.[input.code],qt=q?.time;
 const quoteClock=typeof qt==='string'&&/^\d{14}$/.test(qt)?`${qt.slice(0,4)}-${qt.slice(4,6)}-${qt.slice(6,8)}T${qt.slice(8,10)}:${qt.slice(10,12)}:${qt.slice(12,14)}+08:00`:null;
 const crossDate=!!day&&timestamp(quoteClock)&&quoteClock.slice(0,10)>day;
 const quoteValid=!!q&&q.symbol===input.code&&positive(q.price)&&Number.isFinite(atMs)&&timestamp(quoteClock)&&date(quoteClock.slice(0,10))&&Date.parse(quoteClock)<=atMs&&(!day||quoteClock.slice(0,10)>=day)&&input.quote?.meta?.status==='ok'&&timestamp(input.quote.meta.asOf)&&Date.parse(input.quote.meta.asOf)<=atMs&&input.quote.meta.asOf.slice(0,10)===quoteClock.slice(0,10)&&['live','intraday_snapshot','latest_close'].includes(input.quote.meta.dataMode??'')&&!input.retained?.quote;
 const currentQuote=quoteValid?{price:q.price as number,asOf:quoteClock!,date:quoteClock!.slice(0,10),mode:input.quote!.meta!.dataMode!}:null;
 if(input.quote && !quoteValid) {
  missing.push('本次行情身份、时间、日期或状态未通过核验；不能确认当前入场。已核验完成日研究独立保留，不跨日拼接价格。');
 }
 if(crossDate) missing.push('行情晚于最新完成日：保留已完成日结构参考，不把今日行情替入昨日参考价；当前入场须另核同周期承接。');
 for(const d of evaluation.dimensions.filter(d=>d.verdict==='pending')) missing.push(`${d.label}：${d.missing[0]??d.reason}`);
 counterevidence.push(...evaluation.dimensions.filter(d=>d.verdict==='failed').map(d=>`${d.label}：${d.reason}`));
 let status:BuyStatus=evaluation.counts.failed?'不符合':!structure||crossDate||!!input.quote&&!quoteValid?'数据不足':counterevidence.some(s=>s.includes('不足2R'))?'不符合':'等待触发';
 // Existing API has no verified current-window rule adapter; historical structure is never permission.
 if(status==='等待触发') missing.unshift('当前确认窗口订单流、版本化买点、T+1及单笔 / 组合风险预算待核验；当前接口不能输出“条件满足”。');
 const reasons=structure?[`日线摆动结构参考，非已确认缠论买点。防守 ${structure.stopDate}，第一供给 ${structure.targetDate}。`,...evaluation.observations]:evaluation.observations;
 return {code:input.code,evaluatedAt:at??'未核验',status,structure,currentQuote,report:researchReport(input,valid,atMs),evaluation,reasons,counterevidence,missing:[...new Set(missing)],
  invalidation:structure?`跌破日线防守 ${structure.stop.toFixed(2)}、第一供给被突破或证据失效，当前版本作废；重新分析，不因降价恢复许可。`:'未形成有效结构版本；数据补齐后重新分析。',
  sources:['prices','flow','context','events','market'].map((key):{part:string;asOf:string;mode:string;state:string}=>{const r=input[key as 'prices'] as ResearchResult<unknown>|undefined;return {part:key,asOf:r?.provenance?.asOf??'未核验',mode:r?.provenance?.dataMode??'unverified',state:r?.state??'unavailable'};}).concat([{part:'quote',asOf:input.quote?.meta?.asOf??'未核验',mode:input.quote?.meta?.dataMode??'unverified',state:input.quote?.meta?.status??'unavailable'}]),tradingPermission:false as const};
}
export type BuyAnalysis=ReturnType<typeof analyzeBuy>;

/** GET-only snapshot. Rejected inputs are not replaced with previously retained data. */
export async function loadBuyInputs(code:string, signal:AbortSignal):Promise<{input:EvaluationInput;errors:string[]}> {
 const path=(part:string)=>`/api/research?code=${encodeURIComponent(code)}&part=${part}`;
 const tasks=[readResearch<PricesPayload>(path('prices'),signal),readResearch<FlowPayload>(path('flow'),signal),readResearch<ContextPayload>(path('context'),signal),readResearch<EventsPayload>(path('events'),signal),readResearch<MarketResearchPayload>('/api/research-market?days=3',signal),read<Envelope<Record<string,Row>>>(detailRequests(code).quote,false,signal)] as const;
 const results=await Promise.allSettled(tasks);
 const input:EvaluationInput={code};const errors:string[]=[];
 const keys=['prices','flow','context','events','market','quote'] as const;
 results.forEach((r,i)=>{if(r.status==='fulfilled')Object.assign(input,{[keys[i]]:r.value});else errors.push(`${buyDataLabels[keys[i]]}：本次读取失败`);});
 return {input,errors};
}

/** Sequence guard remains effective even when a transport ignores AbortSignal. */
export class BuyAnalysisRequest {
 private sequence=0; private controller:AbortController|null=null;
 cancel(){this.sequence++;this.controller?.abort();this.controller=null;}
 async run(code:string,load=loadBuyInputs,now=()=>new Date().toISOString()) {
  if(this.controller)return null;
  const sequence=++this.sequence,controller=new AbortController();this.controller=controller;
  try {const snapshot=await load(code,controller.signal);if(sequence!==this.sequence||controller.signal.aborted)return null;
   const result=analyzeBuy({...snapshot.input,code,evaluatedAt:now()});
   if(snapshot.errors.length){result.missing.unshift(...snapshot.errors);if(result.status!=='不符合')result.status='数据不足';}
   return result;
  }finally{if(sequence===this.sequence)this.controller=null;}
 }
}
