import { describe, expect, it } from 'vitest';
import type { Bar, ContextPayload, FlowPayload, PricesPayload, Provenance, ResearchResult } from './types';
import { syntheticMarket } from './emotion.fixture';

const code = 'sz000001', day = '2026-10-23';
const evaluatedAt = '2026-10-23T10:00:00+08:00', confirmedAt = '2026-10-23T09:50:00+08:00';
const dates = Array.from({length:60},(_,i)=>new Date(Date.UTC(2026,7,25+i)).toISOString().slice(0,10));
const p = (dataset='prices'):Provenance => ({dataset,frequency:'daily',universeId:null,timestampPrecision:'trade_date',provider:'fixture',channel:'fixture',upstreamOrigin:'fixture',methodologyVersion:'fixture-v1',tradeDate:day,asOf:day,fetchedAt:'2026-10-24T00:00:00Z',dataMode:'latest_close',stale:false,unit:'CNY',adjustment:dataset==='prices'?'qfq':'none',expected:60,received:60,complete:true});
const result = <T,>(data:T, dataset='prices'):ResearchResult<T> => ({ok:true,schemaVersion:1,code,state:'ok',data,provenance:p(dataset),verification:'single_origin',attempts:[]});
export const prices = result<PricesPayload>({stockIdentityVerified:true,bars:dates.map((date,i):Bar=>({date,open:10+i/10,close:10+i/10,high:11+i/10,low:9+i/10,volumeHands:i===59?200:100,amountYuan:2e8}))});
const flow = result<FlowPayload>({snapshot:null,snapshotProvenance:null,series:[{methodologyVersion:'fixture-v1',provenance:p('flow'),rows:dates.map(date=>({date,mainNetYuan:100,mainNetPct:null,largeNetYuan:null,extraLargeNetYuan:null,buyYuan:null,sellYuan:null}))}]},'flow');

