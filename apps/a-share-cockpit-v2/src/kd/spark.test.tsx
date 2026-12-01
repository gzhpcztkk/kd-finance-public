import { describe, it, expect } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Spark } from "../components/dash/Spark";
import { detailRequests } from "./model";
describe("unknown minute baseline", () => {
  it.each([null, Number.NaN, undefined])(
    "does not turn missing point %s into zero or draw across its gap",
    (missing) => {
      const html = renderToStaticMarkup(
        <Spark
          points={[
            { t: "0930", p: 10 },
            { t: "0931", p: missing as unknown as number },
            { t: "0932", p: 11 },
          ]}
          prec={10}
        />,
      );
      expect(html).not.toContain("<polyline");
      expect(html).toContain("曲线含缺失点");
      expect(html).toContain("暂不可用");
      expect(html).not.toContain("NaN");
    },
  );
  it("keeps night futures and non-A-share minute points distributed on a continuous axis", () => {
    const points = [
      { t: "2100", p: 10 },
      { t: "2200", p: 11 },
    ];
    for (const code of ["nf_AU0", "usINX"]) {
      const session = detailRequests(code).session;
      expect(session).toBe("h24");
      const html = renderToStaticMarkup(
        <Spark points={points} prec={10} session={session} />,
      );
      const coordinates = html
        .match(/<polyline points="([^"]+)"/)![1]
        .split(" ")
        .map((pair) => Number(pair.split(",")[0]));
      expect(coordinates[0]).toBeLessThan(coordinates[1]);
    }
    expect(detailRequests("sh000001").session).toBe("ashare");
  });
  it("renders neutral measured points without fabricated previous-close line", () => {
    const html = renderToStaticMarkup(
      <Spark
        points={[
          { t: "0930", p: 10 },
          { t: "0931", p: 11 },
        ]}
        prec={null}
      />,
    );
    expect(html).toContain("<polyline");
    expect(html).not.toContain("<line ");
    expect(html).not.toContain("NaN");
    expect(html).toContain("#cbd5e1");
  });
});
