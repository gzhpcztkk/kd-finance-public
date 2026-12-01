import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { PricePanel } from "./PricePanel";
import { FlowPanel, FlowSummary } from "./FlowPanel";
import { flowSeriesKey } from "./chartgeometry";
import type { Bar, FlowDay, FlowPayload, FlowSeries, PricesPayload, Provenance, ResearchResult } from "./types";

const p = (overrides: Partial<Provenance> = {}): Provenance => ({ dataset: "prices", frequency: "daily", universeId: null, timestampPrecision: "trade_date", provider: "Tushare", channel: "tushare-daily", upstreamOrigin: "Tushare", methodologyVersion: "daily-v1", tradeDate: "2026-10-23", asOf: "2026-10-23", fetchedAt: "2026-10-26T01:00:00Z", dataMode: "latest_close", stale: false, unit: "CNY", adjustment: "none", expected: 25, received: 25, complete: true, ...overrides });
const dates = Array.from({ length: 25 }, (_, i) => new Date(Date.UTC(2026, 8, i + 1)).toISOString().slice(0, 10));
const bars: Bar[] = dates.map((date, i) => ({ date, open: 10 + i, high: 12 + i, low: 9 + i, close: 11 + i, volumeHands: 100 + i, amountYuan: null }));
function result<T>(data: T, provenance = p()): ResearchResult<T> { return { ok: true, schemaVersion: 1, code: "sh600519", state: "ok", verification: "single_origin", attempts: [], data, provenance }; }
const row = (overrides: Partial<FlowDay> = {}): FlowDay => ({ date: "2026-10-23", mainNetYuan: -200000000, mainNetPct: -2, largeNetYuan: null, extraLargeNetYuan: null, buyYuan: null, sellYuan: null, ...overrides });
const series = (overrides: Partial<FlowSeries> = {}): FlowSeries => ({ methodologyVersion: "main-v1", provenance: p({ dataset: "flow", provider: "Eastmoney", channel: "dc", methodologyVersion: "main-v1", expected: 1, received: 1 }), rows: [row()], ...overrides });
const flow = (rows = [series()]): ResearchResult<FlowPayload> => result({ snapshot: null, snapshotProvenance: null, series: rows });
const renderFlow = (value = flow()) => renderToStaticMarkup(<FlowPanel result={value} />);
const renderPrice = (value = result<PricesPayload>({ bars, stockIdentityVerified: true }, p({ asOf: dates.at(-1)!, tradeDate: dates.at(-1)! }))) => renderToStaticMarkup(<PricePanel result={value} />);

