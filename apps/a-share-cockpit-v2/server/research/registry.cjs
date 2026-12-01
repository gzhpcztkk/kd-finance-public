'use strict';
// Server-owned qualification only. Observations: ROOT cockpit_research probes,
// 2026-10-26 pre-open bounded samples, not blanket instrument/live admission.
const evidenceScope = 'identity separately verified on sh600519/sz000001/sz300150/sh688808/bj920964; sample-only daily path qualification 2026-10-26';
const definitions = [
  ['prices', 'tencent-qfq', 'tencent', 'Tencent', 'tencent-qfq-volume-display-precision-verified-v3', 'daily', true],
  ['prices', 'tushare-qfq', 'tushare', null, 'daily-adj-factor-latest-base-v1', 'daily', true],
  ['flow', 'eastmoney-live', 'eastmoney', 'Eastmoney', 'eastmoney-ulist-main-large-extra-v1', 'eastmoney-live', false],
  ['flow', 'tushare-dc', 'tushare', 'Eastmoney', 'eastmoney-dc-main-large-extra-v1', 'moneyflow_dc', true],
  ['flow', 'tushare-moneyflow', 'tushare', null, 'tushare-active-l2-net-not-bucket-sum-v1', 'moneyflow', true],
  ['flow', 'tushare-ths', 'tushare', 'THS', 'ths-supplier-net-not-main-v1', 'moneyflow_ths', true],
];
const REGISTRY = Object.freeze(Object.fromEntries(definitions.map(([dataset, channel, provider, upstreamOrigin, methodologyVersion, permission, accepted]) => [channel, Object.freeze({
  dataset, channel, provider, upstreamOrigin, methodologyVersion,
  envelopeProvider: channel === 'tencent-qfq' ? 'Tencent' : channel === 'eastmoney-live' ? 'Eastmoney' : 'Tushare',
  // Adapter errors do not identify the rejected companion endpoint. Scope an
  // unknown denial to this channel, not guessed daily/calendar capabilities.
  // A genuinely equivalent server-owned alias must explicitly reuse this key.
  permission: `channel:${channel}`,
  capabilities: Object.freeze(channel === 'tencent-qfq' ? ['trade_cal', 'daily', 'tencent-qfq', 'stock_basic'] : channel === 'tushare-qfq' ? ['trade_cal', 'daily', 'adj_factor', 'stock_basic'] : ['trade_cal', permission]),
  warningCodes: Object.freeze(channel === 'tencent-qfq' ? ['TENCENT_VOLUME_HANDS_SAME_STOCK_DATE_VERIFIED_V3'] : []),
  accepted, evidenceScope: evidenceScope + (channel === 'tencent-qfq' ? '; SH/SZ samples 180/180/180/121 bars; bj920964 INVALID_SCHEMA' :
    channel === 'tushare-qfq' ? '; samples 180/180/180/121/180 bars; 688808 listed 2026-04-24 has shorter history' :
      channel === 'tushare-ths' ? '; SH/SZ samples 20 daily rows; bj920964 EMPTY_DATA' :
        ['tushare-dc', 'tushare-moneyflow'].includes(channel) ? '; five samples each 20 daily rows' : '; direct timed live flow remains unqualified'),
  // Every Python path needs Tushare calendar; Tencent also needs daily volume.
  resources: Object.freeze([...new Set([provider, 'tushare'])]),
})]).concat([
  ['tushare-emotion', Object.freeze({ dataset: 'market', channel: 'tushare-emotion', provider: 'tushare', envelopeProvider: 'Tushare', upstreamOrigin: null,
    methodologyVersion: 'non-st-actual-limits-prior-basket-v3', permission: 'channel:tushare-emotion', capabilities: Object.freeze(['trade_cal','stock_basic','stock_st','daily','stk_limit','suspend_d','limit_list_d','tencent_unadjusted']), warningCodes: Object.freeze([]), resources: Object.freeze(['tushare','tencent']),
    accepted: true, evidenceScope: 'dated master identity; completed-day non-ST A shares only; separate all-A breadth; actual limits and prechosen basket; same-source pool cross-check is not independent evidence; omitted D members require exact Tencent unadjusted OHLC/prior-close match with dated full-session halts for gaps; only these exceptions have independent checks; unresolved gaps block cycle classification' })],
  ['tushare-stock-basic', Object.freeze({ dataset: 'context', channel: 'tushare-stock-basic', provider: 'tushare', envelopeProvider: 'Tushare', upstreamOrigin: null,
    methodologyVersion: 'active-stock-basic-exact-identity-v1', permission: 'channel:tushare-stock-basic', capabilities: Object.freeze(['stock_basic', 'index_member_all', 'trade_cal', 'daily', 'sw_daily', 'index_daily']), warningCodes: Object.freeze([]), resources: Object.freeze(['tushare']),
    accepted: true, evidenceScope: 'identity/master + effective SW membership and 2026-10-23 daily stock/SW/CSI300 returns tested on sh600519/sz000001/sz300150/sh688808/bj920964; front-row/intraday unverified' })],
  ['cninfo-filings', Object.freeze({ dataset: 'events', channel: 'cninfo-filings', provider: 'cninfo', envelopeProvider: 'CNINFO', upstreamOrigin: 'CNINFO',
    methodologyVersion: 'cninfo-exact-issuer-30d-capped20-v1', permission: 'channel:cninfo-filings', capabilities: Object.freeze(['issuer-directory', 'filings-page20']), warningCodes: Object.freeze([]), resources: Object.freeze(['cninfo']),
    accepted: true, evidenceScope: 'issuer identity/orgId + actual filings/PDF verified on sz000001; sz300150 4, sh688808 20/39 partial, sh600519 verified empty 30-day query; BJ unsupported' })],
])));
module.exports = { REGISTRY };
