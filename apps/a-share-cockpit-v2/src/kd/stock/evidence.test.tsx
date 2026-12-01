import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { EventsPayload, Provenance, ResearchResult } from "./types";

const provenance: Provenance = { dataset: "events", frequency: "event", universeId: null, timestampPrecision: "unknown", provider: "CNINFO", channel: "cninfo", upstreamOrigin: "CNINFO", methodologyVersion: "issuer-v1", tradeDate: null, asOf: null, fetchedAt: "2026-10-26T08:00:00+08:00", dataMode: "unverified", stale: null, unit: "none", adjustment: null, expected: 2, received: 1, complete: false };
const result: ResearchResult<EventsPayload> = { ok: true, schemaVersion: 1, code: "sh600519", state: "partial", provenance, verification: "single_origin", attempts: [{ channel: "cninfo", status: "ok", reason: null }, { channel: "proxy", status: "partial", reason: "SAME_ORIGIN" }], data: { items: [{ id: "123", code: "sh600519", title: "年度报告", publisher: "CNINFO", publishedAt: "2026-10-23T15:00:00+08:00", eventAt: null, url: "https://static.cninfo.com.cn/finalpage/2026-10-23/123.pdf", kind: "filing", verifiedIssuer: true }], searchLinks: [], sourceStatus: "partial", coverage: { start: "2026-09-26", end: "2026-10-26", lookbackDays: 30, reportedTotal: 2, received: 1, complete: false, truncated: true, pagesFetched: 1 } } };

describe("issuer evidence panels", () => {
  it("shows compact per-component provenance, single upstream and unknown freshness honestly", async () => {
    const module = await import("./SourcePanel").catch(() => null);
    expect(module?.SourcePanel, "source panel exists").toBeTypeOf("function");
    if (!module) return;
    const html = renderToStaticMarkup(<module.SourcePanel label="公告" result={result} />);
    for (const text of ["未核验", "数据日期", "覆盖"]) expect(html).toContain(text);
    expect(html).not.toMatch(/CNINFO|单一上游|采用依据|proxy|SAME_ORIGIN/);
    const conflict = renderToStaticMarkup(<module.SourcePanel label="公告" result={{ ...result, state: "conflict", verification: "conflict" }} />);
    expect(conflict).toContain("存在冲突");
    expect(conflict).not.toContain('class="kd-up"');
    const both = renderToStaticMarkup(<module.SourcePanel label="日线" result={{ ...result, state: "conflict", verification: "conflict", components: [
      { ...provenance, provider: "Tencent", upstreamOrigin: "Tencent", channel: "tencent-qfq", asOf: "2026-10-23", tradeDate: "2026-10-23", methodologyVersion: "test-comparable" },
      { ...provenance, provider: "Tushare", upstreamOrigin: "THS", channel: "second-validated-channel", asOf: "2026-10-23T15:00:00+08:00", tradeDate: "2026-10-23", methodologyVersion: "test-comparable" },
    ], comparisons: [{ state: "conflict", leftChannel: "tencent-qfq", rightChannel: "second-validated-channel", date: "2026-10-23", field: "close", leftValue: 12, rightValue: 11.5, delta: -.5 }] }} />);
    expect(both).not.toMatch(/Tencent|Tushare|second-validated-channel|test-comparable/);
    expect(both).not.toContain('class="kd-up"');
    expect(both).toContain('数据存在冲突，暂不用于确认结论');
    const unavailable = renderToStaticMarkup(<module.SourcePanel label="公告" result={{ ...result, state: "unavailable", data: null, provenance: null, reason: "PERMISSION_DENIED" }} />);
    expect(unavailable).toContain("不可用");
    expect(unavailable).not.toContain("覆盖 0");
    expect(renderToStaticMarkup(<module.SourcePanel label="公告" result={result} stale />)).toContain("上次快照");
  });
  it("only links exact verified issuer records with valid coverage dates and strict official PDF URLs", async () => {
    const module = await import("./EventsPanel").catch(() => null);
    expect(module?.EventsPanel, "events panel exists").toBeTypeOf("function");
    if (!module) return;
    const item = result.data!.items[0];
    const invalid = [{ ...item, id: "bad", url: "javascript:alert(1)" }, { ...item, code: "sz000001" }, { ...item, publishedAt: "2026-01-01T00:00:00Z" }, { ...item, url: "https://evil.example/123.pdf" }, { ...item, verifiedIssuer: false }];
    const html = renderToStaticMarkup(<module.EventsPanel code="sh600519" result={{ ...result, data: { ...result.data!, items: [item, ...invalid] } }} />);
    expect(html.match(/href="https:\/\/static.cninfo.com.cn/g)).toHaveLength(1);
    expect(html).toContain("年度报告");
    expect(html).toContain("2026-10-23");
    expect(html).toContain("部分覆盖");
    expect(html).not.toContain("evil.example");
    const wrongStock = renderToStaticMarkup(<module.EventsPanel code="sz000001" result={result} />);
    expect(wrongStock).not.toContain('href="https://static.cninfo.com.cn');
  });
  it("keeps failed/empty results distinct from official search navigation", async () => {
    const module = await import("./EventsPanel").catch(() => null);
    expect(module?.EventsPanel).toBeTypeOf("function");
    if (!module) return;
    const html = renderToStaticMarkup(<module.EventsPanel code="sh600519" result={{ ...result, state: "unavailable", data: null, provenance: null, navigation: { sourceStatus: "source_unavailable", lookbackDays: 30, searchLinks: [{ publisher: "CNINFO", label: "巨潮检索", url: "https://www.cninfo.com.cn/new/disclosure" }] } }} />);
    expect(html).toContain("非公告记录");
    expect(html).toContain("公告不可用");
    expect(html).toContain("查看公告检索");
    expect(html).not.toContain(">无公告<");
  });
  it("shows only actual process health observations, with not-checked separate from failures", async () => {
    const module = await import("./SourcePanel");
    const channel = { channel: "cninfo", dataset: "events", provider: "CNINFO", upstreamOrigin: "CNINFO", accepted: true, methodologyVersion: "v1", status: "not_checked" as const, lastAttemptAt: null, reason: null, failures: 0, cooldownUntil: null };
    const html = renderToStaticMarkup(<module.ResearchHealthContent result={{ ...result, code: null, data: { channels: [channel, { ...channel, channel: "actual", status: "error", lastAttemptAt: Date.parse("2026-10-26T01:00:00Z"), reason: "PERMISSION_DENIED" }] } }} />);
    expect(html).toContain("未检查");
    expect(html).toContain("未检查不等于不可用");
    expect(html).not.toContain("100%");
    expect(html).toContain("2026-10-26 01:00:00Z");
  });
  it("extracts finance preserving fraction ratios and original currency units", async () => {
    const module = await import("./FinancePanel").catch(() => null);
    expect(module?.FinanceContent).toBeTypeOf("function");
    if (!module) return;
    const html = renderToStaticMarkup(<module.FinanceContent data={{ name: "贵州茅台", reports: [{ label: "2026三季报", date: "2026-09-30", revenue: 12300000000, netProfit: 1200000000, revenueYoY: 12.3, eps: 1.25 }], mainop: [{ name: "主营", income: 100000000, incomeRatio: .856909 }], mainopHistory: [{ date: "2026-06-30", segments: [] }] }} />);
    for (const text of ["123.00", "亿元", "元/股", "85.69%", "12.30", "2026三季报"]) expect(html).toContain(text);
    expect(html).toContain("财报期：2026-09-30");
    expect(html).toContain("主营期：2026-06-30");
  });
});
