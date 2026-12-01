import { useEffect, useState } from "react";
import { base } from "../model";
import type { Provenance, ResearchResult } from "./types";
import { validEmotionPayload } from "./emotion";

const isRecord = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === "object" && !Array.isArray(value);
const exactKeys = (value: Record<string, unknown>, keys: string[]) => Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
const boundedText = (value: unknown): value is string => typeof value === "string" && value.length > 0 && value.length <= 160 && !/[<>\x00-\x1f\x7f]/.test(value);
const nullableText = (value: unknown) => value === null || boundedText(value);
const oneOf = (value: unknown, choices: string[]): value is string => typeof value === "string" && choices.includes(value);
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const count = (value: unknown) => finite(value) && Number.isSafeInteger(value) && value >= 0 && value <= 1e9;
const date = (value: unknown): value is string => typeof value === "string" && /^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))?$/.test(value) && Number.isFinite(Date.parse(value));
const provenanceKeys = ["dataset", "frequency", "universeId", "timestampPrecision", "provider", "channel", "upstreamOrigin", "methodologyVersion", "tradeDate", "asOf", "fetchedAt", "dataMode", "stale", "unit", "adjustment", "expected", "received", "complete"];
function provenanceRecord(value: unknown): value is Provenance {
  if (!isRecord(value) || !exactKeys(value, provenanceKeys)) return false;
  return boundedText(value.dataset) && boundedText(value.methodologyVersion) && boundedText(value.unit) &&
    [value.universeId, value.provider, value.channel, value.upstreamOrigin].every(nullableText) &&
    oneOf(value.frequency, ["tick", "minute", "daily", "event", "reference"]) && oneOf(value.timestampPrecision, ["second", "minute", "trade_date", "unknown"]) &&
    (value.tradeDate === null || date(value.tradeDate)) && (value.asOf === null || date(value.asOf)) && date(value.fetchedAt) &&
    oneOf(value.dataMode, ["live", "intraday_snapshot", "latest_close", "historical", "unverified"]) && (value.stale === null || typeof value.stale === "boolean") &&
    ["qfq", "none", null].includes(value.adjustment as string | null) && (value.expected === null || count(value.expected)) && count(value.received) && typeof value.complete === "boolean";
}
function optionalEvidence(body: Record<string, unknown>) {
  const components = body.components;
  if (Object.hasOwn(body, "components") && (!Array.isArray(components) || components.length > 3 || !components.every(provenanceRecord))) return false;
  if (!Object.hasOwn(body, "comparisons")) return true;
  const comparisons = body.comparisons;
  if (body.state !== "conflict" || !Array.isArray(comparisons) || comparisons.length > 3) return false;
  const channels = new Set((Array.isArray(components) ? components : []).map(component => component.channel));
  return comparisons.every(value => {
    if (!isRecord(value) || !boundedText(value.leftChannel) || !boundedText(value.rightChannel) || !channels.has(value.leftChannel) || !channels.has(value.rightChannel)) return false;
    if (value.state === "not_comparable") return exactKeys(value, ["state", "leftChannel", "rightChannel", "reason"]) && value.reason === "NO_ALIGNED_NUMERIC_DIFFERENCE";
    return value.state === "conflict" && exactKeys(value, ["state", "leftChannel", "rightChannel", "date", "field", "leftValue", "rightValue", "delta"]) && date(value.date) &&
      oneOf(value.field, ["open", "high", "low", "close", "volumeHands", "amountYuan"]) && finite(value.leftValue) && finite(value.rightValue) && finite(value.delta) && value.delta === value.rightValue - value.leftValue;
  });
}

