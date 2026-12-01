import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { filterCandidates, grossR, numberText, ratio, poolFailureRatio } from './cockpit.mjs';

test('candidate filters intersect and do not mutate input', () => {
  const rows = [{name:'金徽酒',code:'603919.SH',sector:'白酒',classification:'观察'}, {name:'长电科技',code:'600584.SH',sector:'半导体',classification:'观察'}];
  const before = JSON.stringify(rows);
  assert.equal(filterCandidates(rows, '白酒', 'all', '603').length, 1);
  assert.equal(filterCandidates(rows, '白酒', 'all', '长电').length, 0);
  assert.equal(filterCandidates(rows, 'all', 'all', '').length, 2);
  assert.equal(JSON.stringify(rows), before);
});
test('never silently show more than five focus candidates', () => {
  const rows = Array.from({length:9}, (_,i)=>({name:String(i),sector:'白酒',classification:'观察',code:String(i)}));
  assert.equal(filterCandidates(rows, 'all', 'all', '').length, 5);
});
test('missing numbers differ from measured zero', () => {
  assert.equal(numberText(null), '未覆盖');
  assert.equal(numberText(undefined), '未覆盖');
  assert.equal(numberText(NaN), '未覆盖');
  assert.equal(numberText(0), '0.00');
});
test('ratios preserve missing and invalid denominator', () => {
  assert.equal(ratio(null, 100), null);
  assert.equal(ratio(1, 0), null);
  assert.equal(ratio(1839, 5573), 1839/5573);
});
test('gross R uses structural S, never micro I, never invents net R', () => {
  assert.ok(Math.abs(grossR({price:16.52,stop:15.61,target:16.60,invalidation:16.17}) - .08/.91)<1e-10);
  assert.equal(grossR({price:10,stop:10,target:11}), null);
  assert.equal(grossR({price:10,stop:9,target:9.5}), null);
  assert.equal(grossR({price:null,stop:9,target:11}), null);
});
test('pool percentage never coerces missing up count to zero', () => {
  assert.equal(poolFailureRatio({up:null,broken:10}),null);
  assert.equal(poolFailureRatio({up:40,broken:null}),null);
  assert.equal(poolFailureRatio({up:0,broken:0}),null);
  assert.equal(poolFailureRatio({up:40,broken:10}),.2);
});
const snapshot = JSON.parse(readFileSync(new URL('../../data.json',import.meta.url),'utf8'));
test('reviewed breadth reconciles its own universe, not index time', () => {
  const b = snapshot.queries.breadth.rows[0];
  assert.equal(b.up+b.down+b.flat,b.total);
  assert.match(b.asOf,/竞价/);
  assert.match(snapshot.queries.indices.rows[0].asOf,/13:28/);
});
test('historical candidates have no manufactured score, net R or approval', () => {
  assert.equal(snapshot.cockpit.mode,'historical');
  assert.equal(snapshot.cockpit.sourceVerifiedLive,false);
  assert.equal(snapshot.queries.candidates.rows.length,3);
  for (const row of snapshot.queries.candidates.rows) {
    assert.equal(row.classification,'观察'); assert.equal(row.netR,null); assert.equal(row.score,null);
    assert.equal(row.quoteAsOf,null); assert.ok(grossR(row)<2);
    assert.ok(row.stop<row.invalidation); assert.ok(row.version.includes('20261023-1332'));
  }
});
test('every historical query retains dated local provenance and caveats', () => {
  for (const id of ['indices','breadth','pools','sectors','candidates','plans','coverage']) {
    const query = snapshot.queries[id];
    assert.match(query.reportingPeriod,/2026-10-23/);
    assert.ok(query.source.files.includes('docs/daily-reviews/2026-10-23-1332-market-targets.md'));
    assert.ok(query.source.caveats.length>0);
  }
});
test('dynamic queries contain no fabricated snapshot rows and disclose export limits', () => {
  for (const id of ['live_quotes','live_breadth','live_health','live_payload']) {
    const query = snapshot.queries[id];
    assert.deepEqual(query.rows,[]);
    assert.equal(query.source.type,'api');
    assert.ok(query.source.caveats.length>0);
    assert.match(query.reportingPeriod,/运行时|当前/);
  }
});
