import { expect, it } from 'vitest';
import { syntheticMarket } from './emotion.fixture';

it('same-day verified up and ladder members cannot also be verified down',async()=>{
  const {validEmotionPayload}=await import('./emotion');
  for(const mode of ['upVerified','ladder']){
    const data=syntheticMarket().data!,d=data.days[0];
    Object.assign(d,{supplierD:d.limitDown!-1,downVerifiedCodes:['sh600001']});
    if(mode==='upVerified')Object.assign(d,{supplierU:d.limitUp!-1,upVerified:[{code:'sh600001',height:2}]});
    else Object.assign(d,{ladder:[{code:'sh600001',height:4}]});
    expect(validEmotionPayload(data)).toBe(false);
    d.downVerifiedCodes=['sh600002'];expect(validEmotionPayload(data)).toBe(true);
  }
});

it('rejects forged up-pool supplements and accepts exact count/ladder reconciliation',async()=>{
  const {validEmotionPayload}=await import('./emotion');
  const data=syntheticMarket().data!;
  for(const d of data.days)Object.assign(d,{upVerified:[]});
  const d=data.days[0];
  Object.assign(d,{supplierU:d.limitUp!-1,upVerified:[{code:'sh600001',height:2}]});
  expect(validEmotionPayload(data)).toBe(true);
  Object.assign(d,{ladder:[null]});
  expect(()=>validEmotionPayload(data)).not.toThrow();
  expect(validEmotionPayload(data)).toBe(false);
  delete d.ladder;
  for(const invalid of [[],[{code:'secret',height:2}],[{code:'sh600001',height:0}],[{code:'sh600001',height:2},{code:'sh600001',height:2}]]){
    Object.assign(d,{upVerified:invalid});expect(validEmotionPayload(data)).toBe(false);
  }
});

it('network budget does not truncate a verified day with thirteen omissions',async()=>{
  const {validEmotionPayload}=await import('./emotion');
  const data=syntheticMarket().data!;
  Object.assign(data.days[0],{supplierD:0,limitDown:13,downVerifiedCodes:Array.from({length:13},(_,i)=>`sz${String(i+100).padStart(6,'0')}`)});
  expect(validEmotionPayload(data)).toBe(true);
});

it('rejects unverified or duplicate down-pool reconciliation identities',async()=>{
  const {validEmotionPayload}=await import('./emotion');
  const data=syntheticMarket().data!;
  (data.days[0] as unknown as Record<string,unknown>).downVerifiedCodes=['secret'];
  expect(validEmotionPayload(data)).toBe(false);
});

const a = {date:'2026-10-22', breadth:.60, seal:.80, limitDown:5, height:4, coreReturn:.01};
const b = {date:'2026-10-23', breadth:.40, seal:.60, limitDown:10, height:3, coreReturn:-.02};
const c = {date:'2026-10-26', breadth:.55, seal:.70, limitDown:8, height:3, coreReturn:.01};
it('synthetic exact v1 repair, retreat, rising, divergence and missing fixtures', async () => {
  const module = await import('./emotion').catch(() => null);
  expect(module?.classifyCycle).toBeTypeOf('function');
  if (!module) return;
  expect(module.classifyCycle([a,b,c])).toBe('修复');
  expect(module.classifyCycle([a,b,{...c,breadth:.30,seal:.50,limitDown:15,height:2,coreReturn:-.03}])).toBe('退潮');
  expect(module.classifyCycle([a,{...b,breadth:.65,seal:.85,height:5},{...c,breadth:.7,seal:.9,height:6}])).toBe('上升');
  expect(module.classifyCycle([a,b,{...c,coreReturn:-.01}])).toBe('分歧');
  expect(module.classifyCycle([a,b])).toBe('证据不足');
  expect(module.classifyCycle([a,b,{...c,seal:NaN}])).toBe('证据不足');
  expect(module.classifyCycle([a,b,{...c,breadth:.5,coreReturn:0}])).toBe('证据不足');
});

it('synthetic diagnostic carries supporting/refuting evidence, version and hard coverage gates', async()=>{
  const m=await import('./emotion');expect(m.diagnoseEmotion).toBeTypeOf('function');
  const r=m.diagnoseEmotion(syntheticMarket());
  expect(r.cycle).toBe('修复');expect(r.version).toBe('emotion-diagnostic-v1');
  expect(r.supporting.length).toBeGreaterThan(0);expect(r.refuting.length).toBeGreaterThan(0);expect(r.gaps).toEqual([]);
  for(const change of [(x:ReturnType<typeof syntheticMarket>)=>{x.state='conflict'},(x:ReturnType<typeof syntheticMarket>)=>{x.data!.days[0].complete=false},(x:ReturnType<typeof syntheticMarket>)=>{x.data!.days[0].coreReturn=null},(x:ReturnType<typeof syntheticMarket>)=>{x.data!.days[1].date=x.data!.days[0].date},(x:ReturnType<typeof syntheticMarket>)=>{x.data!.days[0].universeId='all-A'},(x:ReturnType<typeof syntheticMarket>)=>{x.provenance!.dataMode='intraday_snapshot'}]){
    const v=syntheticMarket();change(v);expect(m.diagnoseEmotion(v).cycle).toBe('证据不足');
  }
});

it('synthetic complete metrics cannot override weakened provenance or incomparable evidence',async()=>{
  const {diagnoseEmotion}=await import('./emotion');
  const changes:((r:ReturnType<typeof syntheticMarket>)=>void)[]=[
    r=>{r.provenance!.stale=null},r=>{r.provenance!.dataMode='historical';r.provenance!.stale=null},
    r=>{r.state='partial';r.provenance!.complete=false},r=>{r.verification='not_comparable'},
    r=>{r.provenance!.asOf=null},r=>{r.provenance!.tradeDate='2026-10-23'},
    r=>{r.provenance!.asOf='2026-10-23'},r=>{r.provenance!.received=2},
    r=>{r.provenance!.expected=null},r=>{r.provenance!.timestampPrecision='unknown'},
    r=>{r.provenance!.universeId='all-A'},r=>{r.provenance!.fetchedAt='invalid'},
  ];
  for(const change of changes){const r=syntheticMarket();change(r);expect(diagnoseEmotion(r).cycle).toBe('证据不足');}
});
