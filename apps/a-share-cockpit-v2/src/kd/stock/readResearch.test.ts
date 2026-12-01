import { afterEach, describe, expect, it, vi } from "vitest";
import type { ResearchReadState } from "./readResearch";
const provenance = { dataset: "prices", frequency: "daily", universeId: null, timestampPrecision: "trade_date", provider: "Tencent", channel: "tencent-qfq", upstreamOrigin: "Tencent", methodologyVersion: "qfq-v1", tradeDate: "2026-10-23", asOf: "2026-10-23", fetchedAt: "2026-10-26T08:00:00+08:00", dataMode: "latest_close", stale: false, unit: "CNY", adjustment: "qfq", expected: 180, received: 180, complete: true };
const comparison = { state: "conflict", leftChannel: "tencent-qfq", rightChannel: "tencent-qfq", date: "2026-10-23", field: "close", leftValue: 2, rightValue: 1.5, delta: -.5 };
const comparedBody = { ok: true, schemaVersion: 1, code: "sh600519", state: "conflict", data: {}, provenance, attempts: [], verification: "conflict", components: [provenance, provenance], comparisons: [comparison] };
afterEach(() => vi.unstubAllGlobals());
describe("scoped research reader", () => {
  it("retains structurally valid bounded comparison provenance and numerical evidence", async () => {
    const { readResearch } = await import("./readResearch");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(comparedBody))));
    expect(await readResearch("/api/research?code=sh600519&part=prices")).toEqual(comparedBody);
  });
  it.each([
    { components: {} }, { components: null }, { components: [null] }, { components: [provenance, provenance, provenance, provenance] },
    { components: [{ ...provenance, complete: "yes" }] }, { components: [{ ...provenance, provider: {} }] }, { components: [{ ...provenance, dataMode: ["latest_close"] }] },
    { comparisons: {} }, { comparisons: null }, { comparisons: [null] }, { comparisons: [comparison, comparison, comparison, comparison] },
    { comparisons: [{ ...comparison, leftValue: null }] }, { comparisons: [{ ...comparison, field: "unsafe" }] }, { comparisons: [{ ...comparison, field: ["close"] }] }, { comparisons: [{ ...comparison, date: null }] },
    { comparisons: [{ ...comparison, leftChannel: "not-a-returned-channel" }] }, { comparisons: [{ ...comparison, delta: 123 }] },
  ].map((change, index) => ({ change, index })))("rejects malformed optional comparison fields before rendering, case $index", async ({ change }) => {
    const { readResearch } = await import("./readResearch");
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ ...comparedBody, ...change }))));
    await expect(readResearch("/api/research?code=sh600519&part=prices")).rejects.toThrow();
  });
  it("preserves typed 503 attempts and navigation, without treating it as successful evidence", async () => {
    const module = await import("./readResearch").catch(() => null);
    expect(module?.readResearch, "research reader exists").toBeTypeOf("function");
    if (!module) return;
    const body = { ok: true, schemaVersion: 1, code: "sh600519", state: "unavailable", data: null, provenance: null, verification: "not_comparable", attempts: [{ channel: "cninfo", status: "error", reason: "PERMISSION_DENIED" }], navigation: { searchLinks: [], sourceStatus: "source_unavailable", lookbackDays: 30 } };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 503 })));
    expect(await module.readResearch("/api/research?code=sh600519&part=events")).toEqual(body);
    await expect(module.readResearch("/api/research?code=sz000001&part=events")).rejects.toThrow();
  });
  it("never exposes retained evidence across paths or after the tab is disabled", async () => {
    const module = await import("./readResearch");
    const state: ResearchReadState<null> = { path: "/api/research?code=sh600519&part=events", data: { ok: true, schemaVersion: 1, code: "sh600519", state: "unavailable", data: null, provenance: null, verification: "not_comparable", attempts: [] }, loading: false, stale: true };
    expect(module.researchStateForPath(state, "/api/research?code=sz000001&part=events")).toEqual({ loading: true, stale: false });
    expect(module.researchStateForPath(state, null)).toEqual({ loading: false, stale: false });
  });
  it("rejects malformed errors and unrelated paths, forwards cancellation and timeout", async () => {
    const module = await import("./readResearch").catch(() => null);
    expect(module?.readResearch).toBeTypeOf("function");
    if (!module) return;
    const fetcher = vi.fn(async (_path, options) => { expect(options.signal).toBeInstanceOf(AbortSignal); expect(options.signal.aborted).toBe(true); return new Response('{"ok":true}', { status: 503 }); });
    vi.stubGlobal("fetch", fetcher);
    await expect(module.readResearch("https://evil.test/api/research")).rejects.toThrow();
    await expect(module.readResearch("/api/quotes?codes=sh600519")).rejects.toThrow();
    expect(fetcher).not.toHaveBeenCalled();
    const controller = new AbortController(); controller.abort();
    await expect(module.readResearch("/api/research-health", controller.signal)).rejects.toThrow();
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
