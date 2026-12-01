import { formatTime, modeLabel } from "../model";
import type { Provenance, ResearchHealthPayload, ResearchResult } from "./types";
import { useResearch } from "./readResearch";
import { Status } from "../shared";

const stateLabel = { ok: "已返回", partial: "部分覆盖", conflict: "存在冲突，待核验", unavailable: "不可用" };

/** Display only quality/date information. Full provenance stays in the API. */
export function SourcePanel({ label, result, provenance, stale = false }: { label: string; result?: ResearchResult<unknown>; provenance?: Provenance | null; selectionReason?: string; stale?: boolean }) {
  const p = provenance ?? result?.provenance;
  return <div className="kd-stock-source kd-stock-source-item">
    <p>{label} · {result ? stateLabel[result.state] : "未返回"}{stale ? " · 上次快照" : ""}</p>
    <p className="kd-muted">数据日期：{p?.asOf ?? "未核验"} · {modeLabel(p?.dataMode)}{p?.stale === true ? " · 已过期" : p?.stale == null ? " · 时效未核验" : ""}</p>
    {p && !p.complete && <p className="kd-warning">覆盖 {p.received} / {p.expected ?? "未知"}，尚不完整。</p>}
    {(result?.state === "conflict" || result?.verification === "conflict") && <p className="kd-warning">数据存在冲突，暂不用于确认结论。</p>}
  </div>;
}

export function ResearchHealthContent({ result }: { result?: ResearchResult<ResearchHealthPayload> }) {
  const channels = result?.data?.channels;
  const count = (status: string) => channels?.filter(c => c.status === status).length ?? 0;
  const times = channels?.map(c => c.lastAttemptAt).filter((t): t is number => typeof t === 'number' && Number.isFinite(t)) ?? [];
  return <div className="kd-stock-source"><h3>数据更新状态</h3>
    {channels ? <><p>已返回 {count('ok')} · 部分返回 {count('partial')} · 不可用 {count('error')} · 未检查 {count('not_checked')}</p>
      <p className="kd-muted">最近检查：{times.length ? formatTime(new Date(Math.max(...times)).toISOString()) : '尚未检查'}（非行情时间）</p>
      <p className="kd-muted">未检查不等于不可用；以各项数据日期为准。</p></> : <p>更新状态暂不可用。</p>}
  </div>;
}

export function ResearchHealth({ refresh = 0 }: { refresh?: number }) {
  const health = useResearch<ResearchHealthPayload>("/api/research-health", refresh);
  return <><Status {...health} /><ResearchHealthContent result={health.data} /></>;
}