async function api() { const module = await import('./evaluation').catch(()=>null); expect(module,'evidence engine exists').not.toBeNull(); return module!; }
describe('18 dimension audit, not a score',()=>{
  it('keeps provenance on evidence but removes channel IDs from human observations',async()=>{
    const m=await api(), r=m.evaluateStock({code,prices,flow});
    expect(r.observations.join(' ')).toContain('资金口径 1');
    expect(r.observations.join(' ')).not.toContain('fixture');
    expect(r.dimensions.flatMap(d=>d.evidence).find(e=>e.id.startsWith('flow'))?.source).toContain('fixture');
    expect(r.tradingPermission).toBe(false);
  });
  it('uses exact 1..18 and does not turn positive fund net into order flow',async()=>{
    const m=await api(), r=m.evaluateStock({code,prices,flow});
    expect(r.dimensions.map(d=>d.id)).toEqual(Array.from({length:18},(_,i)=>i+1));
    expect(r.dimensions[11].verdict).toBe('pending');
    expect(r.dimensions[11].missing.join(' ')).toContain('主动买盘');
    expect(r.dimensions[0].verdict).toBe('pending');
    expect(r.tradingPermission).toBe(false);
  });
  it('keeps hard failure ahead of missing evidence and accepts a complete scoped confirmation',async()=>{
    const m=await api();
    expect(m.verdict(false,true,true)).toBe('failed');
    expect(m.verdict(false,false,true)).toBe('pending');
    expect(m.verdict(true,false,true)).toBe('passed');
    const checked={code,ruleVersion:m.RULE_VERSION,confirmedAt,rulePass:true,evidence:[{id:'structure',value:'已核验同周期笔/中枢及防守',asOf:day,source:'fixture/replay',usable:true}]};
    expect(m.evaluateStock({code,prices,evaluatedAt,checks:{1:checked}}).dimensions[0].verdict).toBe('passed');
    const broken={...checked,evidence:[],hardFailure:{id:'broken',value:'结构防守已跌破',asOf:day,source:'fixture/replay',usable:true}};
    expect(m.evaluateStock({code,checks:{1:broken}}).dimensions[0].verdict).toBe('failed');
    expect(m.evaluateStock({code,checks:{1:{...checked,code:'sh600519'}}}).dimensions[0].verdict).toBe('pending');
    expect(m.evaluateStock({code,checks:{1:{...checked,invalidatedAt:'2026-10-23T10:00:00+08:00',confirmedAt:'2026-10-23T09:50:00+08:00'}}}).dimensions[0].verdict).toBe('failed');
    expect(m.evaluateStock({code,prices,evaluatedAt:'2026-10-23T10:05:00+08:00',checks:{1:{...broken,confirmedAt:'2026-10-23T09:50:00+08:00',hardFailure:{...broken.hardFailure,asOf:'2026-10-23T10:00:00+08:00'}}}}).dimensions[0].verdict).toBe('failed');
  });
  it('changes actual price, latest flow pressure, and same-day relative facts independently',async()=>{
    const m=await api();
    const context=result<ContextPayload>({securityKind:'stock',industry:{code:'801780.SI',name:'银行',provider:'Tushare/SW',membershipAsOf:day},stockReturnPct:1,industryReturnPct:2,indexReturnPct:-1,comparisonDate:day,frontRowEvidence:[],identity:null,coverageReasons:[],comparisonEvidence:{frequency:'daily',tradeDate:day,stockCode:code,industryCode:'801780.SI',indexCode:'399300.SZ',indexName:'沪深300',stockProvider:'Tushare',industryProvider:'Tushare/SW',indexProvider:'Tushare'}},'context');
    const a=m.evaluateStock({code,prices,flow,context});
    const fact=(r:typeof a,id:string)=>r.dimensions.flatMap(d=>d.evidence).find(e=>e.id===id);
    expect(fact(a,'volumeToPrevious5Mean')?.value).toBe(2);
    expect(fact(a,'relativeIndustryPct')?.value).toBe(-1);
    expect(fact(a,'relativeIndustryPct')?.usable).toBe(true);
    expect(fact(a,'relativeIndexPct')?.value).toBe(2);
    const changedPrices={...prices,data:{...prices.data!,bars:prices.data!.bars.map((b,i)=>i===59?{...b,volumeHands:300}:b)}};
    const changedFlow={...flow,data:{...flow.data!,series:flow.data!.series.map(s=>({...s,rows:s.rows.map((r,i)=>i===59?{...r,mainNetYuan:-10}:r)}))}};
    const b=m.evaluateStock({code,prices:changedPrices,flow:changedFlow});
    expect(fact(b,'volumeToPrevious5Mean')?.value).toBe(3);
    expect(b.observations.join(' ')).toContain('最近净流出');
    expect(b.dimensions[11].verdict).toBe('pending');
    expect(a.observations).not.toEqual(b.observations);
    expect(a.dimensions[4].missing.join(' ')).toContain('模式');
  });
  it('never admits stale, unverified, conflict, retained, wrong-code or wrong-date facts',async()=>{
    const m=await api();
    for (const bad of [{...prices,provenance:{...p(),asOf:null}},{...prices,provenance:{...p(),stale:true}},{...prices,provenance:{...p(),dataMode:'unverified' as const}},{...prices,state:'conflict' as const},{...prices,code:'sh600519'},{...prices,provenance:{...p(),tradeDate:'2026-10-22'}}]) {
      expect(m.evaluateStock({code,prices:bad}).dimensions.flatMap(d=>d.evidence).filter(e=>e.usable)).toHaveLength(0);
    }
    expect(m.evaluateStock({code,prices,retained:{prices:true}}).dimensions.flatMap(d=>d.evidence).filter(e=>e.usable)).toHaveLength(0);
  });
  it('does not call an unfinished current bar completed and rejects stale scoped confirmations',async()=>{
    const m=await api();
    const intraday={...prices,provenance:{...p(),dataMode:'intraday_snapshot' as const}};
    expect(m.evaluateStock({code,prices:intraday}).dimensions.flatMap(d=>d.evidence).filter(e=>e.usable)).toHaveLength(0);
    const check={code,ruleVersion:m.RULE_VERSION,confirmedAt:'2026-10-22',rulePass:true,evidence:[{id:'orderFlow',value:'主动买盘确认',asOf:'2026-10-22',source:'fixture',usable:true}]};
    expect(m.evaluateStock({code,prices,checks:{12:check}}).dimensions[11].verdict).toBe('pending');
    const current={...check,confirmedAt,windowStart:'2026-10-23T09:45:00+08:00',windowEnd:confirmedAt,evidence:check.evidence.map(e=>({...e,asOf:confirmedAt}))};
    expect(m.evaluateStock({code,prices,evaluatedAt,checks:{12:current}}).dimensions[11].verdict).toBe('passed');
    expect(m.evaluateStock({code,prices,evaluatedAt,checks:{12:{...current,evidence:[]}}}).dimensions[11].verdict).toBe('pending');
    expect(m.evaluateStock({code,prices,evaluatedAt,checks:{12:{...current,evidence:current.evidence.map(e=>({...e,asOf:null}))}}}).dimensions[11].verdict).toBe('pending');
  });
  it('uses the separately verified context identity for real price envelopes, never a false price flag alone',async()=>{
    const m=await api(), realPrices={...prices,data:{...prices.data!,stockIdentityVerified:false}};
    const context=result<ContextPayload>({securityKind:'stock',industry:null,stockReturnPct:null,industryReturnPct:null,indexReturnPct:null,comparisonDate:null,frontRowEvidence:[],coverageReasons:[],identity:{code,tsCode:'000001.SZ',name:'平安银行',exchange:'SZSE',market:'主板',listDate:'1991-04-03',listStatus:'L',provider:'Tushare'}},'context');
    const accepted=m.evaluateStock({code,prices:realPrices,context});
    expect(accepted.dimensions[5].evidence.find(e=>e.id==='ma25')?.usable).toBe(true);
    expect(m.evaluateStock({code,prices:realPrices}).dimensions[5].evidence.find(e=>e.id==='ma25')?.usable).toBe(false);
  });
  it('keeps first-breakout, N second-wave and B repair confirmations separate',async()=>{
    const m=await api();
    const check={code,ruleVersion:m.RULE_VERSION,confirmedAt,rulePass:true,mode:'b_repair' as const,evidence:[{id:'modeStructure',value:'已有启动/修复，守防守，收复小平台，承接，2R，板块未跳水；尚未破日高',asOf:day,source:'fixture/replay',usable:true}]};
    expect(m.evaluateStock({code,prices,evaluatedAt,mode:'b_repair',checks:{5:check}}).dimensions[4].verdict).toBe('passed');
    expect(m.evaluateStock({code,prices,evaluatedAt,mode:'first_breakout',checks:{5:check}}).dimensions[4].verdict).toBe('pending');
    expect(m.evaluateStock({code,prices,mode:'n_second_wave'}).dimensions[4].missing.join(' ')).toContain('再上攻');
    expect(m.evaluateStock({code,prices,mode:'first_breakout'}).dimensions[4].missing.join(' ')).toContain('首次有效启动');
    expect(m.evaluateStock({code,prices,mode:'b_repair'}).dimensions[4].missing.join(' ')).toContain('六项');
  });
  it('does not attach a valid but different-date shared market cycle to stock evidence',async()=>{
    const m=await api(), market=syntheticMarket();
    expect(m.evaluateStock({code,prices,market}).dimensions[14].evidence[0].usable).toBe(false);
    const aligned={...prices,provenance:{...p(),tradeDate:'2026-10-26',asOf:'2026-10-26',fetchedAt:'2026-10-26T17:00:00+08:00'},data:{...prices.data!,bars:prices.data!.bars.map((b,i)=>i===59?{...b,date:'2026-10-26'}:b)}};
    expect(m.evaluateStock({code,prices:aligned,market}).dimensions[14].evidence[0].usable).toBe(true);
  });
  it('keeps quote amount in yuan, validates timestamps, and never universalizes turnover 5–10%',async()=>{
    const m=await api(), quote={data:{[code]:{symbol:code,time:'20261023150000',turnover:.68,amount:148600}},meta:{status:'ok',dataMode:'latest_close',asOf:'2026-10-23T15:00:00+08:00',sources:['qt.gtimg.cn']}};
    const a=m.evaluateStock({code,prices,quote});
    expect(a.dimensions[10].evidence.find(e=>e.id==='quoteAmountYuan')?.value).toBe(1486000000);
    expect(a.dimensions[9].verdict).toBe('pending');
    expect(a.dimensions[9].evidence[0]).toMatchObject({value:.68,usable:true});
    const b=m.evaluateStock({code,prices,quote:{...quote,data:{[code]:{...quote.data[code],time:'20260230150000'}}}});
    expect(b.dimensions[9].evidence[0].usable).toBe(false);
  });
});

