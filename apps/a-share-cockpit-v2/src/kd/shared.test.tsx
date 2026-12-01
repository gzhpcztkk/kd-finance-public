import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Minimal hook scheduler: no new DOM/test-renderer dependency; exercise the real
// useRead lifecycle, fetch and AbortSignal rather than mocking useRead itself.
const hooks = vi.hoisted(() => ({
  value: undefined as unknown,
  initialized: false,
  deps: undefined as unknown[] | undefined,
  pending: undefined as (() => (() => void) | void) | undefined,
  cleanup: undefined as (() => void) | undefined,
}));
vi.mock("react", async (original) => ({
  ...await original<typeof import("react")>(),
  useState: (initial: unknown) => {
    if (!hooks.initialized) { hooks.value = initial; hooks.initialized = true; }
    return [hooks.value, (update: unknown) => { hooks.value = typeof update === "function" ? update(hooks.value) : update; }];
  },
  useEffect: (effect: () => (() => void) | void, deps: unknown[]) => {
    if (!hooks.deps || deps.some((d, i) => d !== hooks.deps![i])) { hooks.deps = deps; hooks.pending = effect; }
  },
}));
import { useRead } from "./shared";

function render(path: string | null, refresh = 0) {
  const result = useRead<{ ok: true; name: string }>(path, refresh);
  if (hooks.pending) {
    hooks.cleanup?.();
    hooks.cleanup = hooks.pending() || undefined;
    hooks.pending = undefined;
  }
  return result;
}
async function settle() { for (let i = 0; i < 8; i++) await Promise.resolve(); }
const response = (name: string) => new Response(JSON.stringify({ ok: true, name }), { status: 200 });

beforeEach(() => {
  hooks.value = undefined; hooks.initialized = false; hooks.deps = undefined; hooks.pending = undefined; hooks.cleanup = undefined;
});
afterEach(() => { hooks.cleanup?.(); vi.unstubAllGlobals(); });

describe("useRead request isolation", () => {
  it("aborts replaced paths and unmounts, and never exposes previous stock data", async () => {
    const signals: AbortSignal[] = [];
    const resolvers: ((value: Response) => void)[] = [];
    vi.stubGlobal("fetch", (_url: string, init: RequestInit) => new Promise<Response>(resolve => {
      signals.push(init.signal as AbortSignal); resolvers.push(resolve);
    }));
    render("/api/a"); resolvers[0](response("A")); await settle();
    expect(render("/api/a").data?.name).toBe("A");
    expect(render("/api/b").data).toBeUndefined();
    expect(signals[0].aborted).toBe(true);
    expect(render("/api/b").stale).toBe(false);
    hooks.cleanup?.(); expect(signals[1].aborted).toBe(true);
    resolvers[1](response("B")); await settle();
    expect(render("/api/b").data).toBeUndefined();
  });
  it("retains only same-path refresh snapshots and explicitly marks them stale", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(response("A")).mockRejectedValueOnce(new Error("offline"));
    vi.stubGlobal("fetch", fetcher);
    render("/api/a"); await settle();
    expect(render("/api/a").stale).toBe(false);
    render("/api/a", 1); await settle();
    const failed = render("/api/a", 1);
    expect(failed.data?.name).toBe("A"); expect(failed.error).toBe("offline"); expect(failed.stale).toBe(true);
    expect(render("/api/b", 1).data).toBeUndefined();
    expect(render(null).data).toBeUndefined();
  });
  it("keeps the alive guard against transports that resolve after cancellation", async () => {
    const resolvers: ((value: Response) => void)[] = [];
    vi.stubGlobal("fetch", () => new Promise<Response>(resolve => resolvers.push(resolve)));
    render("/api/a"); render("/api/b");
    resolvers[1](response("B")); await settle();
    resolvers[0](response("A")); await settle();
    expect(render("/api/b").data?.name).toBe("B");
  });
});
