/** Browser contract mirrors the bounded, server-validated research envelopes. */
export type ResearchState = "ok" | "partial" | "conflict" | "unavailable";
export type DataMode = "live" | "intraday_snapshot" | "latest_close" | "historical" | "unverified";
export interface Provenance {
  dataset: string;
  frequency: "tick" | "minute" | "daily" | "event" | "reference";
  universeId: string | null;
  timestampPrecision: "second" | "minute" | "trade_date" | "unknown";
  provider: string | null;
  channel: string | null;
  upstreamOrigin: string | null;
  methodologyVersion: string;
  tradeDate: string | null;
  asOf: string | null;
  fetchedAt: string;
  dataMode: DataMode;
  stale: boolean | null;
  unit: string;
  adjustment: "qfq" | "none" | null;
  expected: number | null;
  received: number;
  complete: boolean;
}
export interface ResearchResult<T> {
  ok: true;
  schemaVersion: 1;
  code: string | null;
  state: ResearchState;
  data: T | null;
  provenance: Provenance | null;
  /** At most three real, registered and validated source records; never inferred. */
  components?: Provenance[];
  /** Bounded first aligned price mismatch per comparable pair, never full series. */
  comparisons?: PriceComparison[];
  attempts: { channel: string; status: "ok" | "partial" | "error"; reason: string | null }[];
  verification: "independent_match" | "single_origin" | "not_comparable" | "conflict";
  reason?: string;
  /** Outside data: links are navigation, never returned announcement records. */
  navigation?: EventsNavigation;
}
export type PriceComparison = { leftChannel: string; rightChannel: string } & (
  { state: "conflict"; date: string; field: "open" | "high" | "low" | "close" | "volumeHands" | "amountYuan"; leftValue: number; rightValue: number; delta: number }
  | { state: "not_comparable"; reason: "NO_ALIGNED_NUMERIC_DIFFERENCE" }
);
export interface Bar {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volumeHands: number | null;
  amountYuan: number | null;
}
export interface PriceIdentityEvidence {
  version: 'active-stock-basic-exact-v1';
  checkedAt: string;
  identity: NonNullable<ContextPayload['identity']>;
}
export interface PricesPayload { bars: Bar[]; stockIdentityVerified: boolean; identityEvidence?: PriceIdentityEvidence | null }
export interface FlowDay {
  date: string;
  mainNetYuan: number | null;
  mainNetPct: number | null;
  largeNetYuan: number | null;
  extraLargeNetYuan: number | null;
  buyYuan: number | null;
  sellYuan: number | null;
  netYuan?: number | null;
  netDefinition?: string;
  supplierBucketsYuan?: Partial<Record<"buy_sm" | "sell_sm" | "buy_md" | "sell_md" | "buy_lg" | "sell_lg" | "buy_elg" | "sell_elg" | "lgNet" | "mdNet" | "smNet", number | null>>;
}
export interface FlowSeries { methodologyVersion: string; provenance: Provenance; rows: FlowDay[] }
export interface FlowPayload { snapshot: FlowDay | null; snapshotProvenance: Provenance | null; series: FlowSeries[] }
export interface EventItem {
  id: string;
  code: string | null;
  title: string;
  publisher: string;
  publishedAt: string | null;
  eventAt: string | null;
  url: string;
  kind: "filing" | "policy" | "news";
  verifiedIssuer: boolean;
}
export interface OfficialSearchLink { publisher: string; label: string; url: string }
export interface EventsNavigation {
  searchLinks: OfficialSearchLink[];
  sourceStatus: "source_unavailable" | "unsupported_market" | "instrument_unverified";
  lookbackDays: 30;
}
export interface EventsPayload {
  items: EventItem[];
  searchLinks: OfficialSearchLink[];
  coverage: { start: string; end: string; lookbackDays: 30; reportedTotal: number; received: number; complete: boolean; truncated: boolean; pagesFetched: 1 };
  sourceStatus: "complete" | "partial" | "verified_empty_window";
}
export interface ContextPayload {
  securityKind: "stock" | "index" | "fund" | "unknown";
  industry: { code: string; name: string; provider: "Tushare/SW" | "Eastmoney"; membershipAsOf: string | null } | null;
  stockReturnPct: number | null;
  industryReturnPct: number | null;
  indexReturnPct: number | null;
  comparisonDate: string | null;
  frontRowEvidence: string[];
  identity: { code: string; tsCode: string; name: string; exchange: string; market: string; listDate: string; listStatus: "L"; provider: "Tushare" } | null;
  coverageReasons: string[];
  membershipEvidence?: { inDate: string; outDate: string | null; isNew: "Y" };
  comparisonEvidence?: { frequency: "daily"; tradeDate: string; stockCode: string; industryCode: string; indexCode: "399300.SZ"; indexName: "沪深300"; stockProvider: "Tushare"; industryProvider: "Tushare/SW"; indexProvider: "Tushare" };
}
export interface ResearchHealthPayload {
  channels: { channel: string; dataset: string; provider: string; upstreamOrigin: string | null; methodologyVersion: string; accepted: boolean; evidenceScope?: string; status: "ok" | "partial" | "error" | "not_checked"; lastAttemptAt: number | null; reason: string | null; failures: number; cooldownUntil: number | null }[];
}
export interface MarketCounts { total: number; covered: number; up: number; down: number; flat: number; suspended: number; noTrade: number; missing: number }
/** Historical price observations of a basket fixed on the preceding session; not a forecast. */
export interface T1Premium {
  version: 'prior-fixed-basket-t1-v1';
  basketDate: string | null;
  observationDate: string;
  adjustment: 'none';
  sampleCount: number;
  /** Number missing either opening or closing observation; means require each column complete. */
  missingCount: number;
  openMean: number | null;
  closeMean: number | null;
  samples: {code:string;height:number;openReturn:number|null;closeReturn:number|null}[];
}
export interface EmotionDay extends MarketCounts {
  t1Premium?: T1Premium;
  ladder?: {code: string; height: number}[] | null;
  date: string; universeId: string; complete: boolean; allA: MarketCounts;
  limitUp: number | null; failedClose: number | null; limitDown: number | null; height: number | null;
  breadth: number | null; seal: number | null; coreReturn: number | null;
  basketDate: string | null; basket: {code: string; height: number; return: number | null}[];
  supplierU: number | null; supplierD: number | null; supplierZ: number | null; downVerifiedCodes: string[]; upVerified: {code: string; height: number}[]; gaps: string[];
}
export interface MarketResearchPayload { universeId: string; expectedDates: string[]; priorDate: string; days: EmotionDay[] }
