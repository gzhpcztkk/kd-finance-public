const test = require('node:test');
const assert = require('node:assert/strict');

const { finiteOrNull, independentOrigins, comparable } = require('./research/contracts.cjs');

test('finiteOrNull rejects missing, non-numeric, and non-finite values', () => {
  for (const value of [null, undefined, '', true, NaN, Infinity, -Infinity]) {
    assert.equal(finiteOrNull(value), null);
  }
});

test('finiteOrNull retains finite zero and negative numbers', () => {
  assert.equal(finiteOrNull(0), 0);
  assert.equal(finiteOrNull(-12.5), -12.5);
});

test('independentOrigins counts distinct non-empty upstream origins', () => {
  assert.equal(independentOrigins([
    { upstreamOrigin: 'eastmoney' },
    { upstreamOrigin: 'eastmoney' },
    { upstreamOrigin: null },
    { upstreamOrigin: 'unknown' },
  ]), 1);
});

const datedRecord = (overrides = {}) => ({
  code: 'sh600000',
  tradeDate: '2026-10-23',
  methodologyVersion: 'moneyflow-v1',
  unit: 'CNY',
  adjustment: 'qfq',
  ...overrides,
});

test('comparable is true for valid records with identical comparison keys', () => {
  assert.equal(comparable(datedRecord(), datedRecord()), true);
});

test('comparable is false when code differs', () => {
  assert.equal(comparable(datedRecord(), datedRecord({ code: 'sz000001' })), false);
});

test('comparable rejects a non-canonical symbol', () => {
  const invalid = datedRecord({ code: 'not-a-symbol' });
  assert.equal(comparable(invalid, invalid), false);
});

test('comparable is false when trade date differs', () => {
  assert.equal(comparable(datedRecord(), datedRecord({ tradeDate: '2026-10-22' })), false);
});

test('comparable is false when methodology version differs', () => {
  assert.equal(comparable(datedRecord(), datedRecord({ methodologyVersion: 'moneyflow-v2' })), false);
});

test('comparable is false when unit differs', () => {
  assert.equal(comparable(datedRecord(), datedRecord({ unit: '万元' })), false);
});

test('comparable is false when adjustment differs', () => {
  assert.equal(comparable(datedRecord(), datedRecord({ adjustment: 'hfq' })), false);
});

test('comparable accepts matching null adjustment for unadjusted fund records', () => {
  const record = datedRecord({ adjustment: null });
  assert.equal(comparable(record, { ...record }), true);
});

test('comparable accepts only the defined adjustment enum values', () => {
  for (const adjustment of ['qfq', 'none', null]) {
    const record = datedRecord({ adjustment });
    assert.equal(comparable(record, { ...record }), true, `adjustment=${adjustment}`);
  }
  for (const adjustment of ['bogus', '']) {
    const record = datedRecord({ adjustment });
    assert.equal(comparable(record, { ...record }), false, `adjustment=${adjustment}`);
  }
  const missing = datedRecord();
  delete missing.adjustment;
  assert.equal(comparable(missing, { ...missing }), false);
});

test('comparable rejects records with missing identity, date, or definitions', () => {
  for (const key of ['code', 'tradeDate', 'methodologyVersion', 'unit', 'adjustment']) {
    const invalid = datedRecord({ [key]: '' });
    assert.equal(comparable(invalid, invalid), false, `missing ${key}`);
  }
  const missingAdjustment = datedRecord();
  delete missingAdjustment.adjustment;
  assert.equal(comparable(missingAdjustment, missingAdjustment), false);
  assert.equal(comparable(datedRecord({ tradeDate: 'today' }), datedRecord({ tradeDate: 'today' })), false);
  assert.equal(comparable(datedRecord({ tradeDate: '2026-99-99' }), datedRecord({ tradeDate: '2026-99-99' })), false);
  assert.equal(comparable(datedRecord(), null), false);
});
