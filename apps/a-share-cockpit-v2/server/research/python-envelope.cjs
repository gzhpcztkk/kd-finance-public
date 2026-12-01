'use strict';
const REASONS = new Set(['INVALID_REQUEST', 'PERMISSION_DENIED', 'SOURCE_UNAVAILABLE', 'RATE_LIMITED', 'TIMEOUT', 'CALENDAR_UNAVAILABLE', 'INVALID_CALENDAR', 'INVALID_ENVELOPE', 'INVALID_SCHEMA', 'EMPTY_DATA', 'PAGINATION_UNVERIFIED', 'VOLUME_UNIT_UNVERIFIED', 'FLOW_CROSSCHECK_FAILED', 'INVALID_FLOW', 'INVALID_DATE', 'OUT_OF_WINDOW', 'WRONG_SYMBOL', 'INVALID_TIMESTAMP', 'DAILY_CROSSCHECK_COVERAGE', 'INVALID_ROWS', 'INVALID_FLOW_SUM']);
const error = reason => ({ status: 'error', reason: REASONS.has(reason) ? reason : 'SOURCE_UNAVAILABLE', data: null, provenance: null, warnings: [], attempts: [] });
const keysOnly = (v, keys) => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).every(k => keys.includes(k));
const date = s => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))?$/.test(s);
const numeric = v => v === null || (typeof v === 'number' && Number.isFinite(v));
function provenance(p, meta) {
  const keys = ['dataset', 'frequency', 'universeId', 'timestampPrecision', 'provider', 'channel', 'upstreamOrigin', 'methodologyVersion', 'tradeDate', 'asOf', 'fetchedAt', 'dataMode', 'stale', 'unit', 'adjustment', 'expected', 'received', 'complete'];
  const reference = ['context', 'events'].includes(meta.dataset);
  if (meta.dataset === 'market') return keysOnly(p,keys) && keys.every(k=>Object.hasOwn(p,k)) && p.dataset==='market' && p.provider===meta.envelopeProvider && p.channel===meta.channel && p.upstreamOrigin===meta.upstreamOrigin && p.methodologyVersion===meta.methodologyVersion &&
    p.universeId===require('./market.cjs').UNIVERSE && p.frequency==='daily' && p.timestampPrecision==='trade_date' && date(p.tradeDate) && p.asOf===p.tradeDate && date(p.fetchedAt) && Number.isFinite(Date.parse(p.fetchedAt)) && p.tradeDate<=p.fetchedAt.slice(0,10) &&
    ['latest_close','historical'].includes(p.dataMode) && p.stale===(p.dataMode==='historical') && p.unit==='ratio' && p.adjustment==='none' && p.expected===3 && Number.isInteger(p.received) && p.received>0 && p.received<=3 && typeof p.complete==='boolean';
  if (!keysOnly(p, keys) || !keys.every(key => Object.hasOwn(p, key)) ||
    p.provider !== meta.envelopeProvider || p.upstreamOrigin !== meta.upstreamOrigin ||
    p.dataset !== meta.dataset || p.channel !== meta.channel || p.methodologyVersion !== meta.methodologyVersion ||
    !(reference ? p.tradeDate === null && p.asOf === null : date(p.tradeDate) && date(p.asOf)) || !date(p.fetchedAt) || !['live', 'intraday_snapshot', 'latest_close', 'historical', 'unverified'].includes(p.dataMode) ||
    typeof p.stale !== 'boolean' || p.unit !== (reference ? 'none' : 'CNY') || p.adjustment !== (meta.dataset === 'prices' ? 'qfq' : 'none')) return false;
  if (reference) return Number.isFinite(Date.parse(p.fetchedAt)) && p.frequency === (meta.dataset === 'context' ? 'reference' : 'event') && p.timestampPrecision === 'unknown' && p.universeId === null &&
    p.dataMode === 'unverified' && p.stale === true && typeof p.complete === 'boolean' && ['expected', 'received'].every(k => Number.isSafeInteger(p[k]) && p[k] >= 0) &&
    p.received <= (meta.dataset === 'context' ? 1 : 20) && p.expected >= p.received;
  const enums = { frequency: ['daily', 'tick'], timestampPrecision: ['trade_date', 'second'], provider: ['Tencent', 'Tushare', 'Eastmoney'], upstreamOrigin: [null, 'Tencent', 'Eastmoney', 'THS'], universeId: [null], complete: [true, false] };
  if (Object.entries(enums).some(([key, values]) => Object.hasOwn(p, key) && !values.includes(p[key]))) return false;
  return ['expected', 'received'].every(key => !Object.hasOwn(p, key) || (Number.isInteger(p[key]) && p[key] >= 0 && p[key] <= 180));
}
function rows(values, cap, bar) {
  const keys = bar ? ['date', 'open', 'high', 'low', 'close', 'volumeHands', 'amountYuan'] : ['date', 'mainNetYuan', 'mainNetPct', 'largeNetYuan', 'extraLargeNetYuan', 'buyYuan', 'sellYuan', 'netYuan', 'netDefinition', 'supplierBucketsYuan'];
  return Array.isArray(values) && values.length > 0 && values.length <= cap && values.every(row => {
    if (!keysOnly(row, keys) || !date(row.date)) return false;
    if (bar && !['open', 'high', 'low', 'close', 'volumeHands'].every(k => typeof row[k] === 'number' && Number.isFinite(row[k]) && row[k] >= 0)) return false;
    return Object.entries(row).every(([k, v]) => {
      if (k === 'date') return true;
      if (k === 'netDefinition') return v === 'supplier active-order L2 net; not bucket difference or main net' || v === 'THS supplier net; not asserted equivalent to Eastmoney main net';
      if (k === 'supplierBucketsYuan') return keysOnly(v, ['buy_sm', 'sell_sm', 'buy_md', 'sell_md', 'buy_lg', 'sell_lg', 'buy_elg', 'sell_elg', 'lgNet', 'mdNet', 'smNet']) && Object.values(v).every(numeric);
      return numeric(v);
    });
  });
}
function checkedEnvelope(value, meta, expectedCode) {
  if (!keysOnly(value, ['status', 'reason', 'data', 'provenance', 'warnings', 'attempts', 'retryAfterMs']) || !['ok', 'partial', 'error'].includes(value.status)) return error('INVALID_ENVELOPE');
  if (value.status === 'error') return { ...error(value.reason), ...(Number.isFinite(value.retryAfterMs) && value.retryAfterMs > 0 ? { retryAfterMs: value.retryAfterMs } : {}) };
  if (!provenance(value.provenance, meta)) return error('INVALID_ENVELOPE');
  const d = value.data;
  if (meta.dataset === 'market') {
    if (!require('./market.cjs').validMarket(d) || expectedCode !== null || value.provenance.received!==d.days.length || value.provenance.tradeDate!==d.days.at(-1).date ||
        value.provenance.complete!==(d.days.length===3 && d.days.every(day=>day.complete)) || (value.status==='ok')!==value.provenance.complete ||
        (value.provenance.dataMode==='latest_close')!==(value.provenance.tradeDate===d.expectedDates.at(-1))) return error('INVALID_ENVELOPE');
  } else if (meta.dataset === 'prices') {
    if (!keysOnly(d, ['bars', 'stockIdentityVerified', 'identityEvidence']) || typeof d.stockIdentityVerified !== 'boolean' || !rows(d.bars, 180, true)) return error('INVALID_ENVELOPE');
    if (d.stockIdentityVerified ? !require('./price-identity.cjs').validPriceIdentity(d.identityEvidence, expectedCode, value.provenance, d.bars) : d.identityEvidence != null) return error('INVALID_ENVELOPE');
  } else if (meta.dataset === 'context') {
    if (!require('./context.cjs').validContext(d) || value.status !== 'partial' || value.provenance.complete !== false ||
        (expectedCode && d.identity && d.identity.code !== expectedCode)) return error('INVALID_ENVELOPE');
  } else if (meta.dataset === 'events') {
    if (!require('./events.cjs').validEvents(d) || value.provenance.complete !== d.coverage.complete || value.provenance.received !== d.coverage.received ||
        value.provenance.expected !== d.coverage.reportedTotal || (value.status === 'ok') !== d.coverage.complete ||
        d.items.some(e => (expectedCode && e.code !== expectedCode) || Date.parse(e.publishedAt) > Date.parse(value.provenance.fetchedAt))) return error('INVALID_ENVELOPE');
  } else {
    if (!keysOnly(d, ['snapshot', 'snapshotProvenance', 'series']) || !Array.isArray(d.series) || d.series.length > 1 ||
      (d.snapshot !== null && (!rows([d.snapshot], 1, false) || !provenance(d.snapshotProvenance, meta))) ||
      (d.snapshot === null && d.snapshotProvenance !== null) ||
      !d.series.every(s => keysOnly(s, ['methodologyVersion', 'provenance', 'rows']) && s.methodologyVersion === meta.methodologyVersion && provenance(s.provenance, meta) && rows(s.rows, 20, false)) ||
      (!d.snapshot && !d.series.length)) return error('INVALID_ENVELOPE');
  }
  // Raw warning/attempt strings never cross this boundary. Useful data and its
  // original time/definition are retained; fixed scope warning is server-owned.
  return { status: value.status, data: d, provenance: value.provenance,
    warnings: ['Stock identity and other-board qualification require separate context.', ...(meta.warningCodes || []), ...(value.status === 'partial' ? ['PARTIAL_COVERAGE'] : [])], attempts: [] };
}
function parseEnvelope(value, meta, expectedCode) {
  try { return checkedEnvelope(value, meta, expectedCode); }
  catch { return error('INVALID_ENVELOPE'); }
}
module.exports = { parseEnvelope };
