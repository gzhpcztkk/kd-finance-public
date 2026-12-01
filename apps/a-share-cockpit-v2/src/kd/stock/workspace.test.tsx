import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Workspace } from "./Workspace";
import { researchIdentity } from "./identity";
import { Detail } from "../detail";
import App from "../../App";
import { MemoryRouter } from "react-router";
import type { ContextPayload, ResearchResult } from "./types";

const context: ResearchResult<ContextPayload> = {
  ok: true, schemaVersion: 1, code: "sh600519", state: "partial", verification: "not_comparable", attempts: [],
  data: {
    securityKind: "stock", identity: { code: "sh600519", tsCode: "600519.SH", name: "贵州茅台", exchange: "SSE", market: "主板", listDate: "2001-08-27", listStatus: "L", provider: "Tushare" },
    industry: { code: "801120.SI", name: "食品饮料", provider: "Tushare/SW", membershipAsOf: "2026-10-23" },
    comparisonDate: "2026-10-23", stockReturnPct: 1.23, industryReturnPct: 0.45, indexReturnPct: -0.2,
    frontRowEvidence: [], coverageReasons: ["FRONT_ROW_UNVERIFIED"],
  },
  provenance: { dataset: "context", frequency: "reference", universeId: null, timestampPrecision: "unknown", provider: "Tushare", channel: "tushare-stock-basic", upstreamOrigin: null, methodologyVersion: "stock-basic-v1", tradeDate: null, asOf: null, fetchedAt: "2026-10-26T08:00:00+08:00", dataMode: "unverified", stale: true, unit: "none", adjustment: "none", expected: 1, received: 1, complete: false },
};

describe("authoritative stock identity gate", () => {
  it("requires a matching verified listed A-share identity", () => {
    expect(researchIdentity("sh600519", context)).toBe("stock");
    expect(researchIdentity("sz000001", context)).toBe("unverified");
    expect(researchIdentity("sh600519", { ...context, code: "sz000001" })).toBe("unverified");
    expect(researchIdentity("sh600519", { ...context, data: { ...context.data!, identity: null } })).toBe("unverified");
    expect(researchIdentity("sh600519", { ...context, state: "unavailable", data: null })).toBe("unverified");
    expect(researchIdentity("sh600519", context, { error: "503" })).toBe("unverified");
    expect(researchIdentity("sh600519", context, { stale: true })).toBe("unverified");
  });
  it("never treats an index or fund as a stock assessment", () => {
    for (const securityKind of ["index", "fund"] as const) {
      expect(researchIdentity("sh600519", { ...context, data: { ...context.data!, securityKind } })).toBe("legacy");
    }
    expect(researchIdentity("sh000001", { ...context, code: "sh000001", data: { ...context.data!, identity: { ...context.data!.identity!, code: "sh000001", tsCode: "000001.SH" } } })).toBe("legacy");
    expect(researchIdentity("sh510300", { ...context, code: "sh510300", data: { ...context.data!, securityKind: "unknown", identity: null } })).toBe("unverified");
    expect(researchIdentity("sh600519", { ...context, data: { ...context.data!, identity: { ...context.data!.identity!, tsCode: "000001.SZ" } } })).toBe("unverified");
  });
});

describe("stock research workspace SSR", () => {
  const render = (panel: "overview" | "price" | "flow" | "evidence" | "finance" = "overview") => renderToStaticMarkup(
    <Workspace code="sh600519" panel={panel} context={context} refresh={0} onPanel={() => {}} onClose={() => {}} />,
  );
  it("has five accessible tabs, actual context and a usable source disclosure", () => {
    const html = render();
    expect(html.match(/role="tab"/g)).toHaveLength(5);
    for (const label of ["概览", "行情", "资金", "评估", "财务"]) expect(html).toContain(label);
    expect(html).toContain('aria-selected="true"');
    expect(html).toContain('role="tabpanel"');
    const ids = new Set([...html.matchAll(/ id="([^"]+)"/g)].map(match => match[1]));
    for (const [, target] of html.matchAll(/ aria-controls="([^"]+)"/g)) expect(ids.has(target)).toBe(true);
    expect(html).toContain("食品饮料");
    expect(html).toContain("2026-10-23");
    expect(html).toContain("1.23");
    expect(html).toContain("0.45");
    expect(html).not.toContain("Tushare");
    expect(html).not.toContain("tushare-stock-basic");
    expect(html).toContain("<summary>");
    expect(html).toContain("未核验");
    expect(html).toContain("数据日期");
    expect(html).not.toContain("1,500");
    expect(html).not.toContain("可买");
    expect(html).not.toContain("本轮优化");
  });
  it("shows issuer events beside the explicit pending assessment", () => {
    const html = render("evidence");
    expect(html).toContain("18 维证据评估");
    expect(html).not.toContain("18 维证据评估尚未接入");
    expect(html).toContain("公司公告 · 原始证据");
    expect(html).not.toContain("评分：");
    expect(html).not.toContain("目标价");
  });
  it("integrates finance on its tab only and concise issuer events in overview", () => {
    const finance = render("finance"), overview = render();
    expect(finance).toContain("公司财务与业务构成");
    expect(finance).not.toContain("财务模块尚未接入");
    expect(overview).toContain("公司公告摘要");
    expect(overview).not.toContain("公司财务与业务构成");
  });
  it.each([["price", "日K与成交量"], ["flow", "多日资金"]] as const)("shows real %s module with honest loading gaps", (panel, label) => {
    const html = render(panel);
    expect(html).toContain(label);
    expect(html).not.toContain("模块尚未接入");
    expect(html).toContain("正在更新数据");
    expect(html).toContain("刷新研究数据");
  });
});

describe("research entry and legacy safety", () => {
  it("keeps the existing page mounted but makes all navigation inert during identity loading", () => {
    const html = renderToStaticMarkup(<MemoryRouter initialEntries={["/research#stock=sh600519&panel=flow"]}><App /></MemoryRouter>);
    expect(html).toContain('class="kd-app-background" inert="" aria-hidden="true"');
    expect(html).toContain('aria-label="主导航"');
    expect(html).toContain('aria-label="手机主导航"');
    expect(html).toContain("正在核验证券身份");
    expect(html).not.toContain("贵州茅台");
  });
  it("preserves non-stock quote/minute viewing without granting stock assessment or finance", () => {
    const html = renderToStaticMarkup(<Detail code="sh510300" refresh={0} onClose={() => {}} manageFocus={false} identityWarning="证券身份尚未核验" />);
    expect(html).toContain("证券身份尚未核验");
    expect(html).toContain("分钟价格路径");
    expect(html).not.toContain("18 维研究资格");
    expect(html).not.toContain("查看公司财报");
  });
  it("keeps the known canonical index in the original view without a false service-error warning", () => {
    const html = renderToStaticMarkup(<MemoryRouter initialEntries={["/research#stock=sh000001"]}><App /></MemoryRouter>);
    expect(html).toContain("指数品种，保留原行情视图");
    expect(html).not.toContain("正在核验证券身份");
    expect(html).not.toContain("身份核验失败");
    expect(html).not.toContain('role="tab"');
  });
});
