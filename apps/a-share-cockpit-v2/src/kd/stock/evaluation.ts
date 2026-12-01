import type { Envelope, Row } from '../model';
import { priceMetrics, finite } from './chartgeometry';
import { meanWindow, sumFlowWindow } from './metrics';
import { diagnoseEmotion } from './emotion';
import { researchIdentity } from './identity';
import type { ContextPayload, EventsPayload, FlowPayload, MarketResearchPayload, PricesPayload, Provenance, ResearchResult } from './types';

export type Verdict = 'passed' | 'failed' | 'pending';
export interface Evidence { id: string; value: number | string | null; asOf: string | null; source: string; usable: boolean; displayLabel?: string }
export interface Dimension { id: number; label: string; verdict: Verdict; evidence: Evidence[]; reason: string; missing: string[]; ruleVersion: string }
export const RULE_VERSION = 'openclaw-18d/2026-09-18-v1+2026-09-22-audit-v2';
export type EntryMode = 'first_breakout' | 'n_second_wave' | 'b_repair';
export const modeLabels: Record<EntryMode,string> = {first_breakout:'首次突破',n_second_wave:'突破后回踩 / N字二波',b_repair:'B级修复提前参与'};
/** No browser input or API currently supplies confirmations. A future verified adapter must
 * supply a versioned, stock-scoped replay, not infer these from MA or a title. */
export interface ConfirmedRule {
  code: string; ruleVersion: string; confirmedAt: string; invalidatedAt?: string;
  rulePass: boolean; evidence: Evidence[]; hardFailure?: Evidence; mode?: EntryMode;
  /** Explicit observation bounds for intraday order-flow evidence; never inferred from a daily bar. */
  windowStart?: string; windowEnd?: string;
}
export interface ResearchPlan {
  code: string; version: string; mode: EntryMode; signalCycle: string; holdingCycle: string;
  stopCycle: string; pressureCycle: string; structureAt: string; confirmedAt: string;
  entryAt: string; expiresAt: string; invalidatedAt?: string;
  entry: number | null; stop: number | null; target: number | null; microInvalidation: number | null;
  costPerShare: number | null; structureSource: string; pressureSource: string;
  confirmationSource: string; entrySource: string;
  orderFlow?: Evidence | null; riskBudget?: Evidence | null; tPlusOne?: Evidence | null;
}
export interface EvaluationInput {
  code: string; prices?: ResearchResult<PricesPayload>; flow?: ResearchResult<FlowPayload>;
  context?: ResearchResult<ContextPayload>; events?: ResearchResult<EventsPayload>;
  market?: ResearchResult<MarketResearchPayload>; quote?: Envelope<Record<string,Row>>;
  retained?: Partial<Record<'prices'|'flow'|'context'|'events'|'market'|'quote',boolean>>;
  mode?: EntryMode; checks?: Partial<Record<number,ConfirmedRule>>;
  plan?: ResearchPlan; evaluatedAt?: string;
}
const definitions = [
  ['缠论形态','structure','需同周期分型、笔、线段 / 中枢或明确短线结构及防守依据；均线不替代缠论。'],
  ['缠论买点','chanBuy','需已核验类一买、类二买、三买或回踩确认区与对应周期。'],
  ['背驰/力度','exhaustion','需可比两段回调的价格、量能、力度与当前卖压衰竭证据。'],
  ['趋势位置','position','需启动位置与加速段次核验；20日区间和均线距离不能判定高位第三段。'],
  ['N字结构','modeStructure','需先选择模式：首次突破核首次启动；N字二波核缩量回踩再上攻；B修复按六项专章，不叠加A级三段。'],
  ['2560量价','support2560','需结合当前结构确认 MA25、MAV5、MAV60 的支持关系；仅有均值不等于支持成立。'],
  ['放量硬标准','modeVolume','需模式、信号周期、事前Vref与硬标准原条款；完成日柱倍数不是盘中量比，2倍不是增加200%。'],
  ['地量群','dryCluster','需标定温和放量启动段、连续缩量回调段及结构未破；零成交不是地量群。'],
  ['突破确认','breakout','需模式对应平台与带时间的健康量能 / 承接确认；B修复不强加先创日高。'],
  ['换手健康','turnoverHealth','需核验实际换手、盘中分布及是否一字无量 / 失控爆量；5–10%不是通用硬阈值。'],
  ['成交额','liquidity','需计划规模、可得深度及进出容量核验；成交金额本身不是足够流动性的证明。'],
  ['订单流','orderFlow','需确认窗口内主动买盘、CVD/Delta 或分时回踩承接；日频净额不能代替订单流。'],
  ['龙头地位','frontRow','需全市场 / 同题材梯队、领涨与跟随深度证据；单日相对涨幅不能认定绝对龙头。'],
  ['板块联动','sectorBreadth','需同日板块梯队、扩散及核心同步，行业相对收益只是局部事实。'],
  ['涨停情绪','emotionFit','需完整三日情绪与该入场模式的适配核验，市场共享周期不自动成为个股通过。'],
  ['催化强度','catalyst','需官方正文、事件真实性 / 时效与公司业务映射及风险核验；公告标题不等于已验证催化。'],
  ['交易计划','planRisk','需结构S、第一有效供给T、确认后可得E、费用/滑点与风险预算，不能从日高低反推。'],
  ['风险纪律','riskDiscipline','需T+1可退出路径、隔夜跳空 / 跌停压力、重大事件和组合风险预算；结构破坏不补仓。'],
] as const;

