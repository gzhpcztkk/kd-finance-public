'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {parseEnvelope}=require('./research/python-envelope.cjs');
const {REGISTRY}=require('./research/registry.cjs');
const {createResearchProviders}=require('./research/providers.cjs');
function sample(){
 const meta=REGISTRY['tencent-qfq'];
 const fetchedAt='2026-10-26T08:00:00+08:00';
 return {status:'partial',data:{bars:[{date:'2026-10-23',open:10,high:12,low:9,close:11,volumeHands:100,amountYuan:null}],stockIdentityVerified:true,
  identityEvidence:{version:'active-stock-basic-exact-v1',checkedAt:fetchedAt,identity:{code:'sh600519',tsCode:'600519.SH',name:'贵州茅台',exchange:'SSE',market:'主板',listDate:'2001-08-27',listStatus:'L',provider:'Tushare'}}},
  provenance:{dataset:'prices',frequency:'daily',universeId:null,timestampPrecision:'trade_date',provider:meta.envelopeProvider,channel:meta.channel,upstreamOrigin:meta.upstreamOrigin,methodologyVersion:meta.methodologyVersion,tradeDate:'2026-10-23',asOf:'2026-10-23',fetchedAt,dataMode:'latest_close',stale:false,unit:'CNY',adjustment:'qfq',expected:180,received:1,complete:false}};
}
test('exact same-stock master evidence survives worker and public price boundary',async()=>{
 const raw=sample();const checked=parseEnvelope(raw,REGISTRY['tencent-qfq'],'sh600519');
 assert.notEqual(checked.status,'error');assert.equal(checked.data.stockIdentityVerified,true);
 const scheduler={select:async()=>({...checked,attempts:[],results:[checked]})};
 const result=await createResearchProviders({scheduler}).handle('/api/research',new URLSearchParams('code=sh600519&part=prices'));
 assert.equal(result.status,200);assert.equal(result.body.data.stockIdentityVerified,true);
 assert.deepEqual(result.body.data.identityEvidence,raw.data.identityEvidence);
});
test('price identity rejects forged boolean, wrong instrument, future/invalid clock and listing date',()=>{
 const changes=[d=>{delete d.identityEvidence;},d=>{d.identityEvidence.identity.code='sz000001';},d=>{d.identityEvidence.identity.tsCode='000001.SZ';},
  d=>{d.identityEvidence.identity.exchange='SZSE';},d=>{d.identityEvidence.identity.listStatus='D';},d=>{d.identityEvidence.identity.provider='unregistered';},
  d=>{d.identityEvidence.identity.market='基金';},d=>{d.identityEvidence.identity.listDate='2099-01-01';},d=>{d.identityEvidence.checkedAt='2099-01-01T00:00:00Z';},
  d=>{d.identityEvidence.checkedAt='2026-10-26';},d=>{d.identityEvidence.identity.listDate='2026-02-30';},d=>{d.identityEvidence.identity.listDate='2026-10-26';},d=>{d.identityEvidence.identity.extra='SECRET';},
  d=>{d.stockIdentityVerified=false;}];
 for(const mutate of changes){const raw=sample();mutate(raw.data);assert.equal(parseEnvelope(raw,REGISTRY['tencent-qfq'],'sh600519').status,'error');}
 const future=sample();future.provenance.fetchedAt=future.data.identityEvidence.checkedAt='2099-01-01T00:00:00Z';assert.equal(parseEnvelope(future,REGISTRY['tencent-qfq'],'sh600519').status,'error');
 const clock=sample();clock.provenance.fetchedAt=clock.data.identityEvidence.checkedAt='2026-10-26T24:00:00+08:00';assert.equal(parseEnvelope(clock,REGISTRY['tencent-qfq'],'sh600519').status,'error');
 for(const code of ['sh000001','sh510300','sz159915']){const raw=sample();raw.data.identityEvidence.identity.code=code;raw.data.identityEvidence.identity.tsCode=code.slice(2)+'.'+code.slice(0,2).toUpperCase();raw.data.identityEvidence.identity.exchange=code.startsWith('sh')?'SSE':'SZSE';assert.equal(parseEnvelope(raw,REGISTRY['tencent-qfq'],code).status,'error');}
});
test('unknown identity still preserves the old price contract and bars',()=>{
 const raw=sample();raw.data.stockIdentityVerified=false;delete raw.data.identityEvidence;
 assert.notEqual(parseEnvelope(raw,REGISTRY['tencent-qfq'],'sh600519').status,'error');
 raw.data.identityEvidence=null;assert.notEqual(parseEnvelope(raw,REGISTRY['tencent-qfq'],'sh600519').status,'error');
});
