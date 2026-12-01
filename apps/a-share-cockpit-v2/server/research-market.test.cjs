'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { parseEnvelope } = require('./research/python-envelope.cjs');
const { REGISTRY } = require('./research/registry.cjs');
const { createResearchProviders } = require('./research/providers.cjs');
const { createScheduler } = require('./research/scheduler.cjs');
const { createLimiter } = require('./research/limiter.cjs');
const universeId = 'cn-a-non-st-daily-membership-v1';
function premium(d) {
  return {version:'prior-fixed-basket-t1-v1',basketDate:d.basketDate,observationDate:d.date,adjustment:'none',sampleCount:1,missingCount:0,openMean:0,closeMean:d.coreReturn,samples:[{code:d.basket[0].code,height:d.basket[0].height,openReturn:0,closeReturn:d.basket[0].return}]};
}
test('T+1 independently requires full closing column mean even on partial base days',()=>{
  const {validMarket}=require('./research/market.cjs');const data=fixture().data,d=data.days[0];
  Object.assign(d,{complete:false,coreReturn:null,gaps:['RETURN_PRICE_CONFLICT']});
  d.t1Premium=premium(d);
  assert.equal(validMarket(data),false);
  d.basket[0].return=null;d.t1Premium.samples[0].closeReturn=null;d.t1Premium.missingCount=1;
  assert.equal(validMarket(data),true);
});
test('optional T+1 admits real zero, missing open and old schema without weakening cycle',()=>{
  const {validMarket}=require('./research/market.cjs');const data=fixture().data,d=data.days[0];
  assert.equal(validMarket(data),true);
  d.t1Premium=premium(d);assert.equal(validMarket(data),true);
  d.t1Premium.samples[0].openReturn=null;d.t1Premium.openMean=null;d.t1Premium.missingCount=1;
  assert.equal(validMarket(data),true);assert.equal(d.complete,true);
});
test('T+1 rejects hindsight identities, wrong calendar, adjustment, missing counts and forged means',()=>{
  const {validMarket}=require('./research/market.cjs');
  for(const mutate of [p=>p.basketDate=p.observationDate,p=>p.observationDate='2026-10-24',p=>p.adjustment='qfq',p=>p.sampleCount=0,p=>p.missingCount=1,p=>p.openMean=.5,p=>p.closeMean=.5,p=>p.samples[0].code='sh600002',p=>p.samples[0].closeReturn=.2,p=>p.samples[0].height=3,p=>p.extra='secret',p=>p.samples=[null]]){
    const data=fixture().data,d=data.days[0];d.t1Premium=premium(d);mutate(d.t1Premium);assert.equal(validMarket(data),false);
  }
});
test('T+1 opening return cannot represent a zero or negative unadjusted price',()=>{
  const {validMarket}=require('./research/market.cjs');const data=fixture().data,d=data.days[0];
  d.t1Premium=premium(d);d.t1Premium.samples[0].openReturn=-1;d.t1Premium.openMean=-1;
  assert.equal(validMarket(data),false);
});
test('missing session survives partial envelope and latest empty cannot become complete',()=>{
  for(const index of [1,2]) {
    const b=fixture();b.data.days.splice(index,1);b.status='partial';b.provenance.complete=false;b.provenance.received=2;
    const latest=b.data.days.at(-1).date;
    Object.assign(b.provenance,{tradeDate:latest,asOf:latest,dataMode:index===2?'historical':'latest_close',stale:index===2});
    const r=parseEnvelope(b,REGISTRY['tushare-emotion'],null);
    assert.equal(r.status,'partial');assert.deepEqual(r.data.expectedDates,fixture().data.expectedDates);
    b.status='ok';b.provenance.complete=true;
    assert.equal(parseEnvelope(b,REGISTRY['tushare-emotion'],null).status,'error');
  }
});
test('same-day verified up, verified down and ladder identities are mutually exclusive',()=>{
  const {validMarket}=require('./research/market.cjs');
  for(const mode of ['upVerified','ladder']){
    const data=fixture().data,d=data.days[0];
    Object.assign(d,{supplierD:0,downVerifiedCodes:['sh600001']});
    if(mode==='upVerified')Object.assign(d,{supplierU:0,upVerified:[{code:'sh600001',height:2}]});
    else d.ladder=[{code:'sh600001',height:2}];
    assert.equal(validMarket(data),false);
    d.downVerifiedCodes=['sh600002'];assert.equal(validMarket(data),true);
  }
});
test('validated omission set is not truncated by per-request network budget',()=>{
  const {validMarket}=require('./research/market.cjs');const data=fixture().data,d=data.days[0];
  const counts={total:20,covered:20,up:5,down:14,flat:1,suspended:0,noTrade:0,missing:0};
  Object.assign(d,counts,{allA:{...counts},breadth:5/19,supplierD:0,limitDown:13,downVerifiedCodes:Array.from({length:13},(_,i)=>`sz${String(i+100).padStart(6,'0')}`)});
  assert.equal(validMarket(data),true);
});
test('independent up-pool supplements preserve counts and must agree with ladder identity and height',()=>{
  const {validMarket}=require('./research/market.cjs');
  const data=fixture().data;
  for(const d of data.days)d.upVerified=[];
  const d=data.days[0];d.supplierU=0;d.upVerified=[{code:'sh600001',height:2}];d.ladder=[{code:'sh600001',height:2}];
  assert.equal(validMarket(data),true);
  for(const invalid of [[],[{code:'sh600002',height:2}],[{code:'sh600001',height:1}],[{code:'sh600001',height:0}],[{code:'sh600001',height:2,secret:1}],Array(13).fill({code:'sh600001',height:2})]){
    d.upVerified=invalid;assert.equal(validMarket(data),false);
  }
});
test('optional full ladder requires complete unique sorted exact identities and metric agreement',()=>{
  const {validMarket}=require('./research/market.cjs');
  for (const ladder of [null,[{code:'sh600001',height:2}]]) {
    const data=fixture().data; data.days[0].ladder=ladder; assert.equal(validMarket(data),true);
  }
  for (const ladder of [[],[{code:'secret',height:2}],[{code:'sh600001',height:3}],[{code:'sh600001',height:2,extra:1}],[{code:'sh600001',height:2},{code:'sh600001',height:2}]]) {
    const data=fixture().data;data.days[0].ladder=ladder; assert.equal(validMarket(data),false);
  }
  const data=fixture().data;const d=data.days[0];d.ladder=[{code:'sh600001',height:2}];d.complete=false;d.gaps=['PRIOR_BASKET_UNAVAILABLE'];
  assert.equal(validMarket(data),false);
});
test('malformed day records and unordered complete ladders fail without throwing',()=>{
  const {validMarket}=require('./research/market.cjs');
  const bad=fixture().data;bad.days[0]=null;assert.equal(validMarket(bad),false);
  for(const ladder of [[{code:'sh600002',height:2},{code:'sh600001',height:2}],[{code:'sh600001',height:1},{code:'sh600002',height:2}]]){
    const data=fixture().data;Object.assign(data.days[0],{ladder,limitUp:2,supplierU:2,seal:2/3});assert.equal(validMarket(data),false);
  }
});
test('verified down-pool omissions retain original counts with bounded distinct identities',()=>{
  const {validMarket}=require('./research/market.cjs');
  const data=fixture().data;
  for(const d of data.days)d.downVerifiedCodes=[];
  data.days[0].supplierD=0;data.days[0].downVerifiedCodes=['sz000001'];
  assert.equal(validMarket(data),true);
  data.days[0].downVerifiedCodes=[];assert.equal(validMarket(data),false);
  data.days[0].downVerifiedCodes=['secret'];assert.equal(validMarket(data),false);
});
function fixture() {
  const expectedDates = ['2026-10-22','2026-10-23','2026-10-26'];
  const counts = { total: 10, covered: 10, up: 7, down: 2, flat: 1, suspended: 0, noTrade: 0, missing: 0 };
  const days = expectedDates.map((date,i) => ({ ...counts, allA: {...counts}, date, universeId, complete: true,
    limitUp: 1, failedClose: 1, limitDown: 1, height: 2, breadth: 7/9, seal: .5, coreReturn: .01,
    basketDate: i ? expectedDates[i-1] : '2026-10-21', basket:[{code:'sh600001',height:2,return:.01}], supplierU:1,supplierD:1,supplierZ:2,downVerifiedCodes:[],upVerified:[],gaps:[] }));
  return {status:'ok',data:{universeId,priorDate:'2026-10-21',expectedDates,days},provenance:{dataset:'market',frequency:'daily',universeId,timestampPrecision:'trade_date',provider:'Tushare',channel:'tushare-emotion',upstreamOrigin:null,methodologyVersion:'non-st-actual-limits-prior-basket-v3',tradeDate:expectedDates[2],asOf:expectedDates[2],fetchedAt:'2026-10-26T17:00:00+08:00',dataMode:'latest_close',stale:false,unit:'ratio',adjustment:'none',expected:3,received:3,complete:true},warnings:[],attempts:[]};
}
test('synthetic bounded market schema preserves separate all-A and non-ST dated facts', () => {
  const module = fs.existsSync(`${__dirname}/research/market.cjs`) ? require('./research/market.cjs') : {};
  assert.equal(typeof module.validMarket, 'function');
  assert.equal(module.validMarket(fixture().data), true);
  assert.equal(parseEnvelope(fixture(), REGISTRY['tushare-emotion'], null).status, 'ok');
});
test('synthetic market boundary rejects forged dates, scope, coverage, basket average and secret fields', () => {
  for (const change of [
    b=>b.data.days.push(b.data.days[0]), b=>b.data.days[1].date=b.data.days[0].date,
    b=>b.data.days[0].universeId='all-A', b=>b.data.days[0].up=999,
    b=>b.data.days[0].breadth=.99, b=>b.data.days[0].seal=.99,
    b=>b.data.days[0].basket[0].return=null, b=>b.data.days[0].coreReturn=.5,
    b=>b.data.days[0].basketDate=b.data.days[0].date,
    b=>b.data.days[0].basket[0].secret='token=SECRET',
    b=>b.data.days[0].gaps=['token=SECRET'], b=>b.provenance.unit='CNY',
  ]) {
    const b=fixture();change(b);const r=parseEnvelope(b,REGISTRY['tushare-emotion'],null);
    assert.equal(r.status,'error');assert.ok(!JSON.stringify(r).includes('SECRET'));
  }
});
test('market route runs code-null registered channel through shared scheduler/cache', async () => {
  const requests=[];const scheduler=createScheduler({limiter:createLimiter()});
  const provider=createResearchProviders({scheduler,worker:async request=>{requests.push(request);return fixture();}});
  const r=await provider.handle('/api/research-market',new URLSearchParams('days=3'));
  assert.equal(r.status,200);assert.equal(r.body.code,null);assert.equal(r.body.data.days.length,3);
  assert.equal(requests[0].part,'market');assert.equal(requests[0].code,null);assert.equal(requests[0].channel,'tushare-emotion');
  assert.ok(requests[0].signal instanceof AbortSignal);assert.ok(requests[0].budgetMs<=12000);
  await provider.handle('/api/research-market',new URLSearchParams('days=3'));assert.equal(requests.length,1);
});
test('market unavailable path exposes only fixed safe attempt, never fake stock identity', async () => {
  const provider=createResearchProviders({scheduler:createScheduler({limiter:createLimiter()}),worker:async()=>({status:'error',reason:'PERMISSION_DENIED'})});
  const r=await provider.handle('/api/research-market',new URLSearchParams('days=3'));
  assert.equal(r.status,503);assert.equal(r.body.code,null);assert.equal(r.body.attempts[0].channel,'tushare-emotion');
  assert.equal(r.body.reason,'PERMISSION_DENIED');
});
module.exports={fixture};
