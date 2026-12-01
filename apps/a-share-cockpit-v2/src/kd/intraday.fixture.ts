import type { Market } from './model';
export const intradayNow = Date.parse('2026-10-27T10:00:00+08:00');
/** Synthetic data for tests, never used by production components. */
export function intradayFixture(): Market {
  return {
    calendar:{status:'ok',date:'20261027',session:'20261027',isOpen:true},
    intraday:{version:'intraday-breadth-index-v1',state:'ok',label:'偏强',
      tradeDate:'2026-10-27',checkedAt:'2026-10-27T10:00:00+08:00',
      asOf:'2026-10-27T09:59:30+08:00',latestAsOf:'2026-10-27T09:59:55+08:00',reasons:[],
      metrics:{up:60,down:30,flat:5,noTrade:5,total:100,breadthRatio:2/3,indexUp:2,indexDown:1,indexFlat:0}},
    components:[{id:'limit_up',status:'ok',asOf:'20261027',dataMode:'session_date_verified',stale:null,
      total:1,coverage:{expected:1,received:1,complete:true},rows:[{code:'600000',name:'测试股',quoteAsOf:'2026-10-27T09:59:30+08:00',quoteStatus:'verified'}],
      quoteVerification:{state:'verified',expected:1,verified:1,minTime:'2026-10-27T09:59:30+08:00',maxTime:'2026-10-27T09:59:30+08:00'}}],
  };
}
