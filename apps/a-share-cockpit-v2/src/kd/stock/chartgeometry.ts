import { derivePriceMetrics, type PriceMetrics } from "./metrics";
import type { FlowSeries, PricesPayload, ResearchResult } from "./types";

export const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
export const number = (value: unknown, digits = 2): string => finite(value) ? value.toFixed(digits) : "未提供";
export const signed = (value: unknown, scale = 1): string => finite(value) ? `${value > 0 ? "+" : ""}${number(value / scale)}` : "未提供";
export const flowText = (value: unknown): string => !finite(value) ? "净额未提供" : `${value > 0 ? "净流入" : value < 0 ? "净流出" : "净额持平"} ${number(Math.abs(value) / 1e8)} 亿元`;
export function orderedDates(rows: readonly { date: string }[]): boolean {
  return rows.every((row, i) => {
    const date = /^\d{4}-\d{2}-\d{2}$/.test(row.date) ? new Date(`${row.date}T00:00:00Z`) : null;
    return date !== null && Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === row.date && (i === 0 || row.date > rows[i - 1].date);
  });
}
/** Finite, expanded flat domain. Screen y grows down as value falls. */
export function scaleY(min: number, max: number, top: number, height: number) {
  const pad = max === min ? Math.max(Math.abs(max) * .01, 1) : 0;
  const low = Math.max(-Number.MAX_VALUE, min - pad), high = Math.min(Number.MAX_VALUE, max + pad);
  // Normalize first so a valid mixed-sign extreme cannot overflow (max - min).
  const magnitude = Math.max(Math.abs(low), Math.abs(high), 1);
  return { low, high, y: (value: number) => top + (high / magnitude - value / magnitude) / (high / magnitude - low / magnitude) * height };
}
export function priceMetrics(result?: ResearchResult<PricesPayload>): PriceMetrics | undefined {
  return result?.data && result.provenance ? derivePriceMetrics({ bars: result.data.bars, provenance: result.provenance }) : undefined;
}
export const flowSeriesKey = (series: FlowSeries) => JSON.stringify([series.provenance.provider, series.methodologyVersion, series.provenance.channel]);
