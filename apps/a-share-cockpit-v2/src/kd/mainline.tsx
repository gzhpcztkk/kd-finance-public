import { useState, useRef, useEffect } from "react";
import { text, type Row, type Market, type Envelope } from "./model";
import {
  Box,
  Empty,
  Source,
  Status,
  useRead,
  StockRows,
  Percent,
  type Pick,
} from "./shared";
import { Industry, Pools } from "./market";
import {LadderPanel} from './LadderPanel';
export function Mainline({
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
  const [kind, setKind] = useState("01"),
    [query, setQuery] = useState(""),
    [selected, setSelected] = useState<Row | null>(null);
  const boards = useRead<Envelope<Row[]>>(
    `/api/boards?type=${kind}&dir=0&n=${kind === "01" ? 300 : 1000}`,
    refresh,
  );
  const detailsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (selected && window.matchMedia("(max-width:720px)").matches)
      detailsRef.current?.scrollIntoView({
        block: "start",
        behavior: "smooth",
      });
  }, [selected]);
  const stocks = useRead<Envelope<Row[]>>(
    selected
      ? `/api/board-stocks?code=${encodeURIComponent(text(selected.code))}&n=30`
      : null,
    refresh,
  );
  return (
    <>
      <div className="kd-page-heading">
        <div>
          <p className="kd-eyebrow">ROTATION / VERIFY THE LEADERS</p>
          <h1>主线与前排验证</h1>
        </div>
      </div>
      <p className="kd-callout">
        涨幅榜不是龙头认证。板块强度、梯队、核心量价和订单流未齐：仅观察，不授予“可买”。
      </p>
      <div className="kd-grid">
        <Box title="板块发现" kicker="行业 / 概念 · 同口径内比较">
          <div className="kd-toolbar">
            <button
              aria-pressed={kind === "01"}
              onClick={() => {
                setKind("01");
                setSelected(null);
              }}
            >
              行业
            </button>
            <button
              aria-pressed={kind === "02"}
              onClick={() => {
                setKind("02");
                setSelected(null);
              }}
            >
              概念
            </button>
            <input
              aria-label="搜索板块"
              placeholder="搜索板块名称"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <Status {...boards} />
          <div className="kd-scroll-list">
            {boards.data?.data
              .filter((r) => text(r.name).includes(query))
              .map((r, i) => (
                <button
                  className="kd-row kd-click-row"
                  aria-pressed={selected?.code === r.code}
                  key={i}
                  onClick={() => setSelected(r)}
                >
                  <span>
                    {text(r.name)}
                    <small>{text(r.code)}</small>
                  </span>
                  <Percent value={r.pct} />
                </button>
              ))}
          </div>
          <Source meta={boards.data?.meta} />
        </Box>
        <div ref={detailsRef} className="kd-constituents">
          <Box
            title={
              selected
                ? `${text(selected.name)} · 成分研究`
                : "选择板块进入成分研究"
            }
            kicker="最多 30 行 · 点击进入统一详情"
          >
            {selected ? (
              <>
                <Status {...stocks} />
                <StockRows rows={stocks.data?.data || []} onPick={onPick} />
                <Source meta={stocks.data?.meta} />
              </>
            ) : (
              <Empty message="点击左侧 / 上方板块，查看成分股，再进入个股研究。手机与桌面使用同一数据与详情。" />
            )}
          </Box>
        </div>
      </div>
      <div className="kd-grid">
        <Industry market={market} onPick={onPick} refresh={refresh} stale={marketStale}/>
        <Pools market={market} onPick={onPick} stale={marketStale}/>
      </div>
      <LadderPanel market={market} onPick={onPick} refresh={refresh} stale={marketStale}/>
    </>
  );
}
