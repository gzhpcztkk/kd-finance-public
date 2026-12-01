import type { Bar, FlowSeries, Provenance } from "./types";

const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const validSize = (n: number) => Number.isSafeInteger(n) && n > 0;
function validDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}
function orderedDates(dates: readonly string[]): boolean {
  if (!dates.length) return false;
  for (let i = 0; i < dates.length; i++) {
    if (!validDate(dates[i]) || (i > 0 && dates[i] <= dates[i - 1])) return false;
  }
  return true;
}

/** Last n observations only. Missing, nonfinite or overflowing values are not zero. */
export function sumWindow(values: readonly (number | null | undefined)[], n: number): number | null {
  if (!validSize(n) || values.length < n) return null;
  let total = 0;
  for (let i = values.length - n; i < values.length; i++) {
    const value = values[i];
    if (!finite(value)) return null;
    total += value;
    if (!finite(total)) return null;
  }
  return total;
}
export function meanWindow(values: readonly (number | null | undefined)[], n: number): number | null {
  const total = sumWindow(values, n);
  return total === null ? null : total / n;
}
export interface PriceMetrics {
  ma5: number | null; ma10: number | null; ma25: number | null;
  mav5: number | null; mav60: number | null;
  /** Completed daily V / previous five completed daily volumes' mean; NOT 盘中量比. */
  volumeToPrevious5Mean: number | null;
  high20: number | null;
  /** Latest completed close / full twenty-session high - 1, in percent. */
  drawdownFromHigh20Pct: number | null;
}
export function derivePriceMetrics(series: { bars: readonly Bar[]; provenance: Provenance }, options: { completedThrough?: string } = {}): PriceMetrics {
  const empty: PriceMetrics = { ma5: null, ma10: null, ma25: null, mav5: null, mav60: null, volumeToPrevious5Mean: null, high20: null, drawdownFromHigh20Pct: null };
  const p = series.provenance;
  // An intraday tradeDate is not proof that today's daily bar has completed.
  const inferred = ["latest_close", "historical"].includes(p.dataMode) && p.tradeDate === p.asOf ? p.tradeDate : null;
  const through = options.completedThrough ?? inferred;
  if (p.dataset !== "prices" || p.frequency !== "daily" || p.unit !== "CNY" || !["qfq", "none"].includes(p.adjustment ?? "") ||
      !validDate(through) || !orderedDates(series.bars.map(bar => bar.date))) return empty;
  const completed = series.bars.filter(bar => bar.date <= through);
  const closes = completed.map(bar => finite(bar.close) && bar.close > 0 ? bar.close : null);
  const volumes = completed.map(bar => finite(bar.volumeHands) && bar.volumeHands >= 0 ? bar.volumeHands : null);
  const previous5 = meanWindow(volumes.slice(0, -1), 5);
  const volume = volumes.at(-1);
  const ratio = finite(volume) && previous5 !== null && previous5 > 0 ? volume / previous5 : null;
  const highs = completed.slice(-20).map(bar => bar.high);
  const high20 = highs.length === 20 && highs.every(value => finite(value) && value > 0) ? Math.max(...highs as number[]) : null;
  const close = closes.at(-1);
  const drawdown = high20 !== null && finite(close) ? (close / high20 - 1) * 100 : null;
  return { ma5: meanWindow(closes, 5), ma10: meanWindow(closes, 10), ma25: meanWindow(closes, 25), mav5: meanWindow(volumes, 5), mav60: meanWindow(volumes, 60),
    volumeToPrevious5Mean: finite(ratio) ? ratio : null, high20, drawdownFromHigh20Pct: finite(drawdown) ? drawdown : null };
}
function validFlowSeries(series: FlowSeries): boolean {
  const p = series.provenance;
  return p.dataset === "flow" && p.frequency === "daily" && p.unit === "CNY" && p.adjustment === "none" &&
    !!series.methodologyVersion.trim() && series.methodologyVersion === p.methodologyVersion && orderedDates(series.rows.map(row => row.date));
}
/** Only the admitted server's complete, calendar-checked series can supply implicit sessions. */
export function verifiedCompleteFlowDates(series: FlowSeries): string[] | null {
  const p = series.provenance;
  if (!validFlowSeries(series) || !p.complete || !Number.isSafeInteger(p.expected) || p.expected !== p.received || p.received !== series.rows.length ||
      p.asOf !== series.rows.at(-1)?.date || p.tradeDate !== p.asOf || p.timestampPrecision !== "trade_date" ||
      !["latest_close", "historical"].includes(p.dataMode)) return null;
  return series.rows.map(row => row.date);
}
/** Explicit field selection never promotes supplier net into main-net. */
export function sumFlowWindow(series: FlowSeries, n: number, options: { expectedCompletedTradingDates?: readonly string[]; field?: "mainNetYuan" | "netYuan" } = {}): number | null {
  if (!validSize(n) || !validFlowSeries(series)) return null;
  const dates = options.expectedCompletedTradingDates ?? verifiedCompleteFlowDates(series);
  if (!dates || !orderedDates(dates) || dates.length < n) return null;
  const byDate = new Map(series.rows.map(row => [row.date, row]));
  const window = dates.slice(-n).map(date => byDate.get(date));
  const field = options.field ?? "mainNetYuan";
  if (field === "netYuan") {
    const definition = window[0]?.netDefinition;
    if (!definition?.trim() || !window.every(row => row?.netDefinition === definition)) return null;
  }
  return sumWindow(window.map(row => row?.[field]), n);
}
