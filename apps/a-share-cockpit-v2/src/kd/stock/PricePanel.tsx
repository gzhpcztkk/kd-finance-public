import { useState } from "react";
import { Spark } from "@/components/dash/Spark";
import { Source, Status } from "../shared";
import { detailRequests, type Envelope } from "../model";
import { derivePriceMetrics, type PriceMetrics } from "./metrics";
import { ProvenanceNote, ResultNote } from "./panelShared";
import { finite, number, orderedDates, priceMetrics, scaleY } from "./chartgeometry";
import type { Bar, PricesPayload, Provenance, ResearchResult } from "./types";

export interface MinutePayload { prec: number | null; points: { t: string; p: number }[]; source?: string; time?: string }
type MinuteRead = { data?: Envelope<MinutePayload>; loading: boolean; error?: string; stale?: boolean };
const validOHLC = (bar: Bar) => [bar.open, bar.high, bar.low, bar.close].every(value => finite(value) && value > 0) &&
  bar.high! >= Math.max(bar.open!, bar.close!) && bar.low! <= Math.min(bar.open!, bar.close!) && bar.high! >= bar.low!;

export function PriceSummary({ result, metrics }: { result?: ResearchResult<PricesPayload>; metrics?: PriceMetrics }) {
  const last = result?.data?.bars.at(-1);
  return <div className="kd-stock-metrics">
    <div><span>日线日期 / 收盘 CNY</span><strong>{last?.date ?? "未核验"} / {number(last?.close)}</strong></div>
    <div><span>成交量（手）</span><strong>{number(last?.volumeHands)}</strong></div>
    <div><span>MAV5 / MAV60（手）</span><strong>{number(metrics?.mav5)} / {number(metrics?.mav60)}</strong></div>
    <div><span>已完成日 V / 前5日均量</span><strong>{number(metrics?.volumeToPrevious5Mean)} 倍</strong><small>非盘中量比；窗口不足不计算。</small></div>
  </div>;
}
function PriceChart({ bars, provenance }: { bars: Bar[]; provenance: Provenance | null }) {
  const [point, setPoint] = useState<number | null>(null);
  const datesValid = orderedDates(bars);
  const pricesValid = datesValid && bars.every(validOHLC);
  const volumesValid = datesValid && bars.every(bar => finite(bar.volumeHands) && bar.volumeHands >= 0);
  const unitsValid = provenance?.frequency === "daily" && provenance.unit === "CNY" && ["none", "qfq"].includes(provenance.adjustment ?? "");
  const candles = pricesValid && unitsValid;
  const volumes = volumesValid && unitsValid;
  const selectedIndex = Math.min(point ?? bars.length - 1, bars.length - 1);
  const selected = bars[selectedIndex];
  const priceScale = candles ? scaleY(Math.min(...bars.map(bar => bar.low!)), Math.max(...bars.map(bar => bar.high!)), 10, 190) : null;
  const volumeScale = volumes ? scaleY(0, Math.max(1, ...bars.map(bar => bar.volumeHands!)), 234, 70) : null;
  const width = 640, x = (i: number) => 8 + (i + .5) * (width - 16) / bars.length, body = Math.max(1, Math.min(11, (width - 16) / bars.length * .65));
  const rolling = provenance && candles ? bars.map((_, i) => derivePriceMetrics({ bars: bars.slice(0, i + 1), provenance })) : [];
  // A missing close resets the path; do not connect an MA across a gap.
  const paths = [5, 10, 25].map(n => {
    const values = rolling.map(metrics => metrics[n === 5 ? "ma5" : n === 10 ? "ma10" : "ma25"]);
    const path = values.map((value, i) => {
      if (!finite(value) || !priceScale) return "";
      return `${finite(values[i - 1]) ? "L" : "M"}${x(i)},${priceScale.y(value)}`;
    }).join(" ").trim();
    return { n, path };
  });
  if (!bars.length) return <p className="kd-empty">日线未返回；不伪造价格路径。</p>;
  return <>
    {!datesValid && <p className="kd-warning">交易日期顺序无效，图表暂不可用。</p>}
    {!unitsValid && <p className="kd-warning">日频 CNY / 复权口径未核验，图形不可用。</p>}
    {!pricesValid && <p className="kd-warning">日K序列不可用：存在缺失、非有限或不一致 OHLC；不补零、不删除异常交易日。</p>}
    {!volumesValid && <p className="kd-warning">成交量序列不可用：存在缺失、非有限或负数；不补零。</p>}
    {(candles || volumes) && <figure className="kd-stock-chart">
      <figcaption><span>日K · CNY</span><span>成交量（手） · 实际交易日等距</span></figcaption>
      <div className="kd-stock-chart-scale"><span>价格上沿 {number(priceScale?.high)}</span><span>价格下沿 {number(priceScale?.low)}</span></div>
      <svg viewBox="0 0 640 316" role="img" aria-label="日K蜡烛、MA5/10/25 与成交量；精确数值见下方键盘选点和数据表">
        {[10, 105, 200, 234, 304].map(y => <line key={y} x1="0" x2={width} y1={y} y2={y} className="kd-chart-grid" />)}
        {candles && priceScale && bars.map((bar, i) => <g key={bar.date} data-candle={bar.date} className={bar.close! >= bar.open! ? "kd-chart-up" : "kd-chart-down"}>
          <line x1={x(i)} x2={x(i)} y1={priceScale.y(bar.high!)} y2={priceScale.y(bar.low!)} />
          <rect x={x(i) - body / 2} y={priceScale.y(Math.max(bar.open!, bar.close!))} width={body} height={Math.max(.8, Math.abs(priceScale.y(bar.open!) - priceScale.y(bar.close!)))} />
        </g>)}
        {candles && paths.filter(({ path }) => path).map(({ n, path }) => <path key={n} data-ma={n} d={path} className={`kd-chart-ma kd-chart-ma-${n}`} />)}
        {volumes && volumeScale && bars.map((bar, i) => <rect data-volume={bar.date} key={bar.date} x={x(i) - body / 2} y={volumeScale.y(bar.volumeHands!)} width={body} height={Math.max(0, volumeScale.y(0) - volumeScale.y(bar.volumeHands!))} className={validOHLC(bar) ? bar.close! >= bar.open! ? "kd-chart-up" : "kd-chart-down" : "kd-chart-neutral"} />)}
        <line className="kd-chart-selected" x1={x(selectedIndex)} x2={x(selectedIndex)} y1="0" y2="310" />
      </svg>
      <div className="kd-stock-chart-scale"><span>{bars[0].date}</span><span>{bars.at(-1)!.date}</span></div>
      <div className="kd-stock-chart-scale"><span>成交量 0 手</span><span>上沿 {number(volumeScale?.high)} 手</span></div>
      <p className="kd-chart-legend"><span className="kd-ma5">MA5</span><span className="kd-ma10">MA10</span><span className="kd-ma25">MA25</span><span>红涨 / 绿跌（收盘对开盘）</span></p>
    </figure>}
    <label className="kd-stock-point">键盘选点（方向键 / Home / End）
      <input aria-label="日线交易日选点" type="range" min="0" max={bars.length - 1} value={selectedIndex} onChange={event => setPoint(Number(event.target.value))} />
    </label>
    <p className="kd-stock-selected" aria-live="polite">{selected.date} · 开 {number(selected.open)} / 高 {number(selected.high)} / 低 {number(selected.low)} / 收 {number(selected.close)} CNY · 成交量 {number(selected.volumeHands)} 手</p>
    <details className="kd-stock-data"><summary>日线对应数据表 · {bars.length} 个交易日</summary><div className="kd-stock-table-scroll" tabIndex={0} aria-label="日线数据表，可横向滚动"><table><caption>日线 OHLC（CNY），成交量（手），成交额（元）</caption><thead><tr>{["日期", "开", "高", "低", "收", "成交量（手）", "成交额（元）"].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{bars.map((bar, i) => <tr key={`${bar.date}-${i}`} aria-current={i === selectedIndex ? "true" : undefined}><th scope="row">{bar.date}</th>{[bar.open, bar.high, bar.low, bar.close, bar.volumeHands, bar.amountYuan].map((value, j) => <td key={j}>{number(value)}</td>)}</tr>)}</tbody></table></div></details>
  </>;
}
export function PricePanel({ result, metrics = priceMetrics(result), minute, code = "sh600519" }: { result?: ResearchResult<PricesPayload>; metrics?: PriceMetrics; minute?: MinuteRead; code?: string }) {
  return <>
    <section className="kd-stock-card"><h2>日K与成交量</h2><ResultNote result={result} /><ProvenanceNote value={result?.provenance} />
      <PriceSummary result={result} metrics={metrics} />
      <p className="kd-muted">已完成日均线 CNY：MA5 {number(metrics?.ma5)} · MA10 {number(metrics?.ma10)} · MA25 {number(metrics?.ma25)}。均线、均量与日量倍数仅按已确认完成日计算；窗口不足 / 完成日未确认时不计算。</p>
      <PriceChart key={`${code}-${result?.provenance?.methodologyVersion}`} bars={result?.data?.bars ?? []} provenance={result?.provenance ?? null} />
    </section>
    {minute && <section className="kd-stock-card"><h2>分钟价格路径</h2><Status {...minute} />{minute.stale && <p className="kd-warning">上次分钟快照，非本次确认。</p>}
      {minute.data?.data.points.length ? <Spark session={detailRequests(code).session} points={minute.data.data.points} prec={minute.data.data.prec} width={640} height={210} fluid emptyLabel="分时暂不可用" /> : <p className="kd-empty">分钟曲线未返回；不伪造趋势。</p>}
      <p className="kd-muted">昨收基准：{number(minute.data?.data.prec)} CNY；未核验时使用中性曲线，不推算涨跌。</p><Source meta={minute.data?.meta} />
    </section>}
  </>;
}
