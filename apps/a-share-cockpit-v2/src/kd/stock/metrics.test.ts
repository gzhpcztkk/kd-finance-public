import { describe, expect, it } from "vitest";
import { derivePriceMetrics, meanWindow, sumFlowWindow, sumWindow, verifiedCompleteFlowDates } from "./metrics";
import type { Bar, FlowSeries, Provenance } from "./types";

const dates = Array.from({ length: 60 }, (_, i) => new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10));
const provenance = (overrides: Partial<Provenance> = {}): Provenance => ({
  dataset: "prices", frequency: "daily", universeId: null, timestampPrecision: "trade_date",
  provider: "Tencent", channel: "tencent-qfq", upstreamOrigin: "Tencent", methodologyVersion: "qfq-v1",
  tradeDate: dates.at(-1)!, asOf: dates.at(-1)!, fetchedAt: "2026-03-02T00:00:00Z", dataMode: "latest_close",
  stale: false, unit: "CNY", adjustment: "qfq", expected: 60, received: 60, complete: true, ...overrides,
});
const bars: Bar[] = dates.map((date, i) => ({ date, open: i + 1, high: i + 2, low: i, close: i + 1, volumeHands: (i + 1) * 10, amountYuan: null }));
const flow = (overrides: Partial<FlowSeries> = {}): FlowSeries => ({
  methodologyVersion: "main-v1", provenance: provenance({ dataset: "flow", adjustment: "none", methodologyVersion: "main-v1", expected: 3, received: 3, asOf: dates[2], tradeDate: dates[2] }),
  rows: dates.slice(0, 3).map((date, i) => ({ date, mainNetYuan: [2, -3, 0][i], mainNetPct: null, largeNetYuan: null, extraLargeNetYuan: null, buyYuan: null, sellYuan: null })), ...overrides,
});

describe("strict research windows", () => {
  it("never fills incomplete or missing windows with zero", () => {
    expect(sumWindow([1, 2], 3)).toBeNull();
    expect(sumWindow([1, null, 3], 3)).toBeNull();
    expect(meanWindow([0, 0, 0], 3)).toBe(0);
    expect(sumWindow([2, -3, 0], 3)).toBe(-1);
    expect(sumWindow([100, 2, -3, 0], 3)).toBe(-1);
  });
  it("rejects invalid sizes, nonfinite values and overflowing sums", () => {
    for (const n of [0, -1, 1.5, NaN, Infinity]) expect(sumWindow([1, 2], n)).toBeNull();
    for (const value of [undefined, NaN, Infinity, -Infinity]) expect(meanWindow([1, value], 2)).toBeNull();
    expect(sumWindow([Number.MAX_VALUE, Number.MAX_VALUE], 2)).toBeNull();
    expect(sumWindow(new Array(3), 3)).toBeNull();
  });
});

describe("completed, single-adjustment daily price metrics", () => {
  it("calculates MA, MAV and V/previous-five mean without including V in its baseline", () => {
    const metrics = derivePriceMetrics({ bars, provenance: provenance() });
    expect(metrics).toMatchObject({ ma5: 58, ma10: 55.5, ma25: 48, mav5: 580, mav60: 305, high20: 61 });
    expect(metrics.volumeToPrevious5Mean).toBeCloseTo(600 / 570);
    expect(metrics.drawdownFromHigh20Pct).toBeCloseTo((60 / 61 - 1) * 100);
  });
  it("excludes incomplete current bars and requires a full window", () => {
    const metrics = derivePriceMetrics({ bars, provenance: provenance() }, { completedThrough: dates[58] });
    expect(metrics.ma5).toBe(57);
    expect(metrics.mav60).toBeNull();
    const short = derivePriceMetrics({ bars: bars.slice(0, 19), provenance: provenance() });
    expect(short.ma25).toBeNull(); expect(short.high20).toBeNull(); expect(short.drawdownFromHigh20Pct).toBeNull();
  });
  it("does not manufacture completion, adjustment or valid dates", () => {
    for (const p of [provenance({ adjustment: null }), provenance({ frequency: "minute" }), provenance({ tradeDate: null, asOf: null }), provenance({ dataMode: "intraday_snapshot" }), provenance({ dataMode: "unverified" })])
      expect(derivePriceMetrics({ bars, provenance: p }).ma5).toBeNull();
    for (const invalid of [[...bars, bars[59]], [{ ...bars[0], date: "2026-02-30" }, ...bars.slice(1)], [...bars].reverse()])
      expect(derivePriceMetrics({ bars: invalid, provenance: provenance() }).high20).toBeNull();
    expect(derivePriceMetrics({ bars, provenance: provenance() }, { completedThrough: "2026-02-30" }).ma5).toBeNull();
    const noVolume = bars.map((bar, i) => i === 59 ? { ...bar, volumeHands: null } : bar);
    expect(derivePriceMetrics({ bars: noVolume, provenance: provenance() }).mav5).toBeNull();
    expect(derivePriceMetrics({ bars: bars.map(b => ({ ...b, volumeHands: 0 })), provenance: provenance() }).volumeToPrevious5Mean).toBeNull();
    expect(derivePriceMetrics({ bars, provenance: provenance({ dataMode: "intraday_snapshot" }) }, { completedThrough: dates[58] }).ma5).toBe(57);
    const missingBar = [...bars]; delete missingBar[59];
    expect(derivePriceMetrics({ bars: missingBar, provenance: provenance() }).ma5).toBeNull();
  });
});

