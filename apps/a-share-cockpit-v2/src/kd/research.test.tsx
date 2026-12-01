import { describe, it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Rankings, rankingPath } from "./rankings";
import { FinanceResearch } from "./finance";
import { INDICES } from "@/config/dashboard";
import { Research } from "./research";
import { MemoryRouter } from "react-router";
describe("retained read-only research", () => {
  it("displays existing commodity quote units", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <Research initial="commodities" refresh={0} onPick={() => {}} />
      </MemoryRouter>,
    );
    expect(html).toContain("美元/盎司");
    expect(html).toContain("元/克");
    expect(html).toContain("美元/桶");
  });
  it("identifies SOXX as a semiconductor ETF rather than the Philadelphia semiconductor index", () => {
    expect(
      INDICES.find((instrument) => instrument.code === "usSOXX")?.label,
    ).toBe("SOXX 半导体ETF");
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <Research refresh={0} onPick={() => {}} />
      </MemoryRouter>,
    );
    expect(html).toContain("全球指数、ETF与外汇");
    expect(html).not.toContain("费城半导体");
  });
  it("selects independent supported read APIs without write endpoints", () => {
    expect(rankingPath("changepercent", "1")).toBe(
      "/api/rank?sort=changepercent&asc=1&n=30",
    );
    expect(rankingPath("moneyflow", "0")).toBe("/api/moneyflow?n=30");
    expect(rankingPath("board-flow", "0")).toBe("/api/board-flow?n=20");
  });
  it("offers original rankings and funds controls without mounting inactive data sources", () => {
    const html = renderToStaticMarkup(
      <Rankings refresh={0} onPick={() => {}} />,
    );
    expect(html).toContain("成交额");
    expect(html).toContain("个股资金");
    expect(html).toContain("板块资金");
  });
  it("retains company, financial ranking, forecast and disclosure calendar paths", () => {
    const html = renderToStaticMarkup(
      <FinanceResearch refresh={0} onPick={() => {}} />,
    );
    expect(html).toContain("公司研究");
    expect(html).toContain("财报总榜");
    expect(html).toContain("业绩预告");
    expect(html).toContain("披露日历");
  });
});
