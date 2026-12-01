function finiteOrNull(value) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function independentOrigins(origins) {
  if (!Array.isArray(origins)) return 0;
  const names = origins.map((row) => row?.upstreamOrigin)
    .filter((origin) => typeof origin === 'string' && origin.trim()
      && origin.trim().toLowerCase() !== 'unknown')
    .map((origin) => origin.trim());
  return new Set(names).size;
}

const COMPARISON_KEYS = ['code', 'tradeDate', 'methodologyVersion', 'unit', 'adjustment'];

function isValidTradeDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00.000Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function comparable(a, b) {
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false;
  if (!isValidTradeDate(a.tradeDate) || !isValidTradeDate(b.tradeDate)) return false;
  if (!/^(sh|sz|bj)\d{6}$/.test(a.code) || !/^(sh|sz|bj)\d{6}$/.test(b.code)) return false;
  const requiredKeys = COMPARISON_KEYS.filter((key) => key !== 'adjustment');
  if (!requiredKeys.every((key) => typeof a[key] === 'string' && a[key].trim()
    && typeof b[key] === 'string' && b[key].trim())) return false;
  if (!Object.hasOwn(a, 'adjustment') || !Object.hasOwn(b, 'adjustment')) return false;
  const validAdjustments = new Set(['qfq', 'none', null]);
  if (!validAdjustments.has(a.adjustment) || !validAdjustments.has(b.adjustment)) return false;
  return COMPARISON_KEYS.every((key) => a[key] === b[key]);
}

module.exports = { finiteOrNull, independentOrigins, comparable };