describe("same-methodology fund-flow sums", () => {
  it("uses verified complete coverage or caller supplied completed sessions, never weekdays", () => {
    expect(verifiedCompleteFlowDates(flow())).toEqual(dates.slice(0, 3));
    expect(sumFlowWindow(flow(), 3)).toBe(-1);
    const partial = flow({ provenance: { ...flow().provenance, complete: false } });
    expect(sumFlowWindow(partial, 3)).toBeNull();
    expect(sumFlowWindow(partial, 3, { expectedCompletedTradingDates: dates.slice(0, 3) })).toBe(-1);
    expect(sumFlowWindow(partial, 3, { expectedCompletedTradingDates: [dates[0], dates[2], dates[3]] })).toBeNull();
  });
  it("rejects mismatched methodology, incomplete coverage, dates and missing money", () => {
    for (const p of [{ expected: null }, { expected: 4 }, { received: 2 }, { asOf: dates[3] }, { frequency: "tick" as const }, { adjustment: null }, { methodologyVersion: "other" }]) {
      const series = flow({ provenance: { ...flow().provenance, ...p } });
      expect(verifiedCompleteFlowDates(series)).toBeNull(); expect(sumFlowWindow(series, 3)).toBeNull();
    }
    expect(sumFlowWindow(flow(), 4)).toBeNull();
    expect(sumFlowWindow(flow({ rows: [flow().rows[0], flow().rows[0], flow().rows[2]] }), 3)).toBeNull();
    expect(sumFlowWindow(flow({ rows: flow().rows.map((r, i) => i === 1 ? { ...r, mainNetYuan: null } : r) }), 3)).toBeNull();
    expect(sumFlowWindow(flow(), 3, { expectedCompletedTradingDates: [...dates.slice(0, 2), "2026-02-30"] })).toBeNull();
    const missingDay = flow(); delete missingDay.rows[1];
    expect(verifiedCompleteFlowDates(missingDay)).toBeNull();
  });
  it("keeps explicit supplier net sums separate from main-net and requires one definition", () => {
    const series = flow({ rows: flow().rows.map((row, i) => ({ ...row, mainNetYuan: null, netYuan: i + 1, netDefinition: "THS supplier net; not asserted equivalent to Eastmoney main net" })) });
    expect(sumFlowWindow(series, 3)).toBeNull();
    expect(sumFlowWindow(series, 3, { field: "netYuan" })).toBe(6);
    expect(sumFlowWindow({ ...series, rows: series.rows.map((row, i) => i === 1 ? { ...row, netDefinition: "different definition" } : row) }, 3, { field: "netYuan" })).toBeNull();
    expect(sumFlowWindow({ ...series, rows: series.rows.map(row => ({ ...row, netDefinition: undefined })) }, 3, { field: "netYuan" })).toBeNull();
  });
});
