'use strict';
const HOSTS = new Set(['www.cninfo.com.cn', 'static.cninfo.com.cn', 'www.sse.com.cn', 'www.szse.cn', 'www.bse.cn']);
function safeOfficialUrl(value) {
  if (typeof value !== 'string' || value.length > 400 || /[\x00-\x20\x7f\\%]/.test(value) || value.split('/').some(p => p === '.' || p === '..')) return null;
  try { const u = new URL(value); return u.protocol === 'https:' && HOSTS.has(u.hostname) && !u.port && !u.username && !u.password && !u.search && !u.hash &&
    (u.hostname !== 'static.cninfo.com.cn' || /^\/finalpage\/[A-Za-z0-9_./-]+\.pdf$/i.test(u.pathname)) ? value : null; } catch { return null; }
}
function searchLinks(code) {
  return code.startsWith('bj') ? [{ publisher: 'BSE', label: '北交所官方公告检索（导航，非公告记录）', url: 'https://www.bse.cn/disclosure/announcement.html' }] :
    [{ publisher: 'CNINFO', label: '巨潮资讯官方公告检索（导航，非公告记录）', url: 'https://www.cninfo.com.cn/new/disclosure' },
      code.startsWith('sh') ? { publisher: 'SSE', label: '交易所官方公告检索（导航，非公告记录）', url: 'https://www.sse.com.cn/disclosure/listedinfo/announcement/' } :
        { publisher: 'SZSE', label: '交易所官方公告检索（导航，非公告记录）', url: 'https://www.szse.cn/disclosure/listed/notice/index.html' }];
}
function unavailableEvents(code, reason, attempts) {
  // Navigation is deliberately outside data: no returned item is an announcement.
  const r = require('./providers.cjs').unavailableResearch(code, reason, attempts);
  return { ...r, body: { ...r.body, navigation: { searchLinks: searchLinks(code), sourceStatus: reason === 'UNSUPPORTED_MARKET' ? 'unsupported_market' : reason === 'INSTRUMENT_TYPE_UNVERIFIED' ? 'instrument_unverified' : 'source_unavailable', lookbackDays: 30 } } };
}
const keys = (v, allowed) => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length === allowed.length && Object.keys(v).every(k => allowed.includes(k));
const text = s => typeof s === 'string' && s.length > 0 && s.length <= 300 && !/[<>\x00-\x1f\x7f]/.test(s);
const matches = (pattern, value) => typeof value === 'string' && pattern.test(value);
const stamp = s => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(s) && Number.isFinite(Date.parse(s));
function validEvents(d) {
  if (!keys(d, ['items', 'searchLinks', 'coverage', 'sourceStatus']) || !Array.isArray(d.items) || d.items.length > 20 || !Array.isArray(d.searchLinks) || d.searchLinks.length > 2) return false;
  const urls = new Set();
  if (!d.items.every(e => keys(e, ['id', 'code', 'title', 'publisher', 'publishedAt', 'eventAt', 'url', 'kind', 'verifiedIssuer']) &&
    matches(/^[A-Za-z0-9_-]{1,80}$/, e.id) && matches(/^(sh|sz)\d{6}$/, e.code) && text(e.title) && e.publisher === 'CNINFO' && stamp(e.publishedAt) &&
    e.eventAt === null && e.kind === 'filing' && e.verifiedIssuer === true && safeOfficialUrl(e.url) && e.url.startsWith('https://static.cninfo.com.cn/') &&
    e.url.split('/').at(-1).toLowerCase() === `${e.id}.pdf`.toLowerCase() && !urls.has(e.url) && !!urls.add(e.url))) return false;
  if (!d.searchLinks.every(l => keys(l, ['publisher', 'label', 'url']) && ['CNINFO', 'SSE', 'SZSE', 'BSE'].includes(l.publisher) && text(l.label) && safeOfficialUrl(l.url))) return false;
  const c = d.coverage;
  return keys(c, ['start', 'end', 'lookbackDays', 'reportedTotal', 'received', 'complete', 'truncated', 'pagesFetched']) &&
    matches(/^\d{4}-\d{2}-\d{2}$/, c.start) && matches(/^\d{4}-\d{2}-\d{2}$/, c.end) && c.start <= c.end && c.lookbackDays === 30 && c.pagesFetched === 1 &&
    Number.isSafeInteger(c.reportedTotal) && c.reportedTotal >= 0 && Number.isInteger(c.received) && c.received >= d.items.length && c.received <= 20 && c.received <= c.reportedTotal &&
    typeof c.complete === 'boolean' && c.truncated === !c.complete && c.complete === (c.received === c.reportedTotal) &&
    d.sourceStatus === (c.complete ? d.items.length ? 'complete' : 'verified_empty_window' : 'partial') &&
    d.items.every(e => e.publishedAt.slice(0, 10) >= c.start && e.publishedAt.slice(0, 10) <= c.end);
}
module.exports = { safeOfficialUrl, searchLinks, unavailableEvents, validEvents };