export function verdict(allPresent: boolean, hardFailure: boolean, rulePass: boolean): Verdict {
  return hardFailure ? 'failed' : !allPresent ? 'pending' : rulePass ? 'passed' : 'failed';
}
export function executablePlan(entry: number|null, stop: number|null, target: number|null, confirmed: boolean): boolean {
  return confirmed && finite(entry) && finite(stop) && finite(target) && entry>stop && target>entry && (target-entry)/(entry-stop)>=2;
}
function timestamp(value: unknown): value is string {
  if(typeof value!=='string' || !/^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))?$/.test(value)) return false;
  const date=value.slice(0,10), parsed=new Date(`${date}T00:00:00Z`);
  return Number.isFinite(Date.parse(value)) && Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0,10)===date;
}
function clockTimestamp(value: unknown): value is string {
  return timestamp(value) && value.includes('T');
}
function source(p?: Provenance|null) { return p ? `${p.provider ?? '提供方未核验'} / ${p.channel ?? '通道未核验'} / ${p.methodologyVersion}` : '来源未返回'; }
function usable<T>(r: ResearchResult<T>|undefined, code: string|null, p=r?.provenance, retained=false): boolean {
  return !!r && r.code===code && r.data!==null && ['ok','partial'].includes(r.state) && r.verification!=='conflict' && !retained && !!p &&
    p.stale===false && ['live','intraday_snapshot','latest_close'].includes(p.dataMode) && p.timestampPrecision!=='unknown' && timestamp(p.asOf) && timestamp(p.tradeDate) &&
    p.asOf.slice(0,10)===p.tradeDate && timestamp(p.fetchedAt) && Date.parse(p.asOf)<=Date.parse(p.fetchedAt);
}
function fact(id:string,value:unknown,p:Provenance|null|undefined,allowed:boolean):Evidence {
  const v=finite(value)||typeof value==='string' && value.trim() ? value as number|string : null;
  return {id,value:v,asOf:p?.asOf ?? null,source:source(p),usable:allowed && v!==null};
}
function evidenceValid(e:Evidence, confirmedAt:string) {
  return e.usable && e.value!==null && (typeof e.value==='string'?!!e.value.trim():finite(e.value)) && !!e.source.trim() && timestamp(e.asOf) && Date.parse(e.asOf)<=Date.parse(confirmedAt);
}
function quoteTime(value:unknown):string|null {
  if(typeof value!=='string'||!/^\d{14}$/.test(value)) return null;
  const v=`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6,8)}T${value.slice(8,10)}:${value.slice(10,12)}:${value.slice(12,14)}+08:00`;
  return timestamp(v)?v:null;
}
const fmt=(value:unknown)=>finite(value)?value.toFixed(2):'未提供';
export function auditPlan(plan:ResearchPlan|undefined, code:string, evaluatedAt?:string) {
  const missing:string[]=[];
  if(!plan) return {executable:false,netR:null,missing:['入场模式、信号周期与持有周期未固定。','结构止损 S 与第一有效供给 T 缺少同周期结构来源。','确认时序、确认后可得入场 E 与失效 I 未核验。','费用 / 滑点、T+1退出与风险预算未核验。'],plan:undefined};
  if(plan.code!==code || !plan.version.trim()) missing.push('证券身份 / 计划版本未核验。');
  if(!Object.hasOwn(modeLabels,plan.mode) || !plan.signalCycle.trim() || !plan.holdingCycle.trim() || plan.stopCycle!==plan.holdingCycle || plan.pressureCycle!==plan.holdingCycle) missing.push('模式、信号周期及 S/T 持有结构周期不匹配。');
  if(!plan.structureSource.trim() || !plan.pressureSource.trim() || !finite(plan.stop) || !finite(plan.target)) missing.push('结构止损 S / 第一有效供给 T 缺来源或价格。');
  if(!plan.confirmationSource.trim() || !plan.entrySource.trim() || !finite(plan.entry) || !finite(plan.microInvalidation)) missing.push('确认、可得入场 E 或微观失效 I 缺少证据。');
  const ordered=[plan.structureAt,plan.confirmedAt,plan.entryAt,evaluatedAt,plan.expiresAt];
  if(!ordered.every(clockTimestamp) || !ordered.every((v,i)=>i===0 || Date.parse(v!)>=Date.parse(ordered[i-1]!))) missing.push('结构—确认—可得价—本次核验—到期须有明确时钟且顺序成立。');
  if(plan.invalidatedAt) missing.push('本版本已失效；不能沿用旧确认，须新结构与新版本。');
  if(!finite(plan.costPerShare) || plan.costPerShare<=0) missing.push('费用 / 滑点压力预算未核验。');
  for(const [key,label] of [['orderFlow','当前确认窗口订单流 / 承接'],['riskBudget','单笔、单票与组合风险预算'],['tPlusOne','T+1退出、隔夜跳空 / 跌停压力']] as const) {
    const e=plan[key];
    if(!e || !timestamp(evaluatedAt) || !evidenceValid(e,evaluatedAt) || e.asOf?.slice(0,10)!==evaluatedAt.slice(0,10) || key==='orderFlow' && (!clockTimestamp(e.asOf) || !clockTimestamp(plan.confirmedAt) || !clockTimestamp(plan.entryAt) || Date.parse(e.asOf)<Date.parse(plan.confirmedAt) || Date.parse(e.asOf)>Date.parse(plan.entryAt))) missing.push(`${label}缺少本次可用证据。`);
  }
  const gross=executablePlan(plan.entry,plan.stop,plan.target,!missing.length);
  const netR=finite(plan.entry)&&finite(plan.stop)&&finite(plan.target)&&finite(plan.costPerShare)&&plan.entry>plan.stop&&plan.costPerShare>0 ? (plan.target-plan.entry-plan.costPerShare)/(plan.entry-plan.stop+plan.costPerShare) : null;
  if(!gross || !finite(netR) || netR<2) missing.push('结构与成本压力后的计划不满足净 2R；不是交易许可。');
  return {executable:!missing.length,netR:finite(netR)?netR:null,missing,plan};
}