/** A true flag needs the exact master record bound by the server to this price acquisition. */
function priceIdentity(body: Record<string, unknown>, code: string | null) {
  const data = body.data;
  if (!isRecord(data)) return true; // Unavailable/conflict envelopes remain handled by the reader.
  const e = data.identityEvidence;
  if (data.stockIdentityVerified !== true && e == null) return true;
  if (data.stockIdentityVerified !== true || !code || !/^(sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})$/.test(code) ||
      !isRecord(e) || !exactKeys(e, ['version','checkedAt','identity']) || e.version !== 'active-stock-basic-exact-v1' ||
      !isRecord(body.provenance) || e.checkedAt !== body.provenance.fetchedAt || typeof e.checkedAt !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-](?:0\d|1[0-4]):[0-5]\d)$/.test(e.checkedAt) ||
      !Number.isFinite(Date.parse(e.checkedAt)) || Date.parse(e.checkedAt) > Date.now()) return false;
  const i = e.identity;
  const calendarDay = (v:unknown):v is string => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) &&
    Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0,10) === v;
  return calendarDay(e.checkedAt.slice(0,10)) && isRecord(i) && exactKeys(i,['code','tsCode','name','exchange','market','listDate','listStatus','provider']) &&
    i.code === code && i.tsCode === `${code.slice(2)}.${code.slice(0,2).toUpperCase()}` &&
    i.exchange === ({sh:'SSE',sz:'SZSE',bj:'BSE'} as Record<string,string>)[code.slice(0,2)] &&
    boundedText(i.name) && i.name.length <= 80 && !!i.name.trim() && i.provider === 'Tushare' && i.listStatus === 'L' &&
    oneOf(i.market,['主板','创业板','科创板','北交所','中小板','CDR']) && calendarDay(i.listDate) &&
    i.listDate <= new Date(Date.parse(e.checkedAt)+8*3600000).toISOString().slice(0,10) &&
    calendarDay(body.provenance.tradeDate) && i.listDate <= body.provenance.tradeDate &&
    Array.isArray(data.bars) && data.bars.every(b=>isRecord(b) && calendarDay(b.date) && i.listDate as string <= b.date);
}

/** Only this reader accepts the research API's typed unavailable 503 envelope. */
export async function readResearch<T>(path: string, signal?: AbortSignal): Promise<ResearchResult<T>> {
  const market = path === '/api/research-market?days=3';
  if (!market && !/^\/api\/(?:research(?:\?|$)|research-health$)/.test(path)) throw new Error("仅允许同源研究只读 API");
  const response = await fetch(`${base}${path}`, { credentials: "same-origin", signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(18000)]) : AbortSignal.timeout(18000) });
  const body = await response.json();
  const code = path.startsWith("/api/research?") ? new URLSearchParams(path.split("?")[1]).get("code") : null;
  const valid = isRecord(body) && body.ok === true && body.schemaVersion === 1 && body.code === code && oneOf(body.state, ["ok", "partial", "conflict", "unavailable"]) &&
    oneOf(body.verification, ["independent_match", "single_origin", "not_comparable", "conflict"]) && Array.isArray(body.attempts) && body.attempts.length <= 3 && body.attempts.every(a => isRecord(a) && boundedText(a.channel) && oneOf(a.status, ["ok", "partial", "error"]) && (a.reason === null || boundedText(a.reason))) &&
    Object.hasOwn(body, "data") && Object.hasOwn(body, "provenance") && (body.state !== "unavailable" || (body.data === null && body.provenance === null)) && optionalEvidence(body) &&
    (!path.includes('part=prices') || priceIdentity(body, code)) &&
    (!market || body.state === 'unavailable' || validEmotionPayload(body.data) && provenanceRecord(body.provenance) && body.provenance.dataset==='market' && body.provenance.tradeDate===body.data.days.at(-1)?.date && body.provenance.received===body.data.days.length);
  if (!valid || (!response.ok && !(response.status === 503 && body.state === "unavailable"))) throw new Error(`研究数据不可用 (${response.status})`);
  return body as unknown as ResearchResult<T>;
}
export interface ResearchReadState<T> { path?: string | null; data?: ResearchResult<T>; error?: string; loading: boolean; stale: boolean }
export function researchStateForPath<T>(state: ResearchReadState<T>, path: string | null): ResearchReadState<T> {
  return state.path === path ? state : { loading: !!path, stale: false };
}
export function useResearch<T>(path: string | null, refresh = 0) {
  const [state, setState] = useState<ResearchReadState<T>>({ loading: !!path, stale: false });
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    if (!path) { setState({ path, loading: false, stale: false }); return; }
    setState(old => ({ ...(old.path === path ? old : {}), path, error: undefined, loading: true, stale: old.path === path && old.data !== undefined }));
    readResearch<T>(path, controller.signal).then(data => {
      if (alive) setState({ path, data, loading: false, stale: false });
    }).catch(error => {
      if (alive) setState(old => ({ ...(old.path === path ? old : {}), path, error: String(error.message || error), loading: false, stale: old.path === path && old.data !== undefined }));
    });
    return () => { alive = false; controller.abort(); };
  }, [path, refresh]);
  return researchStateForPath(state, path);
}
