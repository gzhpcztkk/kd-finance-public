import type {Market} from './model';
import {intradayView} from './intraday';
import {industryCode,industrySnapshotRows} from './sector-ladder';
import {diagnoseEmotion,validEmotionPayload} from './stock/emotion';
import type {MarketResearchPayload,ResearchResult} from './stock/types';

export interface PostureInput {result?:ResearchResult<MarketResearchPayload>;market?:Market;now:number;stale?:boolean;marketStale?:boolean}
const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
const date=(v:unknown):string|null=>{
  if(typeof v!=='string'||!/^\d{4}-?\d{2}-?\d{2}$/.test(v))return null;
  const d=v.replaceAll('-',''),iso=`${d.slice(0,4)}-${d.slice(4,6)}-${d.slice(6,8)}`;
  return Number.isFinite(Date.parse(iso))&&new Date(iso).toISOString().slice(0,10)===iso?iso:null;
};
/** Policy mapping is a versioned research hypothesis, not estimated optimal exposure. */
export function marketPosture({result,market,now,stale=false,marketStale=false}:PostureInput){
  const diagnostic=diagnoseEmotion(result),intraday=intradayView(market,now,marketStale).label;
  const local=finite(now)?new Date(now+8*3600_000).toISOString():'';
  const calendar=market?.calendar,closeDate=date(calendar?.lastCompletedSession);
  const currentCalendar=!marketStale&&calendar?.status==='ok'&&date(calendar.date)===local.slice(0,10)&&typeof calendar.isOpen==='boolean';
  const aligned=currentCalendar&&!!closeDate&&closeDate<=local.slice(0,10)&&(closeDate!==local.slice(0,10)||local.slice(11,16)>='15:00')&&closeDate===result?.provenance?.tradeDate;
  const ready=aligned&&!stale&&!diagnostic.gaps.length;
  const cycle=ready?diagnostic.cycle:'证据不足';
  const active=currentCalendar&&calendar.isOpen&&local.slice(11,16)>='09:15'&&local.slice(11,16)<'15:00';
  const pendingIntraday=ready&&active&&['修复','上升'].includes(cycle)&&intraday!=='偏强';
  const posture=!ready?'等待验证':pendingIntraday?['偏弱','信号混合'].includes(intraday)?'谨慎观察':'等待盘中确认':cycle==='修复'?'试错候选':cycle==='上升'?'进攻候选':cycle==='退潮'?'防守降险':'谨慎观察';
  const ceiling:30|50|70|null=!ready||pendingIntraday?null:cycle==='退潮'?30:cycle==='修复'||cycle==='分歧'?50:cycle==='上升'?70:null;
  const period=calendar?.status==='ok'&&date(calendar.date)===local.slice(0,10)&&((calendar.isOpen===true&&local.slice(11,16)>='15:00')||calendar.isOpen===false)?'收盘评估 / 下一交易日计划':'盘中与最近完成日分栏';
  return {cycle,posture,ceiling,period,intraday,closeDate,assessmentDate:currentCalendar?closeDate:null,diagnostic,ready,
    reason:!ready?'三日完整性、来源或最近完成交易日尚未全部核验。':pendingIntraday?'保留最近完成日周期；今日盘中偏弱、混合或时效未核验，不沿用昨收进攻容量，等待盘中确认。':cycle==='修复'?'退潮后的广度、封板与前日篮子出现修复；仍需下一阶段延续确认。':cycle==='上升'?'完整三日指标满足上升规则；只形成进攻研究候选，不授予个股交易许可。':cycle==='退潮'?'广度、封板与核心收益共振转弱；空仓/降仓，管住手。':cycle==='分歧'?'市场广度与封板、高度或核心表现分化，等待一致确认。':'完整指标方向混合，不强行定性。'};
}
/** Qualitative research outlook, deliberately separate from historical basket returns. */
export function t1Outlook(input:PostureInput){
  const v=marketPosture(input),live=intradayView(input.market,input.now,input.marketStale);
  const gaps=['行业持续性、梯队与核心延续尚未核验。','个股买点位置、结构止损与净 2R 尚未核验。'];
  if(!v.ready)gaps.unshift('完整三日周期、来源时效或最近完成交易日门禁未通过。');
  if(v.posture==='等待盘中确认')gaps.unshift('当前盘中证据未核验，不能沿用昨收推断延续。');
  const judgment=!v.ready||v.posture==='等待盘中确认'?'无法评估':v.cycle==='退潮'?'缺乏优势':['分歧','证据不足'].includes(v.cycle)?'分歧较大':'无法评估';
  return {judgment,
    supporting:v.ready?v.diagnostic.supporting:['暂无通过完整性与时效门槛的支持证据。'],
    refuting:v.ready?[...v.diagnostic.refuting,...(live.label==='偏弱'?['当前已核验盘中偏弱，不支持延续推断。']:[])]:['缺失不是反证，也不是延续证据；暂不作方向推断。'],
    gaps,
    asOf:v.ready?`最近完成日 ${v.closeDate}${live.asOf?`；盘中证据 ${live.asOf}`:'；当前无可用连续交易报价'}`:'行情时效未核验',
    validUntil:v.period==='收盘评估 / 下一交易日计划'?'仅作本次收盘研究；下一交易日开盘必须重验，不跨时段沿用。':'仅限所示证据时点；报价过期、周期更新或结构失效即重验，不跨时段沿用。',
  };
}
export interface SectorWatch {code:string;name:string;changePct:number;netYi:number;date:string}
export function sectorWatches(market:Market|undefined,assessmentDate:string|null,stale=false):SectorWatch[]{
  const source=market?.components.find(c=>c.id==='industry'),asOf=date(source?.asOf);
  if(stale||source?.stale===true||!['ok','partial'].includes(source?.status??'')||!asOf||asOf!==date(assessmentDate)||!['daily_close','historical_daily','latest_close'].includes(source?.dataMode??''))return [];
  const rows=industrySnapshotRows(source),codes=rows.map(r=>r.code);
  return rows.filter(r=>industryCode(r.code)&&codes.filter(c=>c===r.code).length===1&&typeof r.name==='string'&&r.name.trim()&&finite(r.changePct)&&r.changePct>0&&finite(r.netYi)&&r.netYi>0)
    .map(r=>({code:r.code as string,name:r.name as string,changePct:r.changePct as number,netYi:r.netYi as number,date:asOf}))
    .sort((a,b)=>b.netYi-a.netYi||b.changePct-a.changePct||a.code.localeCompare(b.code)).slice(0,3);
}
/** Descriptive historical fixed basket only; incomplete samples are not imputed. */
export function historicalBasket(result?:ResearchResult<MarketResearchPayload>){
  if(!result?.data||!validEmotionPayload(result.data)||result.state==='conflict'||result.verification==='conflict')return null;
  const day=result.data.days.at(-1)!;
  const describe=(observations:(number|null)[])=>{
    const values=observations.filter(finite).sort((a,b)=>a-b),n=values.length;
    return {samples:n,missing:observations.length-n,median:n?(values[Math.floor((n-1)/2)]+values[Math.floor(n/2)])/2:null,downside:n?values[0]:null,positive:values.filter(v=>v>0).length};
  };
  return {date:day.date,selectedDate:day.basketDate,total:day.basket.length,...describe(day.basket.map(b=>b.return)),
    open:day.t1Premium?describe(day.t1Premium.samples.map(b=>b.openReturn)):null};
}
