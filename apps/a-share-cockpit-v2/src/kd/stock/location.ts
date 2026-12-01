export type StockPanel = "overview" | "price" | "flow" | "evidence" | "finance";
export interface StockLocation { code: string; panel: StockPanel }
const panels: readonly string[] = ["overview", "price", "flow", "evidence", "finance"];
export function readStockLocation(hash: string): StockLocation | null {
  if (!hash.startsWith("#")) return null;
  const params = new URLSearchParams(hash.slice(1));
  if ([...params.keys()].some(key => key !== "stock" && key !== "panel") ||
      params.getAll("stock").length !== 1 || params.getAll("panel").length > 1) return null;
  const code = params.get("stock")!;
  const panel = params.get("panel") ?? "overview";
  return /^(sh|sz|bj)\d{6}$/.test(code) && panels.includes(panel) ? { code, panel: panel as StockPanel } : null;
}
export function stockHash(location: StockLocation): string {
  const hash = `#${new URLSearchParams({ stock: location.code, panel: location.panel })}`;
  return readStockLocation(hash) ? hash : "";
}
export function withoutStockHash(hash: string): string { return readStockLocation(hash) ? "" : hash; }
