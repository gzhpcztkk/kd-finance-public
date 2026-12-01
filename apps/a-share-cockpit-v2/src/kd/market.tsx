import { useRef, useState } from 'react';
import {
  formatTime,
  statusLabel,
  staleLabel,
  displayNumber as num,
  text,
  modeLabel,
  poolCount,
  type Market,
} from "./model";
import { Box, Empty, Source, Percent, type Pick } from "./shared";
import { News } from "./news";
import { ResearchHealth } from "./stock/SourcePanel";
import { EmotionPanel } from "./stock/EmotionPanel";
import { IntradayPanel, useEvidenceClock } from './IntradayPanel';
import { poolQuoteView } from './intraday';
import { IndustryPanel as Industry } from './IndustryPanel';
import { LadderPanel } from './LadderPanel';
export { Industry };
function c(m: Market | undefined, id: string) {
  return m?.components.find((x) => x.id === id);
}
export function Indices({ market, onPick }: { market?: Market; onPick: Pick }) {
  const source = c(market, "quotes");
  return (
    <Box title="市场温度" kicker="主要指数 · 非实时保证">
      <div className="kd-indices">
        {source?.rows
          ?.filter((r) => r.kind === "index")
          .map((r) => (
            <button
              key={text(r.code)}
              className="kd-index"
              onClick={() => onPick(text(r.code), text(r.name))}
            >
              <span>{text(r.name)}</span>
              <strong>{num(r.price)}</strong>
              <Percent value={r.changePct} />
              <small>{formatTime(r.asOf)}</small>
            </button>
          ))}
      </div>
      {!source?.rows?.length && <Empty />}
      <Source component={source} />
    </Box>
  );
}
export function Breadth({ market }: { market?: Market }) {
  const source = c(market, "breadth"),
    r = source?.rows?.[0];
  const fields = [
    ["up", "上涨"],
    ["down", "下跌"],
    ["flat", "平盘"],
    ["noTrade", "无成交"],
    ["missing", "缺失"],
  ];
  return (
    <Box title="全 A 市场广度" kicker="沪 · 深 · 京">
      <div className="kd-stat-heading">
        <strong>{num(r?.total, 0)}</strong>
        <span>名册总数 / {num(r?.covered, 0)} 已覆盖</span>
      </div>
      {r && (
        <div className="kd-breadth-bar" aria-label="涨跌分布">
          {fields.map(([key, label]) => (
            <span
              key={key}
              className={`breadth-${key}`}
              title={`${label} ${text(r[key])}`}
              style={{
                flex: typeof r[key] === "number" ? (r[key] as number) : 0,
              }}
            />
          ))}
        </div>
      )}
      <div className="kd-breadth-legend">
        {fields.map(([key, label]) => (
          <span key={key}>
            <i className={`breadth-${key}`} />
            {label}
            <b>{num(r?.[key], 0)}</b>
          </span>
        ))}
      </div>
      <p className="kd-muted">
        五类互斥；无成交不等于停牌。成交额 / 量能比较：当前接口未覆盖，不填零。
      </p>
      <Source component={source} />
    </Box>
  );
}
export function Pools({ market, onPick, stale=false }: { market?: Market; onPick: Pick; stale?: boolean }) {
  const now=useEvidenceClock(market);
  return (
    <Box title="情绪观察池" kicker="供应商口径 · 非交易所统一全量">
      <div className="kd-pools">
        {["limit_up", "limit_down", "failed_board"].map((id, i) => {
          const s = c(market, id);
          const quote=poolQuoteView(s,market,now,stale);
          return (
            <div key={id}>
              <span>{["涨停", "跌停", "炸板"][i]}</span>
              <strong className={i === 0 ? "kd-up" : i === 1 ? "kd-down" : ""}>
                {num(poolCount(s), 0)}
              </strong>
              <small>名单日期：{formatTime(s?.asOf)}</small>
              <small className="kd-muted">整池更新时刻未核验{stale || s?.stale ? ' · 上次快照' : ''}</small>
              <p className="kd-muted">成分股报价：{quote.label}<br/>已核 {quote.verified} / {quote.expected ?? '—'} 只</p>
              {quote.minTime && <small>{formatTime(quote.minTime)}<br/>至 {formatTime(quote.maxTime)}</small>}
              <details>
                <summary>查看名单</summary>
                {s?.rows?.map((r, j) => (
                  <button
                    className="kd-row"
                    key={`${text(r.code)}-${j}`}
                    onClick={() => onPick(text(r.code), text(r.name))}
                  >
                    <span>
                      {text(r.name)} <small>{text(r.code)}</small>
                      <small>报价时刻：{formatTime(r.quoteAsOf)}{quote.label!=='报价已核验' && ' · 以整体核验状态为准'}</small>
                    </span>
                    <Percent value={r.changePct} />
                  </button>
                ))}
                {!s?.rows?.length && (
                  <Empty message="名单未返回，不能推断为零。" />
                )}
              </details>
              <Source component={s} />
            </div>
          );
        })}
      </div>
      <p className="kd-muted">
        成分股报价时间不证明名单实时完整，也不证明仍在涨跌停；整池更新时刻未核验，不参与今日盘中强弱判断。
      </p>
    </Box>
  );
}
export function Health({ market, refresh = 0 }: { market?: Market; refresh?: number }) {
  return (
    <Box title="证据台账" kicker="数据健康 ≠ 服务构建成功">
      {market?.components.map((s) => (
        <div className="kd-health-row" key={s.id}>
          <div className="kd-row">
            <span>{s.label || s.id}</span>
            <span
              className={
                s.status === "ok" && s.stale === false ? "kd-muted" : "kd-amber"
              }
            >
              {statusLabel(s.status)} · {modeLabel(s.dataMode)} ·{" "}
              {staleLabel(s.stale)}
            </span>
          </div>
          <Source component={s} />
        </div>
      ))}
      {!market?.components.length && (
        <Empty message="市场接口尚无可核实组件。健康检查服务的成功不代表行情完整。" />
      )}
      <ResearchHealth refresh={refresh} />
    </Box>
  );
}
export function Overview({
  market,
  refresh,
  onPick,
  marketStale=false,
}: {
  market?: Market;
  refresh: number;
  onPick: Pick;
  marketStale?: boolean;
}) {
  const [selectionRequest,setSelectionRequest]=useState<{code:string;revision:number}>();
  const industryRef=useRef<HTMLDivElement>(null);
  const selectIndustry=(code:string)=>{
    setSelectionRequest(previous=>({code,revision:(previous?.revision??0)+1}));
    industryRef.current?.scrollIntoView({block:'start',behavior:'smooth'});
    industryRef.current?.focus({preventScroll:true});
  };
  return (
    <>
      <div className="kd-page-heading">
        <div>
          <p className="kd-eyebrow">MARKET / EVIDENCE FIRST</p>
          <h1>先看全局，再找机会</h1>
        </div>
        <span className="kd-pill">只读研究 · 不执行交易</span>
      </div>
      <Indices market={market} onPick={onPick} />
      <div className="kd-grid">
        <div className="kd-stack">
          <Breadth market={market} />
          <IntradayPanel market={market} stale={marketStale}/>
          <EmotionPanel refresh={refresh} market={market} marketStale={marketStale} onSelectIndustry={selectIndustry}/>
          <Pools market={market} onPick={onPick} stale={marketStale}/>
          <LadderPanel market={market} onPick={onPick} refresh={refresh} stale={marketStale}/>
          <div ref={industryRef} tabIndex={-1} aria-label="板块资金与成分研究"><Industry market={market} onPick={onPick} refresh={refresh} stale={marketStale} selectionRequest={selectionRequest}/></div>
        </div>
        <div className="kd-stack">
          <News refresh={refresh} compact />
          <Health market={market} refresh={refresh} />
        </div>
      </div>
    </>
  );
}