describe('mathematical 2R and real evidence are separate gates',()=>{
  it('requires a same-cycle versioned plan, net costs and ordered obtainable entry; never revives an invalidated version',async()=>{
    const m=await api();
    const plan={code,version:'fixture/1',mode:'b_repair' as const,signalCycle:'5min',holdingCycle:'60min',stopCycle:'60min',pressureCycle:'60min',structureAt:'2026-10-23T10:00:00+08:00',confirmedAt:'2026-10-23T10:05:00+08:00',entryAt:'2026-10-23T10:06:00+08:00',expiresAt:'2026-10-23T10:30:00+08:00',entry:10,stop:9,target:12.2,microInvalidation:9.9,costPerShare:.02,structureSource:'fixture/structure',pressureSource:'fixture/first-supply',confirmationSource:'fixture/confirmation',entrySource:'fixture/obtainable'};
    const at='2026-10-23T10:07:00+08:00';
    expect(m.auditPlan(plan,code,at).executable).toBe(false);
    const proof={id:'checked',value:'fixture verified',source:'fixture/replay',asOf:plan.confirmedAt,usable:true};
    const complete={...plan,orderFlow:proof,riskBudget:proof,tPlusOne:proof};
    expect(m.auditPlan(complete,code,at).executable).toBe(true);
    const dateOnly={...complete,structureAt:day,confirmedAt:day,entryAt:day,expiresAt:day,orderFlow:{...proof,asOf:day},riskBudget:{...proof,asOf:day},tPlusOne:{...proof,asOf:day}};
    expect(m.auditPlan(dateOnly,code,day).executable).toBe(false);
    expect(m.auditPlan({...complete,structureAt:'2026-10-23T00:00:00+08:00',confirmedAt:'2026-10-23T00:01:00+08:00',entryAt:'2026-10-23T09:00:00+08:00',orderFlow:{...proof,asOf:day}},code,at).executable).toBe(false);
    expect(m.auditPlan({...complete,orderFlow:{...proof,asOf:at}},code,at).executable).toBe(false);
    for(const change of [{stop:null},{target:null},{costPerShare:null},{pressureCycle:'1min'},{entryAt:'2026-10-23T10:04:00+08:00'},{invalidatedAt:'2026-10-23T10:06:00+08:00'},{target:12},{orderFlow:null},{riskBudget:null},{tPlusOne:null}]) expect(m.auditPlan({...complete,...change},code,at).executable).toBe(false);
    expect(m.evaluateStock({code,prices,plan,evaluatedAt:at}).tradingPermission).toBe(false);
    expect(m.evaluateStock({code,prices,plan,evaluatedAt:at}).dimensions[16].verdict).toBe('pending');
  });
  it('requires all finite ordered prices and confirmation without granting actual execution',async()=>{
    const m=await api();
    expect(m.executablePlan(10,9,12,true)).toBe(true);
    for(const [e,s,t,c] of [[10,null,12,true],[10,9,null,true],[10,9,12,false],[10,10,12,true],[10,9,Infinity,true],[10,9,11.9,true]] as const) expect(m.executablePlan(e,s,t,c)).toBe(false);
    const r=m.evaluateStock({code,prices});
    expect(r.plan.executable).toBe(false);
    expect(r.plan.missing.join(' ')).toContain('S');
    expect(r.plan.missing.join(' ')).toContain('费用');
    expect(r.tradingPermission).toBe(false);
  });
});

