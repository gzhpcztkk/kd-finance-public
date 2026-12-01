import { describe, expect, it } from 'vitest';
import type { FlowPayload, PricesPayload, ResearchResult } from './types';
import { RULE_VERSION } from './evaluation';

const code='sz000001', evaluatedAt='2026-10-28T16:00:00+08:00';
export function fixture(): ResearchResult<PricesPayload> {
  const highs=[12,13,16,14,13,12,11,12,13,12,11];
  const lows= [10,11,12,11,10, 9, 8, 9,10, 9, 9];
  return {ok:true,schemaVersion:1,code,state:'ok',verification:'single_origin',attempts:[],data:{stockIdentityVerified:true,bars:highs.map((high,i)=>({date:`2026-10-${18+i}`,open:(high+lows[i])/2,close:(high+lows[i])/2,high,low:lows[i],volumeHands:100,amountYuan:1000}))},provenance:{dataset:'prices',frequency:'daily',universeId:null,timestampPrecision:'trade_date',provider:'fixture',channel:'fixture',upstreamOrigin:null,methodologyVersion:'fixture',tradeDate:'2026-10-28',asOf:'2026-10-28',fetchedAt:evaluatedAt,dataMode:'latest_close',stale:false,unit:'CNY',adjustment:'none',expected:11,received:11,complete:true}};
}
async function api(){ const m=await import('./buy-analysis').catch(()=>null);expect(m,'buy analysis module exists').not.toBeNull();return m!; }
describe('daily structure observation, never synthetic permission',()=>{
 it('refuses pivot confirmation from incomplete session coverage, not an auxiliary outage alone',async()=>{
  const m=await api();
  const complete=fixture();complete.state='partial';
  expect(m.analyzeBuy({code,prices:complete,evaluatedAt}).structure).not.toBeNull();
  expect(m.analyzeBuy({code,prices:complete,evaluatedAt}).status).not.toBe('条件满足');
  for(const mode of ['partial','incomplete','count','conflict']){
   const p=fixture();
   if(mode==='partial'){p.state='partial';p.provenance!.complete=false;}
   if(mode==='incomplete')p.provenance!.complete=false;
   if(mode==='count')p.provenance!.expected=12;
   if(mode==='conflict')p.state='conflict';
   expect(m.analyzeBuy({code,prices:p,evaluatedAt}).structure).toBeNull();
  }
 });
 it('uses strict confirmed swings and the first overhead supply',async()=>{const m=await api(),p=fixture();p.data!.bars.forEach(b=>{b.open=b.close=(b.high!+b.low!)/2;});p.data!.bars.at(-1)!.open=10;p.data!.bars.at(-1)!.close=10;const r=m.analyzeBuy({code,prices:p,evaluatedAt});expect(r.structure).toMatchObject({stop:8,target:13,cap:9.66,net:false});expect(r.status).toBe('不符合');expect(r.evaluation.counts.passed).toBe(0);});
 it('keeps a valid historical setup pending and uses exact net 2R cost formula',async()=>{const m=await api(),p=fixture();p.data!.bars.forEach(b=>{b.open=b.close=(b.high!+b.low!)/2;});p.data!.bars.at(-1)!.open=9.2;p.data!.bars.at(-1)!.close=9.2;const r=m.analyzeBuy({code,prices:p,evaluatedAt},.1);expect(r.status).toBe('等待触发');expect(r.structure?.cap).toBe(9.56);expect(r.structure?.net).toBe(true);expect(r.missing.join(' ')).toContain('订单流');});
 it('rejects missing/stale/identity/crossdate/invalidOHLC/duplicate dates',async()=>{const m=await api();expect(m.analyzeBuy({code,evaluatedAt}).structure).toBeNull();for(const mutate of [(p:ReturnType<typeof fixture>)=>{p.provenance!.stale=true;},(p:ReturnType<typeof fixture>)=>{p.code='sh600519';},(p:ReturnType<typeof fixture>)=>{p.data!.stockIdentityVerified=false;},(p:ReturnType<typeof fixture>)=>{p.provenance!.tradeDate='2026-10-27';},(p:ReturnType<typeof fixture>)=>{p.data!.bars[0].low=20;},(p:ReturnType<typeof fixture>)=>{p.data!.bars[1].date=p.data!.bars[0].date;}]){const p=fixture();mutate(p);const r=m.analyzeBuy({code,prices:p,evaluatedAt});expect(r.status).toBe('数据不足');expect(r.structure).toBeNull();}});
 it('never overrides actual 18dim failure with missing data',async()=>{const m=await api();const r=m.analyzeBuy({code,evaluatedAt,checks:{1:{code,ruleVersion:RULE_VERSION,confirmedAt:evaluatedAt,rulePass:false,evidence:[],hardFailure:{id:'broken',value:'结构破坏',asOf:evaluatedAt,source:'verified replay',usable:true}}}});expect(r.status).toBe('不符合');});
 it('rejects future or incomplete bars and does not invent a swing from monotonic prices',async()=>{const m=await api();expect(m.analyzeBuy({code,prices:fixture(),evaluatedAt:'2026-10-28T14:00:00+08:00'}).structure).toBeNull();const p=fixture();p.data!.bars=p.data!.bars.map((b,i)=>({...b,open:10+i,close:10+i,high:11+i,low:9+i}));expect(m.analyzeBuy({code,prices:p,evaluatedAt}).structure).toBeNull();});
 it('rejects invalid current quote without deleting verified completed-day observations',async()=>{const m=await api();for(const time of ['20261027150000','20261028170000','20261028999999']){const quote={data:{[code]:{symbol:code,price:10,time}},meta:{status:'ok',dataMode:'latest_close',asOf:'2026-10-28T15:00:00+08:00'}};const r=m.analyzeBuy({code,prices:fixture(),evaluatedAt,quote});expect(r.status).toBe('数据不足');expect(r.currentQuote).toBeNull();expect(r.structure?.reference).toBe(10);expect(r.tradingPermission).toBe(false);}});
 it('retains completed daily observations but blocks current entry for next-day quotes',async()=>{const m=await api();const quote={data:{[code]:{symbol:code,price:99,time:'20261029093000'}},meta:{status:'ok',dataMode:'intraday_snapshot',asOf:'2026-10-29T09:30:00+08:00'}};const r=m.analyzeBuy({code,prices:fixture(),evaluatedAt:'2026-10-29T10:00:00+08:00',quote});expect(r.structure?.reference).toBe(10);expect(r.status).toBe('数据不足');});
});