export function evaluateStock(input:EvaluationInput) {
  const {code,prices,flow,context,events,market,retained={}}=input;
  // Never even display another stock's returned facts in this stock's matrix.
  const pr=prices?.code===code?prices:undefined, fl=flow?.code===code?flow:undefined;
  const co=context?.code===code?context:undefined, ev=events?.code===code?events:undefined;
  const metrics=priceMetrics(pr), bars=pr?.data?.bars ?? [], latest=bars.at(-1);
  const p=pr?.provenance, day=p?.tradeDate;
  const identityOK=pr?.data?.stockIdentityVerified===true || researchIdentity(code,co,{stale:retained.context})==='stock';
  const priceOK=usable(pr,code,p,retained.prices) && identityOK && p?.dataset==='prices' && p.frequency==='daily' && p.dataMode==='latest_close' && p.unit==='CNY' && latest?.date===day;
  const evidence:Evidence[][]=definitions.map(()=>[]);
  const add=(dimensions:number[],e:Evidence)=>dimensions.forEach(id=>evidence[id-1].push(e));
  add([1,2,4,5,6,9],fact('close',latest?.close,p,priceOK));
  add([4,6],fact('ma25',metrics?.ma25,p,priceOK));
  add([6],fact('mav5',metrics?.mav5,p,priceOK)); add([6],fact('mav60',metrics?.mav60,p,priceOK));
  add([7,8,9],fact('completedVolumeHands',latest?.volumeHands,p,priceOK));
  add([7,8,9],fact('prior5MeanHands',meanWindow(bars.slice(0,-1).map(b=>b.volumeHands),5),p,priceOK));
  add([7,8,9],fact('volumeToPrevious5Mean',metrics?.volumeToPrevious5Mean,p,priceOK));
  add([4],fact('distanceMA25Pct',finite(latest?.close)&&finite(metrics?.ma25)&&metrics.ma25>0?(latest.close/metrics.ma25-1)*100:null,p,priceOK));
  add([4],fact('drawdownHigh20Pct',metrics?.drawdownFromHigh20Pct,p,priceOK));
  const low20=bars.length>=20 && bars.slice(-20).every(b=>finite(b.low)&&b.low>0)?Math.min(...bars.slice(-20).map(b=>b.low!)):null;
  add([4],fact('range20Pct',finite(low20)&&finite(metrics?.high20)?(metrics.high20/low20-1)*100:null,p,priceOK));
  add([11],fact('amountYuan',latest?.amountYuan,p,priceOK));
  const q=input.quote?.data[code], qt=quoteTime(q?.time);
  const quoteOK=!!qt && q?.symbol===code && !retained.quote && input.quote?.meta?.status==='ok' && ['live','intraday_snapshot','latest_close'].includes(input.quote?.meta?.dataMode ?? '') && timestamp(input.quote?.meta?.asOf) && input.quote.meta.asOf.slice(0,10)===qt.slice(0,10) && qt.slice(0,10)===day;
  const qfact=(id:string,value:unknown):Evidence=>({id,value:finite(value)&&value>=0?value:null,asOf:qt,source:input.quote?.meta?.sources?.join(' / ')||'原行情来源未核验',usable:quoteOK&&finite(value)&&value>=0});
  add([10],qfact('turnoverPct',q?.turnover));
  add([11],qfact('quoteAmountYuan',finite(q?.amount)?q.amount*10000:null));
  const observations:string[]=[], risks:string[]=[];
  if(latest) observations.push(`${latest.date} 收盘 ${fmt(latest.close)}，MA25 ${fmt(metrics?.ma25)}，距离 ${fmt(evidence[3].find(e=>e.id==='distanceMA25Pct')?.value)}%；${priceOK?'已核验完成日事实':'来源 / 时效未核验，仅展示'}。区间高低与均线不是结构止损。`);
  if(metrics?.volumeToPrevious5Mean!==null && metrics?.volumeToPrevious5Mean!==undefined) observations.push(`完成日柱 V ${fmt(latest?.volumeHands)} 手 / 事前5日均量 ${fmt(meanWindow(bars.slice(0,-1).map(b=>b.volumeHands),5))} 手 = ${fmt(metrics.volumeToPrevious5Mean)} 倍；不是盘中量比，模式硬标准仍待核验。`);
  fl?.data?.series.forEach((series,index)=>{
    const sp=series.provenance, row=series.rows.at(-1), field=finite(row?.mainNetYuan)?'mainNetYuan':'netYuan';
    const flowOK=usable(fl,code,sp,retained.flow) && sp.dataset==='flow' && sp.unit==='CNY' && sp.frequency==='daily' && sp.methodologyVersion===series.methodologyVersion && sp.asOf===row?.date && sp.tradeDate===day;
    const key=`flow${index}:${series.methodologyVersion}`, value=row?.[field];
    const label=field==='mainNetYuan'?'主力净额':'分类净额（非主力净额）';
    const current=fact(`${key}:latest`,value,sp,flowOK);
    current.displayLabel=`资金口径 ${index + 1} · ${label} · 最近完成日（元）`;
    add([3,12],current);
    const totals=[5,20].map(n=>({n,e:fact(`${key}:${n}`,sumFlowWindow(series,n,{field}),sp,flowOK)}));
    totals.forEach(({n,e})=>{e.displayLabel=`资金口径 ${index + 1} · ${label} · ${n}日累计（元）`;add([12],e);});
    if(finite(value)) observations.push(`${row?.date} 资金口径 ${index + 1} ${label}：最近${value<0?'净流出':'净流入'} ${fmt(Math.abs(value)/1e8)}亿元；${totals.map(({n,e})=>`${n}日 ${finite(e.value)?fmt(e.value/1e8)+'亿元':'未提供'}`).join(' / ')}。${current.usable?'':'时效 / 口径未核验，仅展示。'}累计正额不能覆盖最近确认窗口卖压。`);
    if(current.usable&&finite(value)&&value<0) risks.push(`资金口径 ${index + 1} 最近完成日${label}为负；须核当前确认窗口承接，不能借累计正额放行。`);
  });
  const cd=co?.data, cp=co?.provenance, comparison=cd?.comparisonEvidence;
  const contextOK=usable(co,code,cp,retained.context) && comparison?.stockCode===code && comparison?.tradeDate===cd?.comparisonDate && cd?.comparisonDate===day && comparison?.industryCode===cd?.industry?.code;
  const relative=(base:number|null|undefined)=>finite(cd?.stockReturnPct)&&finite(base)?cd.stockReturnPct-base:null;
  const contextFact=(id:string,value:unknown)=>({...fact(id,value,cp,contextOK),asOf:cd?.comparisonDate ?? null,source:`${comparison?.stockProvider ?? '未核验'} / ${comparison?.industryProvider ?? '未核验'} / 同日行业与沪深300`});
  add([13,14],contextFact('relativeIndustryPct',relative(cd?.industryReturnPct)));
  add([13,14],contextFact('relativeIndexPct',relative(cd?.indexReturnPct)));
  if(cd?.comparisonDate) observations.push(`${cd.comparisonDate} 相对${cd.industry?.name ?? '行业'} ${fmt(relative(cd.industryReturnPct))}个百分点，相对沪深300 ${fmt(relative(cd.indexReturnPct))}个百分点；${contextOK?'同日数据可用':'上下文时效 / 来源未全部核验，仅展示'}，不等于龙头或梯队。`);
  const diagnostic=diagnoseEmotion(market);
  const marketOK=!retained.market && !diagnostic.gaps.length && market?.provenance?.tradeDate===(day ?? cd?.comparisonDate);
  add([15,18],fact('emotionCycle',diagnostic.cycle,market?.provenance,marketOK));
  if(marketOK&&diagnostic.cycle==='退潮') risks.push('市场三日诊断为退潮：空仓/降仓，管住手。No forced trade；由KD决定实际操作。');
  add([16],fact('issuerRecordCount',ev?.data?.items.filter(item=>item.code===code&&item.verifiedIssuer).length,ev?.provenance,usable(ev,code,ev?.provenance,retained.events)));
  const plan=auditPlan(input.plan,code,input.evaluatedAt);
  const dimensions:Dimension[]=definitions.map(([label,required,gap],i)=>{
    const id=i+1, check=input.checks?.[id], facts=evidence[i];
    const scoped=check?.code===code && check.ruleVersion===RULE_VERSION && timestamp(check.confirmedAt);
    const invalidated=scoped && timestamp(check.invalidatedAt);
    const failureCutoff=input.evaluatedAt ?? (day?`${day}T23:59:59+08:00`:check?.confirmedAt);
    const hard=scoped && timestamp(failureCutoff) && !!check.hardFailure && evidenceValid(check.hardFailure,failureCutoff);
    const current=scoped && clockTimestamp(input.evaluatedAt) && clockTimestamp(check.confirmedAt) &&
      check.confirmedAt.slice(0,10)===input.evaluatedAt.slice(0,10) && Date.parse(check.confirmedAt)<=Date.parse(input.evaluatedAt);
    const windowValid=id!==12 || !!check && current && clockTimestamp(check.windowStart) && clockTimestamp(check.windowEnd) &&
      check.windowStart.slice(0,10)===input.evaluatedAt!.slice(0,10) && check.windowEnd.slice(0,10)===input.evaluatedAt!.slice(0,10) &&
      Date.parse(check.windowStart)<=Date.parse(check.windowEnd) && Date.parse(check.windowEnd)<=Date.parse(check.confirmedAt);
    const inWindow=(e:Evidence)=>id!==12 || clockTimestamp(e.asOf) && !!check && clockTimestamp(check.windowStart) && clockTimestamp(check.windowEnd) &&
      Date.parse(e.asOf)>=Date.parse(check.windowStart) && Date.parse(e.asOf)<=Date.parse(check.windowEnd);
    const modeMatched=![5,7,8,9].includes(id) || !!input.mode && check?.mode===input.mode;
    const confirmed=current && windowValid && modeMatched && !invalidated ? check.evidence.filter(e=>evidenceValid(e,check.confirmedAt)&&inWindow(e)) : [];
    const modeGap=id===5 && input.mode ? ({first_breakout:'首次突破：需底部 / 平台蓄势、首次有效启动、健康放量与当前承接；不要求完成整个N字。',n_second_wave:'N字二波：需此前可信启动、缩量回踩守对应结构、再上攻放量与板块未逆势走弱；不要求历史首次启动。',b_repair:'B级修复六项：已有启动 / 修复、守防守、收复小平台 / 均线、分时承接、2R、板块未跳水；不叠加先创日高。'}[input.mode]) : gap;
    const missing:string[]=confirmed.some(e=>e.id===required)?[]:[modeGap];
    if(check && !current) missing.push('确认时间须具备明确时钟且不晚于显式本次核验时间；不能由日线日期推定盘中确认。');
    if(id===12 && (!windowValid || !confirmed.some(e=>e.id===required))) missing.push('需同日本次订单流窗口的起止时钟；证据必须在窗口内，窗口结束不晚于确认，确认不晚于本次核验。');
    if(id===17) missing.push(...plan.missing);
    if(facts.some(e=>e.value!==null&&!e.usable)) missing.push('已显示事实含未核验时效、冲突、跨日或保留快照；这些事实不计通过。');
    if(invalidated) missing.push('旧版本确认已被失效事件撤销；重新降价不恢复确认，必须新版本。');
    const status=verdict(!missing.length,!!hard || !!invalidated,check?.rulePass===true);
    const rendered=[...facts,...(scoped?check.evidence.map(e=>({...e,usable:!!current&&windowValid&&modeMatched&&!invalidated&&evidenceValid(e,check.confirmedAt)&&inWindow(e)})):[]),...(hard?[check!.hardFailure!]:[])];
    const available=facts.filter(e=>e.value!==null).slice(0,3).map(e=>`${e.id}=${finite(e.value)?fmt(e.value):e.value}${e.usable?'':'（仅展示）'}`).join('；');
    return {id,label,verdict:status,evidence:rendered,reason:hard?String(check!.hardFailure!.value):invalidated?'结构 / 信号版本已明确失效，优先于其他缺失项。':status==='passed'?'同股、同版本的完整规则证据已核验；仍非交易许可。':`${available || `${code} 尚无此项可用输入`}。${gap}`,missing,ruleVersion:RULE_VERSION};
  });
  const unique=[...new Map(dimensions.flatMap(d=>d.evidence).map(e=>[`${e.id}|${e.source}|${e.asOf}`,e])).values()];
  const counts={passed:dimensions.filter(d=>d.verdict==='passed').length,failed:dimensions.filter(d=>d.verdict==='failed').length,pending:dimensions.filter(d=>d.verdict==='pending').length};
  return {code,ruleVersion:RULE_VERSION,dimensions,counts,coverage:{usable:unique.filter(e=>e.usable).length,total:unique.length},observations,risks,plan,mode:input.mode?modeLabels[input.mode]:'未选择，按模式分别核验',tradingPermission:false as const};
}
export type StockEvaluation = ReturnType<typeof evaluateStock>;
