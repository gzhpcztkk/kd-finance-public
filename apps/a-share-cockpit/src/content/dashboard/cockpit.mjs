export function filterCandidates(rows, sector = 'all', status = 'all', search = '') {
  const needle = search.trim().toLowerCase();
  return rows.filter(row => (sector === 'all' || row.sector === sector)
    && (status === 'all' || row.classification === status)
    && `${row.name} ${row.code}`.toLowerCase().includes(needle)).slice(0, 5);
}
export function grossR({price, stop, target}) {
  if (![price, stop, target].every(Number.isFinite) || price <= stop || target <= price) return null;
  return (target - price) / (price - stop);
}
export function numberText(value, digits = 2) {
  return Number.isFinite(value) ? value.toLocaleString('zh-CN', {minimumFractionDigits:digits, maximumFractionDigits:digits}) : '未覆盖';
}
export function ratio(numerator, denominator) {
  return Number.isFinite(numerator) && Number.isFinite(denominator) && denominator > 0 ? numerator / denominator : null;
}
export function poolFailureRatio(pools) {
  if (!Number.isFinite(pools?.up) || !Number.isFinite(pools?.broken)) return null;
  return ratio(pools.broken, pools.up + pools.broken);
}
