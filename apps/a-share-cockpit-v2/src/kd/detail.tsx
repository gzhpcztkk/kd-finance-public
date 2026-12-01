import { useEffect, useState } from "react";
import { Spark } from "@/components/dash/Spark";
import {
  normalizeCode,
  detailRequests,
  formatTime,
  displayNumber as num,
  text,
  type Row,
  type Envelope,
} from "./model";
import {
  Empty,
  Source,
  Status,
  useRead,
  StockRows,
  Percent,
  type Pick,
} from "./shared";
import { FinanceContent } from "./stock/FinancePanel";
export function Search({ onPick }: { onPick: Pick }) {
  const [query, setQuery] = useState(""),
    [search, setSearch] = useState("");
  const result = useRead<Envelope<Row[]>>(
    search ? `/api/stock-search?q=${encodeURIComponent(search)}` : null,
  );
  return (
    <div className="kd-stock-search">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (/^(sh|sz|bj)?\d{6}$/i.test(query.trim()))
            onPick(normalizeCode(query.trim()));
          else setSearch(query.trim());
        }}
      >
        <input
          aria-label="搜索股票代码或名称"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="股票代码 / 名称"
        />
        <button type="submit">搜索</button>
      </form>
      <Status {...result} />
      {result.data?.data.length === 0 && (
        <p className="kd-muted">没有匹配结果，请改用六位证券代码。</p>
      )}
      {result.data?.data.length ? (
        <div className="kd-search-results">
          <StockRows
            rows={result.data.data.slice(0, 15)}
            onPick={(code, name) => {
              onPick(code, name);
              setSearch("");
            }}
          />
        </div>
      ) : null}
    </div>
  );
}
export function Detail({
  code,
  name,
  onClose,
  refresh,
  manageFocus = true,
  identityWarning,
  stockIdentityVerified = false,
}: {
  code: string;
  name?: string;
  onClose: () => void;
  refresh: number;
  manageFocus?: boolean;
  identityWarning?: string;
  stockIdentityVerified?: boolean;
}) {
  const paths = detailRequests(code),
    normalized = paths.normalized;
  const quote = useRead<Envelope<Record<string, Row>>>(paths.quote, refresh);
  const minute = useRead<
    Envelope<{
      prec: number | null;
      points: { t: string; p: number }[];
      source?: string;
      time?: string;
    }>
  >(paths.minute, refresh);
  const [showFinance, setShowFinance] = useState(false);
  const finance = useRead<Envelope<Row>>(
    showFinance && stockIdentityVerified
      ? `/api/finance-main?code=${encodeURIComponent(normalized)}`
      : null,
    refresh,
  );
  const q = quote.data?.data[normalized];
  useEffect(() => {
    if (!manageFocus) return;
    const previous = document.activeElement as HTMLElement;
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", key);
    document.getElementById("kd-detail-title")?.focus();
    return () => {
      document.removeEventListener("keydown", key);
      previous?.focus();
    };
  }, [onClose, manageFocus]);
  return (
    <div className="kd-detail-backdrop">
      <section
        className="kd-detail"
        role="dialog"
        aria-modal="true"
        aria-labelledby="kd-detail-title"
      >
        <header>
          <div>
            <p className="kd-eyebrow">UNIFIED RESEARCH</p>
            <h2 id="kd-detail-title" tabIndex={-1}>
              {text(q?.name || name || normalized)} <small>{normalized}</small>
            </h2>
          </div>
          <button onClick={onClose} aria-label="关闭详情并返回列表">
            返回 ×
          </button>
        </header>
        <div className="kd-detail-body">
          {identityWarning && <p className="kd-warning" role="alert">{identityWarning}</p>}
          <Status {...quote} />
          <div className="kd-detail-price">
            <strong>{num(q?.price)}</strong>
            <Percent value={q?.pct} />
          </div>
          <p className="kd-muted">
            原始行情时间：{formatTime(q?.time)}
            。行情时间未知时，不能宣称实时。
          </p>
          <Source meta={quote.data?.meta} />
          <h3>分钟价格路径</h3>
          <Status {...minute} />
          {minute.data?.data.points.length ? (
            <>
              <Spark
                session={paths.session}
                points={minute.data.data.points}
                prec={minute.data.data.prec}
                width={600}
                height={190}
                fluid
                emptyLabel="分时暂不可用"
              />
              <p className="kd-muted">
                昨收基准：{num(minute.data.data.prec)}{" "}
                {minute.data.data.prec == null
                  ? "未核验 · 中性曲线，不推算涨跌"
                  : ""}
              </p>
            </>
          ) : (
            <Empty message="分钟曲线未返回；不伪造趋势。" />
          )}
          <Source meta={minute.data?.meta} />
          {stockIdentityVerified ? (
            <div className="kd-detail-checklist">
              <h3>18 维研究资格：待验证</h3>
              {[
                ["已通过", "仅已返回的价格 / 分钟事实；不等于通过交易模型。"],
                [
                  "待验证",
                  "市场与板块、前排角色、成交量、缠论、威科夫、订单流、公告、财务、风险收益及其余模型维度。",
                ],
                [
                  "未通过 / 拒绝",
                  "数据缺失时不授予可买；结构破坏或量价不配合则拒绝。",
                ],
                [
                  "买入触发",
                  "完整模型硬标准通过，结构清晰且计划净 2R；当前未满足核验。",
                ],
                ["结构止损", "待确认有效结构价，不使用任意百分比替代。"],
                [
                  "333-small / 仓位",
                  "执行可行性未认证；正常资金模式，实际账户未知，不生成下单建议。",
                ],
              ].map(([label, content]) => (
                <p key={label}>
                  <b>{label}：</b>
                  {content}
                </p>
              ))}
            </div>
          ) : (
            <p className="kd-callout">
              跨市场 / 指数价格观察：不将 A 股个股 18
              维模型或公司财报资格迁移到本品种。
            </p>
          )}
          {stockIdentityVerified && (
            <button
              className="kd-primary"
              onClick={() => setShowFinance((v) => !v)}
            >
              {showFinance ? "收起公司财报" : "查看公司财报与业务构成"}
            </button>
          )}
          {showFinance && (
            <>
              <Status {...finance} />
              <Source meta={finance.data?.meta} />
              {finance.data?.data && <FinanceContent data={finance.data.data} />}
            </>
          )}
          <p className="kd-callout">
            未获取完整证据，不生成交易许可。
          </p>
        </div>
      </section>
    </div>
  );
}
