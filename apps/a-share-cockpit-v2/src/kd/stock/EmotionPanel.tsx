import type { MarketResearchPayload, ResearchResult } from './types';
import { diagnoseEmotion, validEmotionPayload } from './emotion';
import { useResearch } from './readResearch';
import { Status } from '../shared';
import type {Market} from '../model';
import {MarketPosturePanel} from '../MarketPosturePanel';
import {useEvidenceClock} from '../IntradayPanel';

const pct = (v: number | null) => v === null ? '待补齐' : `${(v * 100).toFixed(2)}%`;
const value = (v: number | null) => v === null ? '待补齐' : String(v);
const gaps: Record<string,string> = {
  ST_MEMBERSHIP_UNAVAILABLE:'ST 范围待核验', SUSPENSION_UNAVAILABLE:'停牌数据待补齐',
  DAILY_COVERAGE_INCOMPLETE:'日线数据不完整', NO_TRADE_UNRESOLVED:'无成交状态待核验',
  BREADTH_ZERO_DENOMINATOR:'上涨占比暂不可计算', ACTUAL_LIMITS_INCOMPLETE:'涨跌停价格待补齐',
  SEAL_ZERO_DENOMINATOR:'封板率暂不可计算', LADDER_UNAVAILABLE:'连板数据待补齐',
  UP_POOL_CONFLICT:'涨停统计不一致', DOWN_POOL_CONFLICT:'跌停统计不一致',
  PRIOR_BASKET_UNAVAILABLE:'前日强势股表现待核验', SELECTED_RETURN_MISSING:'部分强势股收益缺失',
  RETURN_PRICE_CONFLICT:'涨跌幅与价格不一致',
};

export function EmotionContent({result, stale=false}:{result?:ResearchResult<MarketResearchPayload>;stale?:boolean}) {
  const diagnostic = diagnoseEmotion(result);
  const payload = result?.data && validEmotionPayload(result.data) ? result.data : null;
  const old = stale || result?.provenance?.stale === true;
  const pending = old || diagnostic.gaps.length > 0;
  const mixed = !pending && diagnostic.cycle === '证据不足';
  const latest = payload?.days.at(-1);
  return <section className="kd-box">
    <header className="kd-box-head"><h2>收盘三日情绪 · {old ? '旧快照，待更新' : pending ? '暂不能判断' : mixed ? '信号混合' : diagnostic.cycle}</h2><span>{latest?.date ?? '日期待核验'}</span></header>
    <p className="kd-muted">近三个完成交易日 · 沪深京非 ST A 股 · 非盘中信号</p>
    {!payload ? <p className="kd-warning">三日数据暂未齐全，请稍后刷新。可先查看全 A 涨跌与指数；数据缺失不代表市场平静。</p> : <>
      {pending && <p className="kd-warning">{old ? '当前为上次快照，不代表最新状态。' : '部分指标尚未核验，暂不判断情绪周期。'}已取得的逐日数据保留如下。</p>}
      {mixed && <p className="kd-warning">数据已齐全，但指标方向不一致，暂不归类为上升、分歧、修复或退潮。</p>}
      {(result?.state === 'conflict' || result?.verification === 'conflict') && <p className="kd-warning">数据存在冲突，暂不用于确认结论。</p>}
      {payload.days.length < 3 && <p className="kd-warning">已取得 {payload.days.length} / 3 个交易日，仍有日期缺失。</p>}
      {payload.days.map(day => <details key={day.date} open={day === latest}>
        <summary>{day.date} · {day.complete ? '数据齐全' : '部分待核验'} · 上涨占比 {day.gaps.includes('ST_MEMBERSHIP_UNAVAILABLE') ? '范围待核验' : pct(day.breadth)}</summary>
        <p>全 A：涨 {day.allA.up} / 跌 {day.allA.down} / 平 {day.allA.flat} · 停牌 {day.allA.suspended} · 缺失 {day.allA.missing}</p>
        {!day.gaps.includes('ST_MEMBERSHIP_UNAVAILABLE') && <p>非 ST：收盘涨停 {value(day.limitUp)} · 收盘跌停 {value(day.limitDown)} · 最高连板 {value(day.height)}<br/>封板率 {pct(day.seal)} · 触及涨停但收盘未封 {value(day.failedClose)}</p>}
        {day.gaps.length > 0 && <p className="kd-warning">{day.gaps.map(g => gaps[g] ?? '部分指标待核验').join('；')}。</p>}
        <details><summary>前日强势股次日表现 · {pct(day.coreReturn)}</summary>
          <p>预选日期 {day.basketDate ?? '待核验'} · 实际 {day.basket.length} 只（上限 5 只）；按前日连板高度选取，等权统计，缺失收益不补零。</p>
          {day.basket.length > 0 && <ul>{day.basket.map(b => <li key={b.code}>{b.code} · 前日 {b.height} 连板 · {pct(b.return)}</li>)}</ul>}
        </details>
      </details>)}
      {!pending && <><p>{diagnostic.supporting.join(' ')}</p><p className="kd-muted">{diagnostic.refuting.join(' ')}</p></>}
    </>}
    {!pending && diagnostic.cycle === '退潮' && <p className="kd-warning">空仓/降仓，管住手。实际决策由 KD 作出。</p>}
    <p className="kd-muted">仅作研究参考，不构成交易许可。</p>
  </section>;
}
export function EmotionPanel({refresh=0,market,marketStale=false,onSelectIndustry}:{refresh?:number;market?:Market;marketStale?:boolean;onSelectIndustry?:(code:string)=>void}) {
  const read = useResearch<MarketResearchPayload>('/api/research-market?days=3', refresh);
  const now=useEvidenceClock(market);
  return <><Status {...read}/><MarketPosturePanel result={read.data} stale={read.stale} market={market} marketStale={marketStale} now={now} onSelectIndustry={onSelectIndustry}/><EmotionContent result={read.data} stale={read.stale}/></>;
}
