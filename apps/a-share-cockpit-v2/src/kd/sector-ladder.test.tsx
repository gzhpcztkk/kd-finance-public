import {it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {syntheticMarket} from './stock/emotion.fixture';
import type {Component} from './model';

const pool=():Component=>({id:'limit_up',status:'ok',asOf:'20261027',dataMode:'session_date_verified',stale:null,total:3,coverage:{complete:true,expected:3,received:3},rows:[
  {code:'600001',name:'甲',height:3,industry:'工业'},
  {code:'000001',name:'乙',height:2,industry:'工业'},
  {code:'300001',name:'丙',height:1,industry:'软件'},
]});
it('sorts all rows numerically without mutating them, missing values last both directions',async()=>{
  const m=await import('./sector-ladder').catch(()=>null);expect(m?.sortIndustries).toBeTypeOf('function');if(!m)return;
  const rows=[{name:'缺',netYi:null},{name:'出',netYi:-2},{name:'入',netYi:10},{name:'零',netYi:0}];
  expect(m.sortIndustries(rows,'net-desc').map(r=>r.name)).toEqual(['入','零','出','缺']);
  expect(m.sortIndustries(rows,'net-asc').map(r=>r.name)).toEqual(['出','零','入','缺']);
  expect(rows[0].name).toBe('缺');
  expect(m.sortIndustries([{name:'甲',code:'881101.TI',changePct:2},{name:'乙',changePct:-3}],'pct-asc','881101').map(r=>r.name)).toEqual(['甲']);
});
it('current ladder qualifies sample structure only with complete unique heights, never a realtime cycle',async()=>{
  const m=await import('./sector-ladder').catch(()=>null);expect(m?.poolLadder).toBeTypeOf('function');if(!m)return;
  const v=m.poolLadder(pool(),'20261027');expect(v.complete).toBe(true);expect(v.max).toBe(3);expect(v.holes).toEqual([]);
  expect(v.industries[0]).toEqual({name:'工业',count:2});
  for(const mutate of [(p:Component)=>{p.rows![0].height=null;},(p:Component)=>{p.rows![1].code='600001';},(p:Component)=>{p.coverage!.complete=false;},(p:Component)=>{p.asOf='20261026';},(p:Component)=>{p.stale=true;}]){
    const p=pool();mutate(p);expect(m.poolLadder(p,'20261027').complete).toBe(false);
  }
});
it('holes reflect exact levels and no denominator is invented for an empty ladder',async()=>{
  const m=await import('./sector-ladder').catch(()=>null);expect(m?.poolLadder).toBeTypeOf('function');if(!m)return;
  const p=pool();p.rows![0].height=5;expect(m.poolLadder(p,'20261027').holes).toEqual([3,4]);
  p.rows=[];p.total=0;p.coverage={complete:true,received:0,expected:0};expect(m.poolLadder(p,'20261027').max).toBe(0);
});
it('closed ladder requires full identities, not the top-five basket, and adjacent dates for rates',async()=>{
  const m=await import('./sector-ladder').catch(()=>null);expect(m?.closedLadder).toBeTypeOf('function');if(!m)return;
  const r=syntheticMarket();expect(m.closedLadder(r).complete).toBe(false);
  for(const [i,d] of r.data!.days.entries())Object.assign(d,{limitUp:2,failedClose:2,seal:.5,supplierU:2,height:2+i,ladder:[{code:'sh600001',height:2+i},{code:'sz000001',height:1}]});
  const v=m.closedLadder(r);expect(v.complete).toBe(true);expect(v.transition).toBeNull();
  // Full ladders alone cannot prove absence means broken: next-day ST/removal
  // eligibility must be independently supplied before any transition rate.
  r.data!.days[2].ladder!.push({code:'sh600001',height:4});expect(m.closedLadder(r).complete).toBe(false);
});
it('renders accessible industry sort and search controls and two distinct ladder views',async()=>{
  const a=await import('./IndustryPanel').catch(()=>null), b=await import('./LadderPanel').catch(()=>null);
  expect(a?.IndustryPanel).toBeTypeOf('function');expect(b?.LadderContent).toBeTypeOf('function');if(!a||!b)return;
  const html=renderToStaticMarkup(<a.IndustryPanel market={{components:[]}} onPick={()=>{}}/>);
  expect(html).toContain('资金流排序');expect(html).toContain('搜索资金流行业');
  const ladder=renderToStaticMarkup(<b.LadderContent pool={pool()} session="20261027" onPick={()=>{}}/>);
  expect(ladder).toContain('连板梯队');expect(ladder).toContain('当日观察');expect(ladder).toContain('收盘确认');expect(ladder).toContain('整池更新时间未核验');
});
it('requires exact industry identity and valid unique current stock membership',async()=>{
  const {validIndustryMembers}=await import('./sector-ladder');
  const v={readOnly:true,code:'881101.TI',state:'ok',asOf:null,fetchedAt:'2026-10-27T15:00:00+08:00',rows:[{code:'sh600001',name:'甲'}]};
  expect(validIndustryMembers(v,'881101.TI')).toBe(true);
  expect(validIndustryMembers(v,'881102.TI')).toBe(false);
  v.rows.push(v.rows[0]);expect(validIndustryMembers(v,'881101.TI')).toBe(false);
});
it('does not mix different flow dates or malformed rows into one ranking',async()=>{
  const m=await import('./sector-ladder');expect(m.industrySnapshotRows).toBeTypeOf('function');if(!m.industrySnapshotRows)return;
  expect(m.industrySnapshotRows({id:'industry',asOf:'20261026',rows:[{name:'有效',asOf:'20261026'},{name:'错日',asOf:'20261023'},null as never]}).map(r=>r.name)).toEqual(['有效']);
});
it('closed ladder rejects forged origin dates and future sessions even if counts agree',async()=>{
  const {closedLadder}=await import('./sector-ladder');const r=syntheticMarket();
  for(const d of r.data!.days)Object.assign(d,{limitUp:1,failedClose:1,seal:.5,supplierU:1,height:2,ladder:[{code:'sh600001',height:2}]});
  expect(closedLadder(r).complete).toBe(true);
  r.provenance!.asOf='2026-10-25';expect(closedLadder(r).complete).toBe(false);
});
it('keeps completed evidence usable when earliest cached acquisition predates that close',async()=>{
  const {closedLadder}=await import('./sector-ladder');const r=syntheticMarket();
  for(const d of r.data!.days)Object.assign(d,{limitUp:1,failedClose:1,seal:.5,supplierU:1,height:2,ladder:[{code:'sh600001',height:2}]});
  r.provenance!.fetchedAt='2026-10-26T08:00:00+08:00';
  expect(closedLadder(r).complete).toBe(true);
});
it('falls back to latest available close date after the selected date rolls out',async()=>{
  const {closedLadder}=await import('./sector-ladder');const r=syntheticMarket();
  for(const d of r.data!.days)Object.assign(d,{limitUp:1,failedClose:1,seal:.5,supplierU:1,height:2,ladder:[{code:'sh600001',height:2}]});
  expect(closedLadder(r,'2026-10-21').date).toBe('2026-10-26');
});
it('search reveals first-board and unknown-height matches with filtered counts',async()=>{
  const m=await import('./sector-ladder');expect(m.searchLadderGroups).toBeTypeOf('function');if(!m.searchLadderGroups)return;
  const p=pool();p.rows![0].height=null;
  const groups=m.poolLadder(p,'20261027').grouped;
  expect(m.searchLadderGroups(groups,'丙').find(g=>g.level===1)).toMatchObject({open:true,matched:1});
  expect(m.searchLadderGroups(groups,'甲').find(g=>g.level===0)).toMatchObject({open:true,matched:1});
});
