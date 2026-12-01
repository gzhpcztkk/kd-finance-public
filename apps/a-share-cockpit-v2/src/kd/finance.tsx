import { useState } from "react";
import { Search } from "./detail";
import {
  moneyYi,
  displayNumber as num,
  text,
  type Row,
  type Envelope,
} from "./model";
import { Box, Source, Status, useRead, type Pick } from "./shared";
export function FinanceResearch({
  refresh,
  onPick,
}: {
  refresh: number;
  onPick: Pick;
}) {
  const [tab, setTab] = useState("company"),
    [period, setPeriod] = useState("");
  const query = period ? `?period=${encodeURIComponent(period)}` : "";
  const result = useRead<Envelope<Row>>(
    tab === "company"
      ? null
      : `/api/${tab === "forecast" ? "finance-forecast" : "finance-board"}${query}`,
    refresh,
  );
  const data = result.data?.data;
  const rows = (
    Array.isArray(
      data?.[
        tab === "calendar"
          ? "calendar"
          : tab === "forecast"
            ? "items"
            : "stocks"
      ],
    )
      ? data?.[
          tab === "calendar"
            ? "calendar"
            : tab === "forecast"
              ? "items"
              : "stocks"
        ]
      : []
  ) as Row[];
  return (
    <Box title="财报与公司研究" kicker="公开财务 · 报告期优先于抓取时间">
      <div className="kd-toolbar">
        {[
          ["company", "公司研究"],
          ["board", "财报总榜"],
          ["forecast", "业绩预告"],
          ["calendar", "披露日历"],
        ].map(([key, label]) => (
          <button
            key={key}
            aria-pressed={tab === key}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
        {tab !== "company" && (
          <select
            aria-label="财报报告期"
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
          >
            <option value="">默认报告期（以返回日期为准）</option>
            {["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31"].map(
              (p) => (
                <option key={p}>{p}</option>
              ),
            )}
          </select>
        )}
      </div>
      {tab === "company" ? (
        <>
          <Search onPick={onPick} />
          <p>
            选择公司后展开财务：营收、利润、利润率、负债、每股经营现金流和主营构成。原始财务金额按元展示；未知不补零。
          </p>
          <div className="kd-chips">
            {[
              ["sh600519", "贵州茅台"],
              ["sh600036", "招商银行"],
              ["sz000333", "美的集团"],
            ].map(([code, name]) => (
              <button key={code} onClick={() => onPick(code, name)}>
                {name} · {code}
              </button>
            ))}
          </div>
        </>
      ) : (
        <>
          <Status {...result} />
          <p className="kd-muted">
            报告期：{text(data?.period)}。行业汇总仅包含已披露 /
            盈利样本，不能当作全市场行业广度。
          </p>
          {rows.slice(0, 80).map((r, i) => (
            <button
              className="kd-row kd-click-row"
              key={i}
              onClick={() => onPick(text(r.code), text(r.name))}
            >
              <span>
                {text(r.name)}
                <small>
                  {text(r.code)} · {text(r.industry || r.type || r.period)}
                </small>
              </span>
              <span>
                {tab === "calendar"
                  ? text(r.date)
                  : tab === "forecast"
                    ? `${num(r.yoyLow)}% ~ ${num(r.yoyHigh)}%`
                    : `净利 ${moneyYi(r.netProfit)}`}
                <small>
                  {tab === "board"
                    ? `利润同比 ${num(r.profitYoY)}% · ROE ${num(r.roe)}%`
                    : text(r.date)}
                </small>
              </span>
            </button>
          ))}
          <Source meta={result.data?.meta} />
        </>
      )}
    </Box>
  );
}
