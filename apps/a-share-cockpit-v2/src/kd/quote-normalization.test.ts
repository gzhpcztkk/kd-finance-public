import { describe, it, expect, vi, afterEach } from "vitest";
afterEach(() => vi.unstubAllGlobals());
describe("upstream quote hub provenance", () => {
  it("preserves source time and does not convert absent prices to zero", async () => {
    vi.stubGlobal("window", { location: { search: "" } });
    vi.stubGlobal("navigator", { userAgent: "test" });
    const { normalizeHubQuote } = await import("../lib/market");
    const q = normalizeHubQuote(
      { name: "test", price: null, pct: null, time: "20261023150000" },
      123,
    );
    expect(q.sourceTime).toBe("20261023150000");
    expect(q.updated).toBe(123);
    expect(q.price).toBeNaN();
    expect(q.pct).toBeNaN();
    expect(normalizeHubQuote({ price: 1, pct: 0 }, 123).sourceTime).toBeNull();
  });
});
