import { describe, expect, it } from "vitest";
import { researchReturnFocus } from "./focus";

describe("research return focus", () => {
  const search = { isConnected: true, id: "search" };
  const content = { isConnected: true, id: "kd-content" };
  it("restores an opener that remained mounted", () => {
    const opener = { isConnected: true, id: "stock-row" };
    expect(researchReturnFocus(opener, search, content)).toBe(opener);
  });
  it("returns to search when the clicked name-result row unmounted", () => {
    const opener = { isConnected: false, id: "name-result" };
    expect(researchReturnFocus(opener, search, content)).toBe(search);
  });
  it("returns direct links to main content and tolerates absent fallbacks", () => {
    expect(researchReturnFocus(null, search, content)).toBe(content);
    expect(researchReturnFocus({ isConnected: false, id: "name-result" }, null, content)).toBe(content);
    expect(researchReturnFocus(null, search, null)).toBe(search);
    expect(researchReturnFocus(null, null, null)).toBeNull();
  });
});
