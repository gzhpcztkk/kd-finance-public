import { useEffect } from "react";
import { Detail } from "../detail";
import { useResearch } from "./readResearch";
import { Workspace } from "./Workspace";
import { researchIdentity } from "./identity";
import type { StockLocation, StockPanel } from "./location";
import type { ContextPayload } from "./types";

export function ResearchEntry({ location, name, refresh, onPanel, onClose, onRefresh }: {
  location: StockLocation; name?: string; refresh: number; onPanel: (panel: StockPanel) => void; onClose: () => void; onRefresh?: () => void;
}) {
  const knownIndex = location.code === "sh000001";
  const context = useResearch<ContextPayload>(knownIndex ? null : `/api/research?code=${encodeURIComponent(location.code)}&part=context`, refresh);
  // A retained same-path snapshot is not a fresh identity confirmation after an error.
  const identity = researchIdentity(location.code, context.data, context);
  useEffect(() => {
    document.getElementById("kd-detail-title")?.focus();
  }, [location.code, context.loading, identity]);
  if (context.loading) return (
    <div className="kd-stock-overlay">
      <section className="kd-stock-pending" role="dialog" aria-modal="true" aria-labelledby="kd-detail-title">
        <h1 id="kd-detail-title" tabIndex={-1}>正在核验证券身份</h1>
        <p role="status">{location.code} · 等待股票主表精确匹配，不提前授予个股研究资格。</p>
        <button onClick={onClose}>返回列表</button>
      </section>
    </div>
  );
  if (identity === "stock" && context.data) return <Workspace code={location.code} panel={location.panel} context={context.data} refresh={refresh} onPanel={onPanel} onClose={onClose} onRefresh={onRefresh} />;
  return <Detail code={location.code} name={name} refresh={refresh} onClose={onClose} manageFocus={false}
    identityWarning={knownIndex ? "指数品种，保留原行情视图；不进入个股评估。" : identity === "unverified" ? (context.error ? "证券身份核验失败（服务不可用或 503），仅展示未核验行情；不进入个股评估。" : "证券身份尚未核验，或返回身份不匹配；仅展示行情，不进入个股评估。") : undefined} />;
}
