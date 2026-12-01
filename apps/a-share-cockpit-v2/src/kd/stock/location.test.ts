import { describe, expect, it } from "vitest";
import { readStockLocation, stockHash, withoutStockHash } from "./location";

describe("stock research location", () => {
  it("reads an exact canonical symbol and requested panel", () => {
    expect(readStockLocation("#stock=sh600519&panel=flow")).toEqual({ code: "sh600519", panel: "flow" });
  });
  it("defaults only an omitted panel to overview", () => {
    expect(readStockLocation("#stock=sz000001")).toEqual({ code: "sz000001", panel: "overview" });
    expect(readStockLocation("#panel=finance&stock=bj920964")).toEqual({ code: "bj920964", panel: "finance" });
  });
  it.each([
    "", "#kd-content", "#stock=600519", "#stock=SH600519", "#stock=sh600519x", "#stock=sh600519&stock=sh600519",
    "#stock=sh600519&panel=flow&panel=flow", "#stock=sh600519&panel=", "#stock=sh600519&panel=unknown",
    "#stock=sh600519&other=1", "#stock=sh600519&Stock=sz000001", "stock=sh600519",
  ])("rejects invalid or ambiguous hash %s", (hash) => expect(readStockLocation(hash)).toBeNull());
  it("writes only canonical locations and removes only a valid research hash", () => {
    expect(stockHash({ code: "sh600519", panel: "overview" })).toBe("#stock=sh600519&panel=overview");
    expect(withoutStockHash("#stock=sh600519&panel=flow")).toBe("");
    expect(withoutStockHash("#kd-content")).toBe("#kd-content");
  });
});
