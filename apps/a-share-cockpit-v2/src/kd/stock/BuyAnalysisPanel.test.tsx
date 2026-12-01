import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { BuyAnalysisRequest, analyzeBuy } from './buy-analysis';
import type { PricesPayload, ResearchResult } from './types';

describe('buy analysis request lifecycle',()=>{
 it('deduplicates and cancels old stock requests even if abort is ignored',async()=>{
  const runner=new BuyAnalysisRequest();let resolve!:(v:{input:{code:string};errors:string[]})=>void;
  const pending=runner.run('sz000001',()=>new Promise(r=>{resolve=r;}));
  expect(await runner.run('sz000001')).toBeNull();runner.cancel();
  const current=await runner.run('sh600519',async()=>({input:{code:'sh600519'},errors:[]}),()=> '2026-10-28T16:00:00+08:00');
  resolve({input:{code:'sz000001'},errors:[]});expect(await pending).toBeNull();expect(current?.code).toBe('sh600519');expect(current?.evaluatedAt).toBe('2026-10-28T16:00:00+08:00');
 });
 it('clears failed request and allows retry',async()=>{const r=new BuyAnalysisRequest();await expect(r.run('sz000001',async()=>{throw Error('failed');})).rejects.toThrow();expect(await r.run('sz000001',async()=>({input:{code:'sz000001'},errors:['prices失败']}))).toMatchObject({status:'数据不足'});});
});
describe('buy analysis accessible cards',()=>{
 it('leads with usable report and completed-day numbers, separating missing buy permission',async()=>{
  const code='sz000001',day='2026-10-28',evaluatedAt='2026-10-28T16:00:00+08:00';
  const prices:ResearchResult<PricesPayload>={ok:true,schemaVersion:1,code,state:'partial',verification:'single_origin',attempts:[],data:{stockIdentityVerified:true,bars:Array.from({length:30},(_,i)=>({date:new Date(Date.UTC(2026,9,28)-(29-i)*86400000).toISOString().slice(0,10),open:10+i,close:10+i,high:11+i,low:9+i,volumeHands:100,amountYuan:1000}))},provenance:{dataset:'prices',frequency:'daily',universeId:null,timestampPrecision:'trade_date',provider:'fixture',channel:'fixture',upstreamOrigin:null,methodologyVersion:'fixture',tradeDate:day,asOf:day,fetchedAt:evaluatedAt,dataMode:'latest_close',stale:false,unit:'CNY',adjustment:'none',expected:30,received:30,complete:true}};
  const {BuyAnalysisResult}=await import('./BuyAnalysisPanel');const html=renderToStaticMarkup(<BuyAnalysisResult result={analyzeBuy({code,prices,evaluatedAt})}/>);
  for(const text of ['研究报告部分生成','日线偏强','39.00','价格与趋势','量能变化','1.00','买入条件：待核验','资金：'])expect(html).toContain(text);
  expect(html.indexOf('研究报告部分生成')).toBeLessThan(html.indexOf('买入条件：待核验'));expect(html).not.toContain('条件满足');
 });
 it('renders actual rejected transport inputs using Chinese data names only',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new Error('transport rejected')));
  try{const result=await new BuyAnalysisRequest().run('sz000001');const {BuyAnalysisResult}=await import('./BuyAnalysisPanel');const html=renderToStaticMarkup(<BuyAnalysisResult result={result!}/>);
   for(const name of ['价格数据','资金数据','行业背景','公告','收盘情绪','行情'])expect(html).toContain(`${name}：本次读取失败`);
   for(const key of ['prices','flow','context','events','market','quote'])expect(html).not.toContain(`${key}：`);
  }finally{vi.unstubAllGlobals();}
 });
 it('shows verified current quote separately with source clock, never filling unknown price',async()=>{
  const {BuyAnalysisResult}=await import('./BuyAnalysisPanel');const input={code:'sz000001',evaluatedAt:'2026-10-29T10:00:00+08:00',quote:{data:{sz000001:{symbol:'sz000001',price:99,time:'20261029093000'}},meta:{status:'ok',dataMode:'intraday_snapshot',asOf:'2026-10-29T09:30:00+08:00'}}};
  const result=analyzeBuy(input);expect(result.currentQuote).toMatchObject({price:99,asOf:'2026-10-29T09:30:00+08:00',date:'2026-10-29'});
  const html=renderToStaticMarkup(<BuyAnalysisResult result={result}/>);for(const text of ['本次行情价','99.00','源端时刻','2026-10-29T09:30:00+08:00'])expect(html).toContain(text);
  for(const bad of [{symbol:'sh600519',price:99,time:'20261029093000'},{symbol:'sz000001',price:0,time:'20261029093000'},{symbol:'sz000001',price:99,time:''}])expect(analyzeBuy({...input,quote:{...input.quote,data:{sz000001:bad}}}).currentQuote).toBeNull();
  expect(renderToStaticMarkup(<BuyAnalysisResult result={analyzeBuy({code:'sz000001'})}/>)).toContain('本次行情不可用');
 });
 it('exposes an explicit keyboard-native button without automatic recommendation',async()=>{const m=await import('./BuyAnalysisPanel').catch(()=>null);expect(m).not.toBeNull();const Component=m!.BuyAnalysisPanel;const html=renderToStaticMarkup(<Component code="sz000001"/>);expect(html).toContain('分析买入条件');expect(html).toContain('<button');expect(html).not.toContain('买入价');});
 it('renders pending result with missing evidence, source times and invalidation',async()=>{const m=await import('./BuyAnalysisPanel').catch(()=>null);expect(m).not.toBeNull();const Component=m!.BuyAnalysisResult;const html=renderToStaticMarkup(<Component result={analyzeBuy({code:'sz000001',evaluatedAt:'2026-10-28T16:00:00+08:00'})}/>);for(const s of ['数据不足','数据时间与覆盖','待验证','失效条件','本轮优化'])expect(html).toContain(s);expect(html).not.toContain('NaN');expect(html).not.toContain('unverified');expect(html).not.toContain('prices');});
});