describe('explicit confirmation clock and current order-flow window',()=>{
  it('rejects future confirmations and previous-day evidence wrapped in a new same-day confirmation',async()=>{
    const m=await api();
    const check={code,ruleVersion:m.RULE_VERSION,confirmedAt,windowStart:'2026-10-23T09:45:00+08:00',windowEnd:confirmedAt,rulePass:true,evidence:[{id:'orderFlow',value:'active buyers',asOf:confirmedAt,source:'fixture/replay',usable:true}]};
    const future='2026-10-23T15:00:00+08:00';
    for(const changed of [
      {...check,confirmedAt:future,windowStart:future,windowEnd:future,evidence:check.evidence.map(e=>({...e,asOf:future}))},
      {...check,evidence:check.evidence.map(e=>({...e,asOf:'2026-10-22T09:50:00+08:00'}))},
      {...check,evidence:check.evidence.map(e=>({...e,asOf:'2026-10-23T09:40:00+08:00'}))},
    ]) {
      const d=m.evaluateStock({code,prices,evaluatedAt,checks:{12:changed}}).dimensions[11];
      expect(d.verdict).toBe('pending');
      expect(d.evidence.find(e=>e.id==='orderFlow')?.usable).toBe(false);
    }
    // This is a general confirmation constraint, not only an order-flow special case.
    expect(m.evaluateStock({code,prices,evaluatedAt,checks:{1:{...check,confirmedAt:future,evidence:[{...check.evidence[0],id:'structure',asOf:future}]}}}).dimensions[0].verdict).toBe('pending');
  });
  it('requires explicit intraday clocks and an ordered same-day window, including both boundary instants',async()=>{
    const m=await api();
    const check={code,ruleVersion:m.RULE_VERSION,confirmedAt,windowStart:'2026-10-23T09:45:00+08:00',windowEnd:confirmedAt,rulePass:true,evidence:[{id:'orderFlow',value:'active buyers',asOf:confirmedAt,source:'fixture/replay',usable:true}]};
    for(const at of [undefined,day]) expect(m.evaluateStock({code,prices,evaluatedAt:at,checks:{12:check}}).dimensions[11].verdict).toBe('pending');
    for(const changed of [
      {...check,confirmedAt:day}, {...check,windowStart:undefined}, {...check,windowEnd:undefined},
      {...check,windowStart:day}, {...check,windowEnd:day},
      {...check,windowStart:'2026-10-23T09:51:00+08:00'},
      {...check,windowEnd:'2026-10-23T09:51:00+08:00'},
      {...check,windowStart:'2026-10-22T09:45:00+08:00'},
      {...check,evidence:check.evidence.map(e=>({...e,asOf:day}))},
    ]) expect(m.evaluateStock({code,prices,evaluatedAt,checks:{12:changed}}).dimensions[11].verdict).toBe('pending');
    for(const asOf of [check.windowStart,check.windowEnd]) expect(m.evaluateStock({code,prices,evaluatedAt,checks:{12:{...check,evidence:check.evidence.map(e=>({...e,asOf}))}}}).dimensions[11].verdict).toBe('passed');
  });
});
