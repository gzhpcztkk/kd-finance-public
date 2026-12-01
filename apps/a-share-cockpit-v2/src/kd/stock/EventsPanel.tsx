import type { EventsPayload, ResearchResult } from "./types";
import { SourcePanel } from "./SourcePanel";

const hosts = new Set(["www.cninfo.com.cn", "static.cninfo.com.cn", "www.sse.com.cn", "www.szse.cn", "www.bse.cn"]);
export function officialEvidenceUrl(value: string): string | null {
  if (typeof value !== "string" || value.length > 400 || /[\x00-\x20\x7f\\%]/.test(value) || value.split("/").some(part => part === "." || part === "..")) return null;
  try { const u = new URL(value); return u.protocol === "https:" && hosts.has(u.hostname) && !u.port && !u.username && !u.password && !u.search && !u.hash && (u.hostname !== "static.cninfo.com.cn" || /^\/finalpage\/[A-Za-z0-9_./-]+\.pdf$/i.test(u.pathname)) ? value : null; } catch { return null; }
}
export function EventsPanel({ code, result, compact = false }: { code: string; result?: ResearchResult<EventsPayload>; compact?: boolean }) {
  const payload = result?.code === code && result.state !== "unavailable" ? result.data : null;
  const items = payload?.items.filter(item => item.code === code && item.verifiedIssuer === true && item.kind === "filing" && item.publisher === "CNINFO" && item.publishedAt && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(item.publishedAt) && Number.isFinite(Date.parse(item.publishedAt)) && item.publishedAt.slice(0, 10) >= payload.coverage.start && item.publishedAt.slice(0, 10) <= payload.coverage.end && officialEvidenceUrl(item.url)?.startsWith("https://static.cninfo.com.cn/") && item.url.split("/").at(-1)?.toLowerCase() === `${item.id}.pdf`.toLowerCase()) ?? [];
  const links = result?.code === code ? payload?.searchLinks ?? result?.navigation?.searchLinks ?? [] : [];
  return <section className="kd-stock-card kd-stock-events"><h2>{compact ? "公司公告摘要" : "公司公告 · 原始证据"}</h2>
    {payload && <p className="kd-muted">{payload.coverage.start} — {payload.coverage.end} · 近 {payload.coverage.lookbackDays} 天 · {payload.coverage.complete ? "已返回窗口完整" : "部分覆盖 / 有截断"} · 返回 {payload.coverage.received} / 报告 {payload.coverage.reportedTotal} 条</p>}
    {items.length ? <ul>{items.slice(0, compact ? 3 : 20).map(item => <li key={`${item.id}-${item.publishedAt}`}><a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a><small>{code} · 发布 {item.publishedAt}</small></li>)}</ul> : <p className="kd-muted">{payload?.sourceStatus === "verified_empty_window" && payload.items.length === 0 ? "已核验查询窗口内未返回公告；不等于无风险。" : result ? "公告不可用或记录未通过身份 / 日期 / 链接核验；不等于无公告。" : "正在等待公告证据；不以快讯替代。"}</p>}
    {compact && items.length > 3 && <p>其余已返回记录见评估栏目。</p>}
    {!!links.length && <details><summary>官方检索导航（非公告记录）</summary>{links.map(link => officialEvidenceUrl(link.url) && <p key={link.url}><a href={link.url} target="_blank" rel="noopener noreferrer">查看公告检索</a></p>)}</details>}
    <SourcePanel label="公告数据" result={result} />
    <p className="kd-muted">仅展示原始标题与官方链接；未提取正文，不自动判定利好、利空或交易许可。</p>
  </section>;
}
