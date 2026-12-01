import { useState } from "react";
import { Link } from "react-router";
import { CHAINS, INDICES, COMMODITIES, FOREX } from "@/config/dashboard";
import {
  formatTime,
  displayNumber as num,
  text,
  type Row,
  type Envelope,
} from "./model";
import { Box, Source, Status, useRead, Percent, type Pick } from "./shared";
import { FinanceResearch } from "./finance";
import { Rankings } from "./rankings";
function QuoteBatch({
  kind,
  refresh,
  onPick,
}: {
  kind: string;
  refresh: number;
  onPick: Pick;
}) {
  const defs = kind === "commodities" ? COMMODITIES : [...INDICES, ...FOREX];
  const path = kind === "commodities" ? "/api/futures" : "/api/quotes";
  const data = useRead<Envelope<Record<string, Row>>>(
    `${path}?${kind === "commodities" ? "list" : "codes"}=${defs.map((x) => x.code).join(",")}`,
    refresh,
  );
  return (
    <Box
      title={kind === "commodities" ? "大宗商品报价" : "全球指数、ETF与外汇"}
      kicker="原始提供方时间保留"
    >
      <Status {...data} />
      {defs.map((d) => {
        const r = data.data?.data[d.code];
        return (
          <button
            className="kd-row kd-click-row"
            key={d.code}
            onClick={() => onPick(d.code, d.label)}
          >
            <span>
              {d.label}
              {"unit" in d && <small>{d.unit}</small>}
              <small>{formatTime(r?.time)}</small>
            </span>
            <span>
              {num(r?.price)} <Percent value={r?.pct} />
            </span>
          </button>
        );
      })}
      <Source meta={data.data?.meta} />
    </Box>
  );
}
function Treasuries({ refresh }: { refresh: number }) {
  const data = useRead<Envelope<Row[]>>("/api/treasuries", refresh);
  return (
    <Box title="美国国债收益率" kicker="注意报价时间 / 历史口径">
      <Status {...data} />
      {data.data?.data.map((r, i) => (
        <div className="kd-row" key={i}>
          <span>
            {text(r.name || r.symbol)}
            <small>{formatTime(r.time)}</small>
          </span>
          <span>
            {num(r.yield, 3)}% <small>变动 {num(r.change, 3)} 个百分点</small>
          </span>
        </div>
      ))}
      <Source meta={data.data?.meta} />
    </Box>
  );
}
function Chains({ onPick }: { onPick: Pick }) {
  const [selected, setSelected] = useState(CHAINS[0].id);
  const chain = CHAINS.find((c) => c.id === selected)!;
  return (
    <Box title="产业链研究地图" kicker="只读静态映射 · 待核验">
      <select
        aria-label="产业链"
        value={selected}
        onChange={(e) => setSelected(e.target.value)}
      >
        {CHAINS.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name}
          </option>
        ))}
      </select>
      <p className="kd-warning">
        静态分类并非当前经营验证、板块主线或龙头证据；不提供编辑、付费查询与写操作。
      </p>
      {chain.segments.map((s) => (
        <section className="kd-chain" key={s.name}>
          <h3>{s.name}</h3>
          <p>{s.desc}</p>
          <div className="kd-chips">
            {s.stocks.map((stock) => (
              <button
                key={stock.code}
                onClick={() => onPick(stock.code, stock.name)}
              >
                {stock.name} <small>{stock.code}</small>
              </button>
            ))}
          </div>
        </section>
      ))}
    </Box>
  );
}
function Unavailable({
  path,
  refresh,
  title,
}: {
  path: string;
  refresh: number;
  title: string;
}) {
  const result = useRead<Envelope<unknown>>(path, refresh);
  return (
    <Box title={title} kicker="原功能入口保留">
      <Status {...result} />
      <p className="kd-warning">
        本地私有只读网关未接通此研究源。不提供账户、API Key
        输入或外部调用。不可用不等于零或无风险。
      </p>
      <Source meta={result.data?.meta} />
    </Box>
  );
}
export function Research({
  refresh,
  onPick,
  initial = "global",
}: {
  refresh: number;
  onPick: Pick;
  initial?: string;
}) {
  const [tab, setTab] = useState(initial);
  return (
    <>
      <div className="kd-page-heading">
        <div>
          <p className="kd-eyebrow">RESEARCH / READ ONLY</p>
          <h1>跨市场与公司研究</h1>
        </div>
      </div>
      <div className="kd-toolbar kd-tabs">
        {[
          ["global", "全球"],
          ["commodities", "商品"],
          ["treasuries", "美债"],
          ["chains", "产业链"],
          ["finance", "财报"],
          ["rankings", "排行资金"],
          ["ai", "AI 观察"],
          ["gold", "黄金"],
        ].map(([key, label]) => (
          <button
            key={key}
            aria-pressed={tab === key}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "global" || tab === "commodities" ? (
        <QuoteBatch kind={tab} refresh={refresh} onPick={onPick} />
      ) : tab === "treasuries" ? (
        <Treasuries refresh={refresh} />
      ) : tab === "chains" ? (
        <Chains onPick={onPick} />
      ) : tab === "finance" ? (
        <FinanceResearch refresh={refresh} onPick={onPick} />
      ) : tab === "rankings" ? (
        <Rankings refresh={refresh} onPick={onPick} />
      ) : (
        <Unavailable
          refresh={refresh}
          path={tab === "ai" ? "/api/ai-infra" : "/api/gold"}
          title={tab === "ai" ? "AI 观察" : "黄金观察"}
        />
      )}
      <div className="kd-secondary">
        <span>原入口</span>
        <Link to="/goods">商品价格</Link>
        <Link to="/fin">财报窗口</Link>
        <Link to="/ai">AI 观察</Link>
        <Link to="/gold">黄金观察</Link>
      </div>
    </>
  );
}
