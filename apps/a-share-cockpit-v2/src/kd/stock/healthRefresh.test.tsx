import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { Health, Overview } from "../market";
import { Review } from "../review";
import { useResearch } from "./readResearch";

vi.mock("./readResearch", () => ({ useResearch: vi.fn(() => ({ loading: false, stale: false })) }));
beforeEach(() => vi.clearAllMocks());
describe("research health refresh propagation", () => {
  it.each(["health", "overview", "review"])("%s forwards the current refresh generation to the passive health request", page => {
    renderToStaticMarkup(<MemoryRouter>{page === "health" ? <Health refresh={7} /> : page === "overview" ? <Overview refresh={7} onPick={() => {}} /> : <Review refresh={7} />}</MemoryRouter>);
    expect(useResearch).toHaveBeenCalledWith("/api/research-health", 7);
  });
});
