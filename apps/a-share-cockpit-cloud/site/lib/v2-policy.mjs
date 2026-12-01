// Shared by the owner-only Site and loopback bridge. The final gateway/provider
// applies its own schema too; this is not a generic URL forwarding capability.
export const V2_CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";
const SPA = new Set(['/', '/mainline', '/news', '/review', '/research', '/ai', '/goods', '/gold', '/fin']);
const code = value => /^[A-Za-z0-9_.$-]{1,32}$/.test(value);
const csv = max => value => value.length <= 3300 && value.split(',').length <= max && value.split(',').every(code);
const number = max => value => /^\d{1,5}$/.test(value) && +value >= 1 && +value <= max;
const choice = (...values) => value => values.includes(value);
const search = value => value.length > 0 && value.length <= 40 && /^[\p{L}\p{N} ._-]+$/u.test(value);
const period = value => /^20\d{2}-(03-31|06-30|09-30|12-31)$/.test(value);
const SCHEMAS = {
  '/api/research': { code: value => /^(sh|sz|bj)\d{6}$/.test(value), part: choice('prices', 'flow', 'events', 'context') },
  '/api/research-market': { days: choice('3') }, '/api/research-health': {},
  '/api/cockpit/market': {}, '/api/cockpit/health': {},
  '/api/cockpit/industry-members': {code: value => /^[0-9]{6}\.TI$/.test(value)},
  '/api/quotes': { codes: csv(100) }, '/api/minute': { code }, '/api/batch-minute': { codes: csv(30) },
  '/api/boards': { type: choice('01', '02'), dir: choice('0', '1'), n: number(1000) },
  '/api/board-stocks': { code, dir: choice('up', 'down'), n: number(400) },
  '/api/futures': { list: csv(30) }, '/api/future-minute': { code }, '/api/batch-fmin': { codes: csv(20) }, '/api/future-daily': { code, n: number(1000) },
  '/api/rank': { sort: choice('changepercent', 'amount', 'turnoverratio'), asc: choice('0', '1'), n: number(100) },
  '/api/moneyflow': { n: number(100) }, '/api/board-moneyflow': { code, n: number(100) }, '/api/board-flow': { n: number(30) },
  '/api/stock-flows': { codes: csv(100) }, '/api/stock-flow': { code }, '/api/stock-boards': { code }, '/api/finance-main': { code },
  '/api/finance-board': { period }, '/api/finance-forecast': { period }, '/api/stock-search': { q: search },
  '/api/news': { page: number(20), size: number(100) }, '/api/treasuries': {}, '/api/health': {},
  // Known unavailable providers still return honest metadata, never synthetic data.
  '/api/spot-table': {}, '/api/chem-spot': { id: code, name: search }, '/api/treasury-history': {},
  '/api/gold': {}, '/api/gold/history': { days: number(1000) }, '/api/aa-models': {}, '/api/spend-index': {}, '/api/ai-infra': {}, '/api/openrouter-usage': {},
};
export function v2Target(raw) {
  if (typeof raw !== 'string' || raw.length > 4096 || !raw.startsWith('/') || /[\\#\x00-\x20\x7f]/.test(raw) || /%(?![a-f0-9]{2})/i.test(raw)) return null;
  const [rawPath] = raw.split('?');
  if (rawPath.includes('%') || rawPath.includes('//') || rawPath.split('/').some(part => part === '.' || part === '..')) return null;
  if (rawPath !== '/v2' && !rawPath.startsWith('/v2/')) return null;
  try { decodeURIComponent(raw); } catch { return null; }
  const route = rawPath.slice(3) || '/';
  const url = new URL(raw, 'http://policy.invalid');
  if (SPA.has(route)) return url.search ? null : { kind: 'spa', route };
  // Only the current Vite index's hashed JS/CSS bundles; no maps, SW or manifests.
  if (/^\/assets\/index-[A-Za-z0-9_-]{4,64}\.(?:js|css)$/.test(route)) return url.search ? null : { kind: 'asset', route };
  const schema = SCHEMAS[route];
  if (!schema) return null;
  const seen = new Set();
  for (const [name, value] of url.searchParams) {
    if (seen.has(name) || !Object.hasOwn(schema, name) || !schema[name](value)) return null;
    seen.add(name);
  }
  // Research parameters are required; legacy providers retain their existing
  // optional/default parameter semantics.
  if (['/api/research', '/api/research-market', '/api/research-health', '/api/cockpit/industry-members'].includes(route) && seen.size !== Object.keys(schema).length) return null;
  return { kind: 'api', route };
}
export function v2Mime(type) {
  return type && /^(?:text\/(?:html|javascript|css)|application\/(?:json|javascript)|image\/(?:png|jpeg|svg\+xml|webp|x-icon)|font\/woff2)(?:;[^\r\n]*)?$/.test(type) ? type : 'application/octet-stream';
}
