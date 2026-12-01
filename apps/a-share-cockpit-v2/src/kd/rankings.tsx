import { useState } from "react";
import { Spark } from "@/components/dash/Spark";
import { displayNumber as num, text, type Envelope, type Row } from "./model";
import { Box, Source, Status, useRead, Percent, type Pick } from "./shared";

export function rankingPath(kind: string, asc: string): string {
  if (kind === "moneyflow") return "/api/moneyflow?n=30";
  if (kind === "board-flow") return "/api/board-flow?n=20";
  return `/api/rank?sort=${kind}&asc=${asc}&n=30`;
}
export function Rankings({
  refresh,
  onPick,
}: {
  refresh: number;
  onPick: Pick;
}) {
  const [kind, setKind] = useState("changepercent"),
    [asc, setAsc] = useState("0");
  const result = useRead<Envelope<Row[]>>(rankingPath(kind, asc), refresh);
  return (
    <Box title="排行与资金流" kicker="研究线索 · 非主力意图认证">
      <div className="kd-toolbar">
        {[
          ["changepercent", "涨跌幅"],
          ["amount", "成交额"],
          ["turnoverratio", "换手率"],
          ["moneyflow", "个股资金"],
          ["board-flow", "板块资金"],
        ].map(([key, label]) => (
          <button
            key={key}
            aria-pressed={kind === key}
            onClick={() => setKind(key)}
          >
            {label}
          </button>
        ))}
        {!kind.includes("flow") && (
          <select
            aria-label="排行榜排序方向"
            value={asc}
            onChange={(e) => setAsc(e.target.value)}
          >
            <option value="0">从高到低</option>
            <option value="1">从低到高</option>
          </select>
        )}
      </div>
      <Status {...result} />
      <p className="kd-muted">
        涨幅、成交额与资金口径分列；不从排名自动认定龙头。成交额可能为估算值。
      </p>
      {result.data?.data.map((r, i) =>
        kind === "board-flow" ? (
          <div className="kd-row" key={i}>
            <span>
              {text(r.name)}
              <small>{text(r.code)}</small>
            </span>
            <span>
              净额 {num(r.netIn)} 元
              {Array.isArray(r.points) && r.points.length > 1 ? (
                <Spark
                  points={(r.points as { t: string; v: number }[]).map((p) => ({
                    t: p.t,
                    p: p.v,
                  }))}
                  prec={null}
                  width={160}
                  height={45}
                />
              ) : (
                <small>分钟资金路径不可用</small>
              )}
            </span>
          </div>
        ) : (
          <button
            className="kd-row kd-click-row"
            key={i}
            onClick={() => onPick(text(r.symbol || r.code), text(r.name))}
          >
            <span>
              {text(r.name)}
              <small>
                {text(r.symbol || r.code)} ·{" "}
                {r.time ? text(r.time) : "行情时间未核验"}
              </small>
            </span>
            <span>
              {num(r.price)} <Percent value={r.pct} />
              <small>
                {kind === "moneyflow"
                  ? `净流入 ${num(r.netIn)} 元`
                  : `成交额 ${num(r.amount)} 元 · 换手 ${num(r.turnover)}%`}
              </small>
            </span>
          </button>
        ),
      )}
      <Source meta={result.data?.meta} />
    </Box>
  );
}
