import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { Review, Source, NewsList } from "./ui";
import { Health } from "./market";
describe("KD rendered evidence", () => {
  it.each([
    [true, "已过期"],
    [false, "未标记过期"],
    [undefined, "过期状态未知"],
  ] as const)(
    "keeps authoritative stale=%s visible in source and health row",
    (stale, label) => {
      const component = {
        id: "quotes",
        status: "ok",
        dataMode: "latest_close",
        asOf: "2026-10-23",
        stale,
      };
      const source = renderToStaticMarkup(<Source component={component} />);
      expect(source).toContain(label);
      if (stale === false) expect(source).toContain("不代表实时");
      const health = renderToStaticMarkup(
        <Health market={{ components: [component] }} />,
      );
      const row = health.slice(
        health.indexOf('class="kd-row"'),
        health.indexOf("<details"),
      );
      expect(row).toContain(label);
    },
  );
  it("includes actual current cross-section values before pending review inference", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <Review
          market={{
            calendar: { session: "20261023" },
            components: [
              {
                id: "quotes",
                status: "ok",
                rows: [
                  {
                    kind: "index",
                    code: "sh000001",
                    name: "上证指数",
                    price: 3690.48,
                    changePct: 0.8871,
                  },
                ],
              },
              {
                id: "breadth",
                status: "ok",
                rows: [
                  {
                    total: 5577,
                    covered: 5577,
                    up: 4526,
                    down: 909,
                    flat: 137,
                    noTrade: 5,
                    missing: 0,
                  },
                ],
              },
              { id: "limit_up", status: "ok", total: 82, asOf: "20261023" },
            ],
          }}
        />
      </MemoryRouter>,
    );
    expect(html).toContain("3,690.48");
    expect(html).toContain("4,526");
    expect(html).toContain("82");
  });
  it("renders all eight current review modules and scripts without claiming completed review", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <Review market={{ components: [] }} />
      </MemoryRouter>,
    );
    expect(html.match(/data-review-module=/g) || []).toHaveLength(8);
    expect(html).toContain("强于强");
    expect(html).toContain("分歧转一致");
    expect(html).toContain("直接转弱");
    expect(html).toContain("未完成复盘");
    expect(html).not.toContain("3725");
  });
  it("hides supplier metadata and never substitutes fetch time for missing market time", () => {
    const html = renderToStaticMarkup(
      <Source
        meta={{ sources: ["Tencent"], fetchedAt: "2026-10-25", asOf: null }}
      />,
    );
    expect(html).not.toContain("Tencent");
    expect(html).toContain("行情时间未核验");
    expect(html).not.toContain("2026-10-25");
  });
  it("keeps safe original news links and dates without supplier labels", () => {
    const html = renderToStaticMarkup(
      <NewsList
        rows={[
          {
            id: 1,
            title: "A",
            source: "真实来源",
            time: "2026-10-23",
            url: "javascript:alert(1)",
          },
          {
            id: 2,
            title: "B",
            source: "B source",
            url: "https://www.cls.cn/detail/1",
          },
        ]}
      />,
    );
    expect(html).not.toContain("真实来源");
    expect(html).toContain("2026-10-23");
    expect(html).not.toContain("javascript:");
    expect(html).toContain("noopener noreferrer");
  });
});
