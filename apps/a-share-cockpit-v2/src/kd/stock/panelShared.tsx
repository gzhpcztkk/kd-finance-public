import type { Provenance, ResearchResult } from "./types";
import { modeLabel } from '../model';

export function ProvenanceNote({ value }: { value: Provenance | null | undefined }) {
  if (!value) return <p className="kd-warning">数据时间未核验。</p>;
  return <div className="kd-stock-provenance">
    <p>数据日期：{value.asOf ?? "未核验"} · {modeLabel(value.dataMode)} · 单位 {value.unit} · {value.adjustment === "qfq" ? "前复权" : value.adjustment === "none" ? "不复权" : "复权未核验"}</p>
    <p>覆盖 {value.received} / {value.expected ?? "未知"} · {value.complete ? "完整" : "部分 / 未确认完整"} · {value.stale === true ? "已过期" : value.stale === false ? "未标记过期（非实时保证）" : "过期状态未知"}</p>
  </div>;
}
export function ResultNote({ result }: { result?: ResearchResult<unknown> }) {
  if (!result) return null;
  const label = {ok:'数据已返回',partial:'部分数据缺失，结论需保留',conflict:'数据存在冲突，暂不用于确认结论',unavailable:'数据暂不可用，请稍后刷新'};
  return <p className={result.state === 'ok' ? 'kd-muted' : 'kd-warning'}>{label[result.state]}{result.verification === 'conflict' && result.state !== 'conflict' ? '；数据存在冲突' : ''}</p>;
}
