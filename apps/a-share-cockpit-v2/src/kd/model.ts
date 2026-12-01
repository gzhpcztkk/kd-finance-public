export const NAV = [
  { path: "/", label: "总览", icon: "◫" },
  { path: "/mainline", label: "主线", icon: "⌁" },
  { path: "/news", label: "快讯", icon: "≋" },
  { path: "/review", label: "复盘", icon: "▤" },
  { path: "/research", label: "研究", icon: "⌕" },
];
export const REVIEW_SECTIONS = [
  "全市场横截面",
  "情绪周期 · 支持与反证",
  "主线与梯队",
  "日内路径",
  "核心股与结构",
  "事件与反证",
  "明日三脚本",
  "计划复核与本轮优化",
];
export const SCENARIOS = [
  {
    name: "强于强",
    trigger:
      "指数回踩守住新确认的平台，核心前排与中军同强，量能配合。具体价位待最新结构核验。",
    action: "仅重审通过 18 维与净 2R 的候选，不追离结构过远的价格。",
    invalidation: "跌回确认平台，或核心放量转弱，取消资格。",
    risk: "未确认仅观察；确认后按止损距离核仓，禁止直接追涨。",
  },
  {
    name: "分歧转一致",
    trigger: "分歧低点不破、量能收敛，随后放量收回平台；待分钟与订单流确认。",
    action: "记录修复路径，重核板块扩散、前排资格与风险收益。",
    invalidation: "再次破低或无量修复，不认定弱转强。",
    risk: "不摊低成本；结构未确认不增加风险。",
  },
  {
    name: "直接转弱",
    trigger: "指数关键结构失守不能收回，或高位梯队持续负反馈。价位待核。",
    action: "空仓 / 降仓，管住手。No forced trade。",
    invalidation: "只有新结构形成且量价、板块同步确认后才重审。",
    risk: "优先核结构风险；T+1 下保留现金，不无条件抄底。",
  },
];
export type Row = Record<string, unknown>;
export function poolCount(component?: Component): number | null {
  if (!component || component.status !== "ok") return null;
  return typeof component.total === "number" ? component.total : null;
}
export function normalizeCode(code: string): string {
  if (/^(?:sh|sz|bj|nq)\d{6}$/i.test(code))
    return code.slice(0, 2).toLowerCase() + code.slice(2);
  if (!/^\d{6}$/.test(code)) return code;
  return `${code.startsWith("6") ? "sh" : /^[489]/.test(code) ? "bj" : "sz"}${code}`;
}
export function detailRequests(code: string) {
  const normalized = normalizeCode(code),
    future = /^(hf_|nf_|BTC)/.test(normalized);
  return {
    normalized,
    session: /^(?:sh|sz|bj|nq)\d{6}$/.test(normalized)
      ? ("ashare" as const)
      : ("h24" as const),
    equity: /^(?:sh[569]\d{5}|sz[012]\d{5}|sz30\d{4}|bj[489]\d{5})$/.test(
      normalized,
    ),
    quote: `/api/${future ? "futures" : "quotes"}?${future ? "list" : "codes"}=${encodeURIComponent(normalized)}`,
    minute: `/api/${future ? "future-minute" : "minute"}?code=${encodeURIComponent(normalized)}`,
  };
}
export interface Component {
  id: string;
  label?: string;
  status?: string;
  source?: string;
  asOf?: string | null;
  fetchedAt?: string;
  dataMode?: string;
  stale?: boolean | null;
  coverage?: { expected?: number; received?: number; complete?: boolean };
  note?: string;
  error?: string | null;
  rows?: Row[];
  total?: number;
  quoteVerification?: {
    state: 'verified' | 'partial' | 'unavailable'; expected: number | null; verified: number;
    minTime: string | null; maxTime: string | null;
  };
}
export interface IntradayEvidence {
  version: string;
  state: 'ok' | 'unavailable' | 'paused' | 'closed';
  label: string; tradeDate: string | null; checkedAt: string;
  asOf: string | null; latestAsOf: string | null; reasons: string[];
  metrics: null | {up:number;down:number;flat:number;noTrade:number;total:number;breadthRatio:number;indexUp:number;indexDown:number;indexFlat:number};
}
export interface Market {
  status?: string;
  checkedAt?: string;
  calendar?: {
    status?: string;
    date?: string;
    session?: string;
    lastCompletedSession?: string;
    isOpen?: boolean;
    note?: string;
  };
  components: Component[];
  intraday?: IntradayEvidence;
}
export interface Meta {
  sources?: string[];
  fetchedAt?: string;
  asOf?: string | null;
  dataMode?: string;
  status?: string;
  warnings?: string[];
  unavailableCodes?: string[];
}
export interface Envelope<T> {
  data: T;
  meta?: Meta;
  source?: string | null;
  asof?: string | null;
}
export const base = import.meta.env.VITE_KD_BASE === "/v2" ? "/v2" : "";
export function displayNumber(value: unknown, digits = 2): string {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString("zh-CN", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      })
    : "—";
}
export function text(value: unknown): string {
  return value == null ? "—" : String(value);
}
export function safeUrl(value: unknown): string | null {
  if (typeof value !== "string" || !/^https?:\/\//i.test(value)) return null;
  try {
    const u = new URL(value);
    return u.username || u.password ? null : u.href;
  } catch {
    return null;
  }
}
export function sourceTime(value: {
  asOf?: string | null;
  fetchedAt?: string;
}): string {
  return value.asOf || "行情时间未核验";
}
export function healthSummary(m?: Market): string {
  if (!m?.components.length) return "数据未核验";
  const pending = m.components.filter(
    (c) =>
      c.status !== "ok" || c.stale || !c.asOf || c.dataMode === "unverified",
  );
  const unknown = m.components.filter(
    (c) =>
      !c.asOf ||
      c.dataMode === "unverified" ||
      c.dataMode === "session_date_verified" ||
      c.dataMode === "daily_close",
  );
  return `${pending.length} 项待核验 / 降级 · ${unknown.length} 项时刻未核`;
}
export function formatTime(value: unknown): string {
  if (typeof value !== "string" || !value) return "时间未核验";
  if (/^\d{14}$/.test(value))
    return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)} ${value.slice(8, 10)}:${value.slice(10, 12)}:${value.slice(12, 14)}`;
  if (/^\d{8}$/.test(value))
    return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}（交易日精度）`;
  if (
    /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$/.test(
      value,
    )
  )
    return value.replace("T", " ").replace(/\.\d{3,}/, "");
  if (/^\d{2}:\d{2}(?::\d{2})?$/.test(value)) return `${value}（日期未核）`;
  return value === "行情时间未核验" ? value : "时间未核验";
}
export function moneyYi(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${displayNumber(value / 1e8)} 亿元`
    : "—";
}
/** Eastmoney MAINOP MBI_RATIO / MBR_RATIO are fractions; F10 report ratios are already percentages. */
export function fractionPercent(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${displayNumber(value * 100)}%`
    : "—";
}
export function statusLabel(status?: string): string {
  return (
    (
      {
        ok: "已取得",
        partial: "部分覆盖",
        degraded: "降级",
        error: "不可用",
        unavailable: "不可用",
      } as Record<string, string>
    )[status || ""] || "待核验"
  );
}
export function staleLabel(stale?: boolean | null): string {
  return stale === true
    ? "已过期"
    : stale === false
      ? "未标记过期"
      : "过期状态未知";
}
export function poolRatio(
  up: { asOf?: string | null; total?: number },
  failed: { asOf?: string | null; total?: number },
): number | null {
  const date = (s?: string | null) => s?.replace(/-/g, "").slice(0, 8);
  if (
    !up.asOf ||
    !failed.asOf ||
    date(up.asOf) !== date(failed.asOf) ||
    typeof up.total !== "number" ||
    typeof failed.total !== "number" ||
    up.total + failed.total <= 0
  )
    return null;
  return (failed.total / (up.total + failed.total)) * 100;
}
export function modeLabel(mode?: string): string {
  return (
    (
      {
        latest_close: "最近收盘",
        daily_close: "日频收盘 · 非实时",
        live: "源标记实时 · 需核时间",
        historical: "历史",
        intraday_snapshot: "盘中快照",
        historical_daily: "历史日线",
        session_date_verified: "交易日已核 · 时刻未知",
        unverified: "时间未核验",
      } as Record<string, string>
    )[mode || ""] ||
    "未核验"
  );
}
export async function read<T>(path: string, native = false, signal?: AbortSignal): Promise<T> {
  if (!path.startsWith("/api/")) throw new Error("仅允许同源只读 API");
  const timeout = AbortSignal.timeout(native ? 25000 : 18000);
  const response = await fetch(`${base}${path}`, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    credentials: "same-origin",
  });
  const body = await response.json();
  if (!response.ok || (!native && !body.ok))
    throw new Error(body.error || `数据不可用 (${response.status})`);
  return body as T;
}