describe("dated fund-flow evidence", () => {
  it("renders negative net with units, source date and does not invent gross flows", () => {
    const html = renderFlow();
    for (const text of ["净流出", "2.00", "亿元", "总流入未提供", "总流出未提供", "2026-10-23", "最近收盘", "盘中快照未提供"]) expect(html).toContain(text);
    expect(html.replace(/<[^>]*>/g, '')).not.toMatch(/Eastmoney|main-v1|latest_close|Tushare/);
    expect(html).toContain('data-zero-baseline="true"');
    expect(html).toContain("-2.00");
    expect(html).not.toContain("NaN");
  });
  it("distinguishes a true zero from missing net", () => {
    expect(renderFlow(flow([series({ rows: [row({ mainNetYuan: 0 })] })]))).toContain("净额持平 0.00 亿元");
    const html = renderFlow(flow([series({ rows: [row({ mainNetYuan: null, mainNetPct: null })] })]));
    expect(html).toContain("净额未提供");
    expect(html).not.toContain('data-flow-bar=');
    expect(html).not.toContain("未提供%");
  });
  it("keeps supplier definitions and raw signed versus gross buckets distinct", () => {
    const html = renderFlow(flow([series({ methodologyVersion: "ths-v1", provenance: p({ dataset: "flow", provider: "Tushare/THS", channel: "ths", methodologyVersion: "ths-v1" }), rows: [row({ mainNetYuan: null, netYuan: 100000000, netDefinition: "THS supplier net", supplierBucketsYuan: { lgNet: -100, mdNet: 0 } })] })]));
    expect(html).toContain("分类净额（非主力净额）");
    expect(html.replace(/<[^>]*>/g, '')).not.toContain("THS");
    expect(html).toContain("大单净额");
    expect(html).not.toContain("大单总流入");
    expect(html).toContain("净流入 1.00 亿元");
  });
  it("shows partial window sums unavailable and keeps snapshot separately dated", () => {
    const value = flow([series({ provenance: { ...series().provenance, complete: false } })]);
    value.data!.snapshot = row({ date: "2026-10-26", mainNetYuan: 0 });
    value.data!.snapshotProvenance = p({ provider: "snapshot-provider", dataMode: "intraday_snapshot", asOf: "2026-10-26T10:00:00+08:00" });
    const html = renderFlow(value);
    expect(html).toContain("5 日净额合计：不可用"); expect(html).toContain("20 日净额合计：不可用");
    expect(html).not.toContain("snapshot-provider"); expect(html).toContain("盘中");
    expect(html).toContain("2026-10-26"); expect(html).toContain("2026-10-23");
  });
  it("keeps complete 5/20-day sums strict, and displays exact yuan rather than only rounded yi", () => {
    const rows = dates.slice(-20).map(date => row({ date, mainNetYuan: -135209600, buyYuan: 7678417900, sellYuan: 7678417800 }));
    const html = renderFlow(flow([series({ rows, provenance: { ...series().provenance, expected: 20, received: 20, asOf: dates.at(-1)!, tradeDate: dates.at(-1)! } })]));
    expect(html).toContain("5 日净额合计：-6.76 亿元"); expect(html).toContain("20 日净额合计：-27.04 亿元");
    expect(html).toContain("-135209600.00 元"); expect(html).toContain("7678417900.00");
    expect(html).toContain("76.78 亿元");
  });
  it("does not merge unequal-date supplier signs and uses provider/method/channel keys", () => {
    const dc = series();
    const ths = series({ methodologyVersion: "ths-v1", provenance: { ...series().provenance, provider: "THS", channel: "ths", methodologyVersion: "ths-v1" }, rows: [row({ date: "2026-10-26", mainNetYuan: null, netYuan: 100000000, netDefinition: "THS net" })] });
    expect(flowSeriesKey(dc)).not.toBe(flowSeriesKey(ths));
    expect(flowSeriesKey(dc)).not.toBe(flowSeriesKey({ ...dc, provenance: { ...dc.provenance, channel: "other" } }));
    const html = renderToStaticMarkup(<FlowSummary result={flow([dc, ths])} />);
    expect(html).toContain("净流出 2.00"); expect(html).toContain("净流入 1.00"); expect(html).toContain("2026-10-23"); expect(html).toContain("2026-10-26");
  });
  it("leaves missing net gaps in the curve and rejects invalid date order", () => {
    const rows = [row({ date: "2026-10-21" }), row({ date: "2026-10-22", mainNetYuan: null }), row()];
    const html = renderFlow(flow([series({ rows })]));
    const path = html.match(/<path d="([^"]*)" class="kd-chart-net"/)?.[1];
    expect(path?.match(/M/g)).toHaveLength(2); expect(path).not.toContain("L");
    expect(renderFlow(flow([series({ rows: [...rows].reverse() })]))).not.toContain('data-flow-bar=');
  });
  it("labels active buy/sell bucket sums without calling them direct aggregates", () => {
    const method = "tushare-active-l2-net-not-bucket-sum-v1";
    const html = renderFlow(flow([series({ methodologyVersion: method, provenance: { ...series().provenance, methodologyVersion: method }, rows: [row({ buyYuan: 500000000, sellYuan: 400000000 })] })]));
    const wording = "供应商主动买卖原生分桶合计；非全市场总额，不从净额反推";
    expect(html.match(new RegExp(wording, "g")) ?? []).toHaveLength(2);
    expect(html).not.toContain("仅供应商原生字段");
    expect(html).not.toContain("供应商原生总额");
    expect(html).toContain("分单买入合计 5.00 亿元");
    expect(html).toContain("分单卖出合计 4.00 亿元");
    expect(html).toContain("分单买入合计（元）");
    expect(html).toContain("分单卖出合计（元）");
    expect(html).not.toContain("总流入（元）");
    expect(html).toContain("500000000.00");
    const direct = flow();
    direct.data!.snapshot = row({ buyYuan: 0, sellYuan: 0 });
    const directHtml = renderFlow(direct);
    expect(directHtml).toContain("仅供应商原生字段");
    expect(directHtml).toContain("供应商原生总额");
    expect(directHtml).not.toContain(wording);
  });
});

