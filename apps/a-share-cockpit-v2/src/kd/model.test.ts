import { afterEach, describe, expect, it, vi } from "vitest";
import {
  NAV,
  REVIEW_SECTIONS,
  SCENARIOS,
  displayNumber,
  safeUrl,
  healthSummary,
  sourceTime,
  poolRatio,
  poolCount,
  normalizeCode,
  formatTime,
  moneyYi,
  fractionPercent,
  detailRequests,
  read,
} from "./model";
import archive from "../../docs/kd-v2-review-archive.json";

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });
describe("cancellable read-only requests", () => {
  it("combines external cancellation with the existing timeout", async () => {
    const controller = new AbortController();
    let requestSignal: AbortSignal | undefined;
    vi.stubGlobal("fetch", (_url: string, init: RequestInit) => new Promise((_resolve, reject) => {
      requestSignal = init.signal as AbortSignal;
      requestSignal.addEventListener("abort", () => reject(requestSignal!.reason), { once: true });
    }));
    const result = read("/api/research?code=sh600519&part=prices", false, controller.signal);
    controller.abort(new Error("consumer cancelled"));
    expect(requestSignal?.aborted).toBe(true);
    await expect(result).rejects.toThrow("consumer cancelled");
  });
  it("retains legacy native and envelope behavior and refuses non-API paths", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => new Response(JSON.stringify({ data: [1] }), { status: 200 })));
    expect(await read("/api/native", true)).toEqual({ data: [1] });
    await expect(read("/api/legacy")).rejects.toThrow("数据不可用");
    await expect(read("https://example.com/api/x")).rejects.toThrow("仅允许同源只读 API");
  });
  it("preserves research503 rejection for the later dedicated envelope reader", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true, state: "unavailable", data: null, navigation: { searchLinks: [] } }), { status: 503 })));
    await expect(read("/api/research?code=bj920964&part=events")).rejects.toThrow("503");
  });
  it("retains each deadline even when a consumer signal is supplied", async () => {
    const deadline = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(deadline.signal);
    vi.stubGlobal("fetch", (_url: string, init: RequestInit) => new Promise((_resolve, reject) => {
      init.signal!.addEventListener("abort", () => reject(init.signal!.reason), { once: true });
    }));
    const result = read("/api/test", true, new AbortController().signal);
    deadline.abort(new Error("deadline"));
    await expect(result).rejects.toThrow("deadline");
    expect(timeout).toHaveBeenCalledWith(25000);
    vi.stubGlobal("fetch", async () => new Response('{"ok":true}', { status: 200 }));
    await read("/api/test"); expect(timeout).toHaveBeenCalledWith(18000);
  });
});

describe("KD research contract", () => {
  it("normalizes accepted equity prefixes without rewriting the numeric symbol", () => {
    expect(normalizeCode("SH600519")).toBe("sh600519");
    expect(normalizeCode("Sz000333")).toBe("sz000333");
    expect(normalizeCode("usSOXX")).toBe("usSOXX");
  });
  it("routes futures to futures APIs and never offers company finance for them or indices", () => {
    expect(detailRequests("nf_AU0").minute).toBe(
      "/api/future-minute?code=nf_AU0",
    );
    expect(detailRequests("hf_GC").quote).toBe("/api/futures?list=hf_GC");
    expect(detailRequests("nf_AU0").equity).toBe(false);
    expect(detailRequests("sh000001").equity).toBe(false);
    expect(detailRequests("600519").equity).toBe(true);
  });
  it("formats known financial field units without scaling report percentages", () => {
    expect(moneyYi(92278072083.21)).toBe("922.78 亿元");
    expect(fractionPercent(0.856909)).toBe("85.69%");
    expect(displayNumber(89.5552)).toBe("89.56");
    expect(formatTime("�ƽ�")).toBe("时间未核验");
    expect(formatTime("2026-10-23T17:05:00.000-0400")).toContain("-0400");
  });
  it("distinguishes date-only evidence and formats provider timestamps for reading", () => {
    expect(formatTime("20261023161458")).toBe("2026-10-23 16:14:58");
    expect(formatTime("20261023")).toBe("2026-10-23（交易日精度）");
    expect(
      healthSummary({
        components: [
          {
            id: "pool",
            status: "ok",
            asOf: "20261023",
            dataMode: "session_date_verified",
          },
        ],
      }),
    ).toContain("1 项时刻未核");
  });
  it("does not display empty failed pools as zero and normalizes only valid equity codes", () => {
    expect(poolCount({ id: "limit_up", status: "error", rows: [] })).toBeNull();
    expect(
      poolCount({ id: "limit_up", status: "ok", total: 0, rows: [] }),
    ).toBe(0);
    expect(normalizeCode("600519")).toBe("sh600519");
    expect(normalizeCode("BTCUSDT")).toBe("BTCUSDT");
    expect(normalizeCode("usINX")).toBe("usINX");
  });
  it("has five equal-capability primary destinations", () => {
    expect(NAV.map((n) => n.path)).toEqual([
      "/",
      "/mainline",
      "/news",
      "/review",
      "/research",
    ]);
  });
  it("never changes missing values into zero", () => {
    expect(displayNumber(null)).toBe("—");
    expect(displayNumber(undefined)).toBe("—");
    expect(displayNumber(0)).toBe("0.00");
  });
  it("does not mistake build success for market data health", () => {
    expect(healthSummary({ status: "ok", components: [] })).toContain("未核验");
    expect(
      healthSummary({
        components: [
          { id: "industry", status: "partial", dataMode: "unverified" },
        ],
      }),
    ).toContain("待核验");
  });
  it("keeps source time unknown when only fetched time is supplied", () => {
    expect(sourceTime({ fetchedAt: "2026-10-25" })).toBe("行情时间未核验");
    expect(sourceTime({ asOf: "2026-10-23" })).toBe("2026-10-23");
  });
  it("rejects javascript and external protocol links", () => {
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl("https://www.cls.cn/detail/1")).toContain("https://");
    expect(safeUrl("//example.com")).toBeNull();
  });
  it("only computes failed-board ratio for matching dated pools", () => {
    expect(
      poolRatio(
        { asOf: "2026-10-23", total: 10 },
        { asOf: "2026-10-22", total: 2 },
      ),
    ).toBeNull();
    expect(
      poolRatio(
        { asOf: "2026-10-23", total: 8 },
        { asOf: "2026-10-23", total: 2 },
      ),
    ).toBe(20);
    expect(poolRatio({ total: 8 }, { total: 2 })).toBeNull();
  });
  it("provides eight modules and three conditional scripts, never old triggers as current", () => {
    expect(REVIEW_SECTIONS).toHaveLength(8);
    expect(SCENARIOS).toHaveLength(3);
    for (const s of SCENARIOS)
      for (const k of ["action", "trigger", "invalidation", "risk"])
        expect(s[k as keyof typeof s]).toBeTruthy();
    expect(archive.sections).toHaveLength(8);
    expect(archive.date).toBe("2026-10-21");
    expect(
      archive.sections.find((s) => s.id === "scenarios")?.missing,
    ).toContain("已经过期");
    expect(JSON.stringify(SCENARIOS)).not.toContain("3725");
  });
});
