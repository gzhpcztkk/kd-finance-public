import test from 'node:test';
import assert from 'node:assert/strict';
import {validateMarket, modeLabel, healthRows, quoteRows, timeText, expireMarket, evidenceRows, timeEvidenceText} from './live-market.mjs';
const fixture = () => ({readOnly:true,status:'degraded',checkedAt:'2026-10-25T15:00:00+08:00',calendar:{status:'unavailable'},components:[{id:'quotes',status:'ok',dataMode:'snapshot_unverified',rows:[{code:'000001.SH',price:12,asOf:null}],coverage:{received:1,expected:6,complete:false}}]});
test('accept bounded read-only envelope; reject malformed or nonfinite values',()=>{
 assert.equal(validateMarket(fixture()).readOnly,true);
 for(const value of [null,{}, {...fixture(),readOnly:false}, {...fixture(),components:{}}, {...fixture(),components:[{id:'quotes',rows:[{price:Infinity}]}]}]) assert.throws(()=>validateMarket(value));
});
test('unknown source time is never replaced by request time',()=>{
 assert.equal(timeText(null),'未知');
 assert.equal(quoteRows(fixture())[0].asOf,null);
 assert.equal(modeLabel('snapshot_unverified'),'源时点未核验');
});
test('client error marks retained rows unavailable, not fresh',()=>{
 const rows=healthRows(fixture(),true);
 assert.ok(rows.every(r=>r.status==='客户端失联'));
 assert.ok(quoteRows(fixture(),true).every(r=>r.dataMode==='cached_stale'));
 assert.ok(quoteRows(fixture(),true).every(r=>r.stale===true));
 assert.equal(expireMarket(fixture(),Date.parse(fixture().checkedAt),true).components[0].rows[0].stale,true);
 assert.equal(fixture().components[0].dataMode,'snapshot_unverified');
});
test('missing mandatory components are explicit rather than zero-filled',()=>{
 const rows=healthRows(fixture());
 assert.equal(rows.length,7);
 assert.equal(rows.find(r=>r.id==='breadth').received,null);
 assert.equal(quoteRows({...fixture(),components:[]}).length,0);
});
test('an idle page expires its health without another network request',()=>{
 const data={...fixture(),servedAt:'2026-10-25T15:00:00+08:00'};
 assert.equal(expireMarket(data,Date.parse('2026-10-25T15:00:29+08:00')),data);
 const old=expireMarket(data,Date.parse('2026-10-25T15:00:31+08:00'));
 assert.equal(old.components[0].dataMode,'cached_stale');
 assert.equal(old.components[0].rows[0].dataMode,'cached_stale');
 assert.equal(data.components[0].dataMode,'snapshot_unverified');
});
test('evidence source copying has lossless scalar JSON rather than object coercion',()=>{
 const row=evidenceRows(fixture(),true)[0];
 assert.equal(typeof row.payloadJson,'string');
 const parsed=JSON.parse(row.payloadJson);
 assert.deepEqual(parsed.components,fixture().components);
 assert.equal(parsed.clientDisconnected,true);
 assert.deepEqual(evidenceRows(null),[]);
});
test('daily and pool date evidence never masquerade as second-level live data',()=>{
 assert.equal(modeLabel('daily_close'),'盘后日频 · 日期已核验');
 assert.equal(modeLabel('session_date_verified'),'池日期已核验 · 非实时认证');
 assert.equal(timeText('20261023'),'2026-10-23（仅日期）');
 assert.match(timeEvidenceText({precision:'trading_day',field:'trade_date',value:'20261023'}),/trade_date=20261023/);
});
test('expiry also invalidates retained breadth constituent flags',()=>{
 const data=fixture();data.components[0].constituents=[{code:'600000',dataMode:'live',stale:false}];
 assert.equal(expireMarket(data,Date.parse(data.checkedAt)+31000).components[0].constituents[0].stale,true);
 assert.equal(data.components[0].constituents[0].stale,false);
});