describe("daily price and volume evidence", () => {
  it("renders actual OHLC candles, volume, rolling lines, exact data and source units", () => {
    const html = renderPrice();
    for (const text of ["日K", "CNY", "成交量（手）", "MA5", "MA10", "MA25", "MAV5", "MAV60", "非盘中量比", dates.at(-1)!, "35.00", "124.00"]) expect(html).toContain(text);
    expect(html).not.toContain('Tushare');
    expect(html).toContain('data-candle='); expect(html).toContain('data-volume='); expect(html).toContain('data-ma="5"');
    expect(html).toContain('<table'); expect(html).toContain('type="range"'); expect(html).not.toMatch(/NaN|Infinity/);
  });
  it("rejects broken OHLC without a deceptive partial candle sequence and preserves missing table fields", () => {
    for (const broken of [null, NaN, Infinity, 1000]) {
      const changed = bars.map((bar, i) => i === 2 ? { ...bar, low: broken } : bar);
      const html = renderPrice(result({ bars: changed, stockIdentityVerified: true }));
      expect(html).toContain("日K序列不可用"); expect(html).not.toContain('data-candle=');
      expect(html).not.toMatch(/NaN|Infinity/);
    }
  });
  it("rejects bad volume only, does not turn missing values into zero", () => {
    const html = renderPrice(result({ bars: bars.map((bar, i) => i === 3 ? { ...bar, volumeHands: null } : bar), stockIdentityVerified: true }));
    expect(html).toContain("成交量序列不可用"); expect(html).not.toContain('data-volume='); expect(html).toContain('data-candle=');
    expect(html).toContain("未提供");
  });
  it("handles empty and flat domains, rejects unordered dates, and never invents dates", () => {
    expect(renderPrice(result({ bars: [], stockIdentityVerified: true }))).toContain("日线未返回");
    const flat = renderPrice(result({ bars: bars.map(bar => ({ ...bar, open: 10, high: 10, low: 10, close: 10, volumeHands: 0 })), stockIdentityVerified: true }));
    expect(flat).toContain('data-candle='); expect(flat).not.toMatch(/NaN|Infinity/);
    expect(renderPrice(result({ bars: [...bars].reverse(), stockIdentityVerified: true }))).toContain("交易日期顺序无效");
  });
  it("reuses Spark missing rejection for minutes and preserves source metadata", () => {
    const html = renderToStaticMarkup(<PricePanel minute={{ loading: false, data: { data: { prec: null, points: [{ t: "09:30", p: 10 }, { t: "09:31", p: NaN }] }, meta: { sources: ["minute-provider"], dataMode: "intraday_snapshot" } } }} />);
    expect(html).toContain("曲线含缺失点"); expect(html).not.toContain("minute-provider"); expect(html).not.toContain("<polyline");
  });
  it("does not plot completed-day MAs from unverified or intraday completion", () => {
    for (const dataMode of ["unverified", "intraday_snapshot"] as const) {
      const html = renderPrice(result({ bars, stockIdentityVerified: true }, p({ dataMode })));
      expect(html).not.toContain('data-ma=');
      expect(html).toContain("完成日未确认");
    }
  });
});
