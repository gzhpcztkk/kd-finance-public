/** Synthetic test data only; no source reads or test registration side effects. */
import type { MarketResearchPayload, ResearchResult } from './types';
export function syntheticMarket(): ResearchResult<MarketResearchPayload> {
  const values=[
    {date:'2026-10-22',breadth:.60,seal:.80,limitDown:5,height:4,coreReturn:.01},
    {date:'2026-10-23',breadth:.40,seal:.60,limitDown:10,height:3,coreReturn:-.02},
    {date:'2026-10-26',breadth:.55,seal:.70,limitDown:8,height:3,coreReturn:.01},
  ];
  const universeId='cn-a-non-st-daily-membership-v1', expectedDates=values.map(d=>d.date);
  const days=values.map((d,i)=>{
    const up=Math.round(d.breadth*100),down=100-up;
    const counts={total:100,covered:100,up,down,flat:0,suspended:0,noTrade:0,missing:0};
    return {...counts,allA:{...counts},...d,universeId,complete:true,limitUp:Math.round(d.seal*10),failedClose:10-Math.round(d.seal*10),basketDate:i?expectedDates[i-1]:'2026-10-21',basket:[{code:'sh600001',height:i?values[i-1].height:4,return:d.coreReturn}],supplierU:Math.round(d.seal*10),supplierD:d.limitDown,supplierZ:5,downVerifiedCodes:[],upVerified:[],gaps:[]};
  });
  return {ok:true,schemaVersion:1,code:null,state:'ok',data:{universeId,expectedDates,priorDate:'2026-10-21',days},provenance:{dataset:'market',frequency:'daily',universeId,timestampPrecision:'trade_date',provider:'Tushare',channel:'tushare-emotion',upstreamOrigin:null,methodologyVersion:'non-st-actual-limits-prior-basket-v3',tradeDate:expectedDates[2],asOf:expectedDates[2],fetchedAt:'2026-10-26T17:00:00+08:00',dataMode:'latest_close',stale:false,unit:'ratio',adjustment:'none',expected:3,received:3,complete:true},attempts:[],verification:'single_origin'};
}
