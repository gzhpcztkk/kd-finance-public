import { afterEach, describe, expect, it, vi } from "vitest";
import { read } from "./model";
afterEach(() => vi.unstubAllGlobals());
describe("private read-only boundaries", () => {
  it("refuses arbitrary request destinations", async () => {
    const fetcher = vi.fn();
    vi.stubGlobal("fetch", fetcher);
    await expect(read("https://evil.example/api/quotes")).rejects.toThrow(
      "同源",
    );
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("legacy source failure stays same origin even with a malicious apiBase query", async () => {
    vi.stubGlobal("window", {
      location: { search: "?apiBase=https://evil.example" },
    });
    const fetcher = vi.fn().mockRejectedValue(new Error("offline"));
    vi.stubGlobal("fetch", fetcher);
    const { api } = await import("../lib/api");
    await expect(api.quotes(["sh600519"])).rejects.toThrow("offline");
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0][0]).toBe("/api/quotes?codes=sh600519");
  });
});
