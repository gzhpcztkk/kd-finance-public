import { describe, expect, it } from "vitest";
import { flowText, number, orderedDates, scaleY } from "./chartgeometry";

describe("chart value and date discipline", () => {
  it("uses downward-growing screen coordinates, expanded flat domains, and finite extremes", () => {
    const s = scaleY(10, 20, 12, 100);
    expect(s.y(20)).toBe(12); expect(s.y(10)).toBe(112); expect(s.y(15)).toBe(62);
    for (const [min, max] of [[0, 0], [10, 10], [-Number.MAX_VALUE, Number.MAX_VALUE], [Number.MAX_VALUE, Number.MAX_VALUE]]) {
      const flat = scaleY(min, max, 10, 100);
      expect(Number.isFinite(flat.low)).toBe(true); expect(Number.isFinite(flat.high)).toBe(true);
      expect(Number.isFinite(flat.y(min))).toBe(true); expect(Number.isFinite(flat.y(max))).toBe(true);
      expect(flat.high).toBeGreaterThan(flat.low);
    }
  });
  it("does not format missing or non-finite as zero", () => {
    for (const v of [undefined, null, NaN, Infinity]) { expect(number(v)).toBe("未提供"); expect(flowText(v)).toBe("净额未提供"); }
    expect(number(0)).toBe("0.00");
  });
  it("rejects duplicate, impossible and unordered trading dates", () => {
    expect(orderedDates([{ date: "2026-10-23" }, { date: "2026-10-26" }])).toBe(true);
    for (const dates of [["2026-02-30"], ["2026-10-26", "2026-10-23"], ["2026-10-23", "2026-10-23"]]) expect(orderedDates(dates.map(date => ({ date })))).toBe(false);
  });
});
