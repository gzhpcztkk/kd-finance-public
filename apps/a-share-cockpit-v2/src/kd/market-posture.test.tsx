import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {syntheticMarket} from './stock/emotion.fixture';
import {intradayFixture,intradayNow} from './intraday.fixture';
import type {Market} from './model';

const closeMarket=():Market=>({calendar:{status:'ok',date:'20261026',session:'20261026',lastCompletedSession:'20261026',isOpen:true},components:[]});
const now=Date.parse('2026-10-26T17:00:00+08:00');
it('requires complete recent aligned evidence and maps repair to trial, never buy quantity',async()=>{
  const m=await import('./market-posture').catch(()=>null);expect(m?.marketPosture).toBeTypeOf('function');if(!m)return;
  const result=syntheticMarket();
  expect(m.marketPosture({result,market:closeMarket(),now})).toMatchObject({posture:'试错候选',ceiling:50,period:'收盘评估 / 下一交易日计划'});
  expect(m.marketPosture({result,market:closeMarket(),now,stale:true}).ceiling).toBeNull();
  result.data!.days[2].complete=false;result.data!.days[2].gaps=['LADDER_UNAVAILABLE'];
  expect(m.marketPosture({result,market:closeMarket(),now}).posture).toBe('等待验证');
});
it('rejects date mismatch and does not promote intraday breadth into cycle or capacity',async()=>{
  const m=await import('./market-posture').catch(()=>null);expect(m).not.toBeNull();if(!m)return;
  const market=intradayFixture();market.calendar!.lastCompletedSession='20261023';
  expect(m.marketPosture({result:syntheticMarket(),market,now:intradayNow})).toMatchObject({posture:'等待验证',ceiling:null,intraday:'偏强'});
  expect(m.marketPosture({market:intradayFixture(),now:intradayNow}).ceiling).toBeNull();
});
it('downgrades a close-cycle candidate when current verified intraday evidence opposes it',async()=>{
  const {marketPosture}=await import('./market-posture'),market=intradayFixture();
  market.calendar!.lastCompletedSession='20261026';
  market.intraday!.metrics={up:30,down:60,flat:5,noTrade:5,total:100,breadthRatio:1/3,indexUp:1,indexDown:2,indexFlat:0};
  market.intraday!.label='偏弱';
  expect(marketPosture({result:syntheticMarket(),market,now:intradayNow})).toMatchObject({posture:'谨慎观察',ceiling:null});
  market.intraday=undefined;
  expect(marketPosture({result:syntheticMarket(),market,now:intradayNow})).toMatchObject({posture:'等待盘中确认',ceiling:null,cycle:'修复'});
});
it('mixed complete evidence is cautious and gives no invented precise capacity',async()=>{
  const m=await import('./market-posture').catch(()=>null);expect(m).not.toBeNull();if(!m)return;
  const result=syntheticMarket();result.data!.days[2].coreReturn=0;result.data!.days[2].basket[0].return=0;
  expect(m.marketPosture({result,market:closeMarket(),now})).toMatchObject({posture:'谨慎观察',ceiling:null});
});
it('maps fully verified rise and retreat while retaining both policy and evidence gates',async()=>{
  const m=await import('./market-posture');
  const result=syntheticMarket(),d=result.data!.days;
  d[1]={...d[2],date:d[1].date,basketDate:d[1].basketDate};
  expect(m.marketPosture({result,market:closeMarket(),now})).toMatchObject({posture:'进攻候选',ceiling:70});
  const retreat=syntheticMarket();retreat.data!.days[2]={...retreat.data!.days[1],date:'2026-10-26',basketDate:'2026-10-23',up:30,down:70,breadth:.3,seal:.5,limitUp:5,failedClose:5,supplierU:5,limitDown:12,supplierD:12};
  expect(m.marketPosture({result:retreat,market:closeMarket(),now})).toMatchObject({posture:'防守降险',ceiling:30});
});
it('describes verified opening and closing observations independently and never fills missing opens',async()=>{
  const m=await import('./market-posture');
  const result=syntheticMarket(),d=result.data!.days[2];
  d.t1Premium={version:'prior-fixed-basket-t1-v1',basketDate:d.basketDate,observationDate:d.date,adjustment:'none',sampleCount:1,missingCount:0,openMean:-.01,closeMean:.01,samples:[{code:'sh600001',height:3,openReturn:-.01,closeReturn:.01}]};
  expect(m.historicalBasket(result)).toMatchObject({open:{samples:1,missing:0,median:-.01,downside:-.01,positive:0}});
  d.t1Premium.samples[0].openReturn=null;d.t1Premium.openMean=null;d.t1Premium.missingCount=1;
  expect(m.historicalBasket(result)).toMatchObject({open:{samples:0,missing:1,median:null,downside:null},samples:1,median:.01});
});
it('returns at most three same-date unique jointly-positive coded sector watches',async()=>{
  const m=await import('./market-posture').catch(()=>null);expect(m).not.toBeNull();if(!m)return;
  const market=closeMarket();market.components=[{id:'industry',status:'ok',asOf:'20261026',dataMode:'daily_close',stale:false,rows:[
    ...[1,2,3,4].map(i=>({code:`88000${i}.TI`,name:`行业${i}`,changePct:i,netYi:i})),
    {code:'bad',name:'无代码',changePct:9,netYi:9},{code:'880005.TI',name:'负价格',changePct:-1,netYi:9},
    {code:'880006.TI',name:'旧日期',asOf:'20261023',changePct:9,netYi:9},
  ]}];
  expect(m.sectorWatches(market,'2026-10-26').map(r=>r.code)).toEqual(['880004.TI','880003.TI','880002.TI']);
  expect(m.sectorWatches(market,'2026-10-23')).toEqual([]);
  expect(m.sectorWatches(market,'2026-10-26',true)).toEqual([]);
});
it('renders bounded policy, unavailable open premium and historical close counts without forecast',async()=>{
  const m=await import('./MarketPosturePanel').catch(()=>null);expect(m?.MarketPosturePanel).toBeTypeOf('function');if(!m)return;
  const html=renderToStaticMarkup(<m.MarketPosturePanel result={syntheticMarket()} market={closeMarket()} now={now}/>);
  for(const s of ['试错候选','上限，不是必须满仓','不是可新增仓位','缺少持仓','开盘溢价：不可用','收盘收益','样本 1','正收益 1','非明日预测','研究假设','下一交易日'])expect(html).toContain(s);
  expect(html).not.toContain('2026-10-27');
});
it('T+1 outlook does not turn positive historical samples into continuation evidence',async()=>{
  const m=await import('./market-posture');expect(m.t1Outlook).toBeTypeOf('function');if(!m.t1Outlook)return;
  const input={result:syntheticMarket(),market:closeMarket(),now};
  const outlook=m.t1Outlook(input);
  expect(outlook.judgment).toBe('无法评估');
  expect(outlook.gaps.join(' ')).toContain('行业持续性');
  expect(outlook.gaps.join(' ')).toContain('买点位置');
  expect(outlook.validUntil).toContain('下一交易日开盘');
  expect(m.t1Outlook({...input,stale:true}).judgment).toBe('无法评估');
  const rise=syntheticMarket();rise.data!.days[1]={...rise.data!.days[2],date:'2026-10-23',basketDate:'2026-10-22'};
  expect(m.t1Outlook({...input,result:rise}).judgment).toBe('无法评估');
});
it('T+1 outlook distinguishes verified retreat and mixed evidence without a numeric forecast',async()=>{
  const m=await import('./market-posture');expect(m.t1Outlook).toBeTypeOf('function');if(!m.t1Outlook)return;
  const result=syntheticMarket();result.data!.days[2]={...result.data!.days[1],date:'2026-10-26',basketDate:'2026-10-23',up:30,down:70,breadth:.3,seal:.5,limitUp:5,failedClose:5,supplierU:5,limitDown:12,supplierD:12};
  expect(m.t1Outlook({result,market:closeMarket(),now}).judgment).toBe('缺乏优势');
  const mixed=syntheticMarket();mixed.data!.days[2].coreReturn=0;mixed.data!.days[2].basket[0].return=0;
  expect(m.t1Outlook({result:mixed,market:closeMarket(),now}).judgment).toBe('分歧较大');
});
it('renders a separate T+1 expectation and cancellation conditions on every sector watch',async()=>{
  const {MarketPosturePanel}=await import('./MarketPosturePanel'),market=closeMarket();
  market.components=[{id:'industry',status:'ok',asOf:'20261026',dataMode:'daily_close',rows:[1,2].map(i=>({code:`88000${i}.TI`,name:`行业${i}`,changePct:1,netYi:1}))}];
  const html=renderToStaticMarkup(<MarketPosturePanel result={syntheticMarket()} market={market} now={now}/>);
  for(const text of ['T+1 预期判断 · 无法评估','支持证据','反证','缺口','结论期限','行业持续性','买点位置'])expect(html).toContain(text);
  expect(html.match(/取消观察：/g)).toHaveLength(2);
  for(const text of ['同日口径失效','涨幅或净额转为非正','梯队或核心确认失败','未知仍待核'])expect(html).toContain(text);
});
