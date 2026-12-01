import { useEffect, useState } from 'react';
import { Box } from './shared';
import { formatTime, type Market } from './model';
import { intradayView, nextEvidenceCheck } from './intraday';

/** Local expiry only: never polls any data endpoint. */
export function useEvidenceClock(market?:Market) {
  const [now,setNow]=useState(Date.now);
  useEffect(()=>{
    let timer:number;
    const update=()=>{const current=Date.now();setNow(current);window.clearTimeout(timer);timer=window.setTimeout(update,Math.max(1,nextEvidenceCheck(market,current)-current));};
    update();
    window.addEventListener('focus',update);document.addEventListener('visibilitychange',update);
    return ()=>{window.clearTimeout(timer);window.removeEventListener('focus',update);document.removeEventListener('visibilitychange',update);};
  },[market]);
  return now;
}
export function IntradayContent({market,now,stale=false}:{market?:Market;now:number;stale?:boolean}) {
  const v=intradayView(market,now,stale),r=v.metrics;
  return <Box title={`今日盘中情绪 · ${v.label}`} kicker="广度 × 指数">
    <p className="kd-muted">沪深京全 A（含 ST）· 仅反映盘中强弱，不等同于三日情绪周期</p>
    {r ? <>
      <p>上涨占比 <strong>{(r.breadthRatio*100).toFixed(2)}%</strong> · 涨 {r.up} / 跌 {r.down}<br/>三大指数：涨 {r.indexUp} / 跌 {r.indexDown} / 平 {r.indexFlat}</p>
      <p className="kd-muted">行情时刻：{formatTime(v.asOf)} 至 {formatTime(v.latestAsOf)}<br/>不同股票分批核验，非同秒快照。</p>
    </> : <p className="kd-warning">{v.label==='午间暂停'?'午休期间不延续盘中强弱结论。':v.label==='非盘中时段'||v.label==='非连续交易时段'?'当前不处于连续交易时段，请区分竞价、收盘与盘中数据。':'当前数据尚未通过时间或完整性核验，或本次刷新尚未完成；请刷新后核对。'}</p>}
    <details><summary>判断口径与限制</summary><p>上涨占比超过 50%，且至少两个指数上涨时为偏强；低于 50%，且至少两个指数下跌时为偏弱；其他组合为信号混合。平盘与无成交不计入上涨占比分母。</p><p>仅使用完整覆盖且行情时刻相差不超过 120 秒的数据，超时自动降级；观察池、未核验资金流不参与判断。不构成交易许可。</p></details>
  </Box>;
}
export function IntradayPanel({market,stale=false}:{market?:Market;stale?:boolean}) {
  return <IntradayContent market={market} stale={stale} now={useEvidenceClock(market)}/>;
}
