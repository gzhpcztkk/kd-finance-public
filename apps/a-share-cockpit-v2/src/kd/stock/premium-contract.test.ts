import {expect,it} from 'vitest';
import {syntheticMarket} from './emotion.fixture';
import {validEmotionPayload} from './emotion';

function withPremium(){
  const p=syntheticMarket().data!,d=p.days[2];
  const premium={version:'prior-fixed-basket-t1-v1',basketDate:d.basketDate,observationDate:d.date,adjustment:'none',sampleCount:1,missingCount:0,openMean:.02,closeMean:d.coreReturn,samples:[{code:d.basket[0].code,height:d.basket[0].height,openReturn:.02,closeReturn:d.basket[0].return}]};
  Object.assign(d,{t1Premium:premium});return {p,d,premium};
}
it('keeps legacy payloads and independently missing opening observations valid',()=>{
  expect(validEmotionPayload(syntheticMarket().data)).toBe(true);
  const {p,premium}=withPremium();expect(validEmotionPayload(p)).toBe(true);
  Object.assign(premium,{missingCount:1,openMean:null});
  Object.assign(premium.samples[0],{openReturn:null});expect(validEmotionPayload(p)).toBe(true);
});
it.each(['basketDate','observationDate','sampleCount','missingCount','openMean','closeMean','identity','closeReturn','duplicate','nonFinite','adjustment','extra'])('rejects unverified T+1 extension: %s',kind=>{
  const {p,premium}=withPremium();
  if(kind==='basketDate')premium.basketDate='2026-10-26';
  if(kind==='observationDate')premium.observationDate='2026-10-27';
  if(kind==='sampleCount')premium.sampleCount=0;
  if(kind==='missingCount')premium.missingCount=1;
  if(kind==='openMean')premium.openMean=.03;
  if(kind==='closeMean')premium.closeMean=.03;
  if(kind==='identity')premium.samples[0].code='sh600002';
  if(kind==='closeReturn')premium.samples[0].closeReturn=.08;
  if(kind==='duplicate')premium.samples.push({...premium.samples[0]});
  if(kind==='nonFinite')premium.samples[0].openReturn=NaN;
  if(kind==='adjustment')premium.adjustment='qfq';
  if(kind==='extra')Object.assign(premium,{winProbability:.9});
  expect(validEmotionPayload(p)).toBe(false);
});
it('does not call an empty historical basket a zero return',()=>{
  const {p,d,premium}=withPremium();
  Object.assign(d,{basket:[],basketDate:null,coreReturn:null,complete:false,gaps:['PRIOR_BASKET_UNAVAILABLE']});
  Object.assign(premium,{basketDate:null,samples:[],sampleCount:0,missingCount:0,openMean:null,closeMean:null});
  expect(validEmotionPayload(p)).toBe(true);
  premium.openMean=0;expect(validEmotionPayload(p)).toBe(false);
});
