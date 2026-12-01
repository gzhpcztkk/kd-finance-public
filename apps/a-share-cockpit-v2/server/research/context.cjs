'use strict';
const BOARD = /^(?:BK\d{4}|pt\d{8}|\d{6}\.SI)$/;
const safeText = s => typeof s === 'string' && s.length > 0 && s.length <= 80 && !/[<>\x00-\x1f\x7f]/.test(s);
const matches = (pattern, value) => typeof value === 'string' && pattern.test(value);
const keys = (v, allowed) => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).every(k => allowed.includes(k));
function validContext(d) {
  const required = ['securityKind', 'industry', 'stockReturnPct', 'industryReturnPct', 'indexReturnPct', 'comparisonDate', 'frontRowEvidence', 'identity', 'coverageReasons'];
  if (!keys(d, [...required, 'membershipEvidence', 'comparisonEvidence']) || !required.every(k => Object.hasOwn(d, k)) || !['stock', 'unknown'].includes(d.securityKind) ||
    !Array.isArray(d.frontRowEvidence) || d.frontRowEvidence.length || !Array.isArray(d.coverageReasons) || d.coverageReasons.length > 8 ||
    !d.coverageReasons.every(s => ['INDUSTRY_BOARD_ID_UNAVAILABLE', 'COMPARISON_DATES_UNVERIFIED', 'INSTRUMENT_TYPE_UNVERIFIED', 'MEMBERSHIP_UNAVAILABLE', 'MEMBERSHIP_RESTRICTED', 'MEMBERSHIP_INVALID', 'LEGACY_CONTEXT_UNAVAILABLE', 'LEGACY_MEMBERS_UNDATED', 'COMPARISON_RESTRICTED', 'COMPARISON_UNAVAILABLE', 'FRONT_ROW_UNVERIFIED'].includes(s))) return false;
  if (d.industry !== null && (!keys(d.industry, ['code', 'name', 'provider', 'membershipAsOf']) || !matches(BOARD, d.industry.code) || !safeText(d.industry.name) || !['Eastmoney', 'Tushare/SW'].includes(d.industry.provider) ||
      !(d.industry.membershipAsOf === null || matches(/^\d{4}-\d{2}-\d{2}$/, d.industry.membershipAsOf)))) return false;
  if (d.membershipEvidence !== undefined && (!keys(d.membershipEvidence, ['inDate', 'outDate', 'isNew']) || !matches(/^\d{8}$/, d.membershipEvidence.inDate) ||
    !(d.membershipEvidence.outDate === null || d.membershipEvidence.outDate === '' || matches(/^\d{8}$/, d.membershipEvidence.outDate)) || d.membershipEvidence.isNew !== 'Y')) return false;
  const returns = ['stockReturnPct', 'industryReturnPct', 'indexReturnPct'];
  if (d.comparisonDate === null) { if (returns.some(k => d[k] !== null) || d.comparisonEvidence !== undefined) return false; }
  else {
    const e = d.comparisonEvidence;
    if (d.securityKind !== 'stock' || !matches(/^\d{4}-\d{2}-\d{2}$/, d.comparisonDate) || returns.some(k => typeof d[k] !== 'number' || !Number.isFinite(d[k]) || d[k] < -100 || d[k] > 10000) ||
      !keys(e, ['frequency', 'tradeDate', 'stockCode', 'industryCode', 'indexCode', 'indexName', 'stockProvider', 'industryProvider', 'indexProvider']) ||
      e.frequency !== 'daily' || e.tradeDate !== d.comparisonDate || e.stockCode !== d.identity?.code || e.industryCode !== d.industry?.code ||
      e.indexCode !== '399300.SZ' || e.indexName !== '沪深300' || e.stockProvider !== 'Tushare' || e.industryProvider !== 'Tushare/SW' || e.indexProvider !== 'Tushare' ||
      !d.membershipEvidence || d.membershipEvidence.inDate > d.comparisonDate.replaceAll('-', '') ||
      (d.membershipEvidence.outDate && d.membershipEvidence.outDate <= d.comparisonDate.replaceAll('-', ''))) return false;
  }
  const i = d.identity;
  return d.securityKind === 'unknown' ? i === null : keys(i, ['code', 'tsCode', 'name', 'exchange', 'market', 'listDate', 'listStatus', 'provider']) &&
    matches(/^(sh|sz|bj)\d{6}$/, i.code) && i.tsCode === `${i.code.slice(2)}.${i.code.slice(0, 2).toUpperCase()}` && safeText(i.name) &&
    i.exchange === ({ sh: 'SSE', sz: 'SZSE', bj: 'BSE' })[i.code.slice(0, 2)] && ['主板', '创业板', '科创板', '北交所', '中小板', 'CDR'].includes(i.market) &&
    matches(/^\d{4}-\d{2}-\d{2}$/, i.listDate) && i.listStatus === 'L' && i.provider === 'Tushare';
}
function mergeLegacyContext(context, membership, members, code) {
  const result = { ...context, frontRowEvidence: [] };
  if (context.securityKind !== 'stock' || membership?.code !== code) return result;
  // A display label is not a provider ID. Undated member rows are not a rank.
  if (!result.industry && matches(BOARD, membership.industryCode) && safeText(membership.industry)) result.industry = {
    code: membership.industryCode, name: membership.industry, provider: 'Eastmoney', membershipAsOf: null,
  };
  return result;
}
async function legacyContext(context, code, { signal, deadline, legacy } = {}) {
  if (context.securityKind !== 'stock') return context;
  const reasons = [...context.coverageReasons];
  try {
    if (signal?.aborted || Date.now() >= deadline) return context;
    const r = await legacy.handle('/api/stock-boards', new URLSearchParams({ code }));
    if (r.status !== 200 || r.body?.ok !== true) throw Error('unavailable');
    let merged = mergeLegacyContext(context, r.body.data, null, code);
    // Only actual legacy-compatible IDs may query legacy members. Never send SW
    // IDs to Tencent or join different taxonomies by industry display name.
    if (matches(/^(?:BK\d{4}|pt\d{8})$/, merged.industry?.code) && Date.now() < deadline && !signal?.aborted) {
      const members = await legacy.handle('/api/board-stocks', new URLSearchParams({ code: merged.industry.code, n: '20' }));
      if (members.status === 200) reasons.push('LEGACY_MEMBERS_UNDATED');
    }
    return { ...merged, coverageReasons: [...new Set(reasons)].slice(0, 8) };
  } catch { return { ...context, coverageReasons: [...new Set([...reasons, 'LEGACY_CONTEXT_UNAVAILABLE'])].slice(0, 8) }; }
}
module.exports = { mergeLegacyContext, legacyContext, validContext };