function dailyReportFixture() {
 const p=fixture();p.state='partial';
 p.data!.bars=Array.from({length:180},(_,i)=>({date:new Date(Date.UTC(2026,9,28)-(179-i)*86400000).toISOString().slice(0,10),open:10+i/10,close:10+i/10,high:11+i/10,low:9+i/10,volumeHands:i===179?200:100,amountYuan:100000}));
 p.provenance!.expected=p.provenance!.received=180;return p;
}
function flowFixture():ResearchResult<FlowPayload> {
 const p=dailyReportFixture().provenance!;
 const provenance={...p,dataset:'flow',methodologyVersion:'supplier-main-v1',expected:20,received:20};
 return {ok:true,schemaVersion:1,code,state:'partial',verification:'not_comparable',attempts:[],provenance,data:{snapshot:null,snapshotProvenance:null,series:[{methodologyVersion:'supplier-main-v1',provenance,rows:Array.from({length:20},(_,i)=>({date:`2026-10-${String(9+i).padStart(2,'0')}`,mainNetYuan:100000,mainNetPct:null,largeNetYuan:null,extraLargeNetYuan:null,buyYuan:null,sellYuan:null}))}]}};
}
describe('usable research report is independent of entry permission',()=>{
 it('reports verified real-shaped 180 bars and independent flow despite missing market, quote and pivot',async()=>{
  const r=(await api()).analyzeBuy({code,prices:dailyReportFixture(),flow:flowFixture(),evaluatedAt});
  expect(r.report.status).toBe('研究报告已生成');expect(r.report.price).toMatchObject({date:'2026-10-28',close:27.9,trend:'日线偏强'});
  expect(r.report.volume).toMatchObject({currentHands:200,previous5MeanHands:100,ratio:2,description:'较前五日均量放大'});
  expect(r.report.flows[0]).toMatchObject({date:'2026-10-28',latest:100000,sum5:500000,sum20:2000000,label:'主力净额'});
  expect(r.structure).toBeNull();expect(r.status).toBe('数据不足');expect(r.tradingPermission).toBe(false);
 });
 it('isolates unavailable flow from valid price and volume, and missing volume from price',async()=>{
  const p=dailyReportFixture();const m=await api();
  const r=m.analyzeBuy({code,prices:p,evaluatedAt});expect(r.report.status).toBe('研究报告部分生成');expect(r.report.price).not.toBeNull();expect(r.report.flows).toEqual([]);
  p.data!.bars.at(-1)!.volumeHands=null;const noVolume=m.analyzeBuy({code,prices:p,evaluatedAt});expect(noVolume.report.price).not.toBeNull();expect(noVolume.report.volume).toBeNull();
 });
 it('rejects wrong identity, stale and conflicted prices rather than hiding them behind report success',async()=>{
  const m=await api();expect(m.analyzeBuy({code,evaluatedAt}).report.status).toBe('无可用研究数据');
  for(const kind of ['wrong','identity','stale','conflict']){const p=dailyReportFixture();if(kind==='wrong')p.code='sh600519';if(kind==='identity')p.data!.stockIdentityVerified=false;if(kind==='stale')p.provenance!.stale=true;if(kind==='conflict')p.state='conflict';
   const r=m.analyzeBuy({code,prices:p,evaluatedAt});expect(r.report.price).toBeNull();expect(r.report.volume).toBeNull();expect(r.structure).toBeNull();}
 });
 it('preserves fund dates and definitions, never filling an incomplete 20-day sum',async()=>{
  const flow=flowFixture(),series=flow.data!.series[0];series.rows.pop();series.provenance={...series.provenance,tradeDate:'2026-10-27',asOf:'2026-10-27',expected:19,received:19,complete:true};
  for(const row of series.rows){row.mainNetYuan=null;row.netYuan=-100;row.netDefinition='supplier-defined net';}
  const r=(await api()).analyzeBuy({code,prices:dailyReportFixture(),flow,evaluatedAt});expect(r.report.flows[0]).toMatchObject({date:'2026-10-27',label:'分类净额（非主力净额）',latest:-100,sum5:-500,sum20:null});
  expect(r.report.flows[0].summary).toContain('净流出');
 });
 it('ignores wrong-stock, conflicted or future funds, retaining verified price evidence',async()=>{
  const m=await api();for(const kind of ['wrong','conflict','future']){const flow=flowFixture();if(kind==='wrong')flow.code='sh600519';if(kind==='conflict')flow.state='conflict';if(kind==='future')flow.data!.series[0].provenance.fetchedAt='2026-10-29T16:00:00+08:00';
   const r=m.analyzeBuy({code,prices:dailyReportFixture(),flow,evaluatedAt});expect(r.report.flows).toEqual([]);expect(r.report.price).not.toBeNull();}
 });
 it('does not present todays daily funds before close or without an evaluation clock',async()=>{
  const m=await api();for(const at of ['2026-10-28T14:00:00+08:00',undefined]){const flow=flowFixture();flow.data!.series[0].provenance.fetchedAt='2026-10-28T13:00:00+08:00';
   expect(m.analyzeBuy({code,prices:dailyReportFixture(),flow,evaluatedAt:at}).report.flows).toEqual([]);}
 });
});
