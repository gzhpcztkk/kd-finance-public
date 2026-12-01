import { expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { syntheticMarket } from './emotion.fixture';
it('shows numbered fund definitions instead of raw evidence IDs and keeps amounts',async()=>{
  const {evaluateStock}=await import('./evaluation');
  const {EvidencePanel}=await import('./EvidencePanel');
  const p=syntheticMarket().provenance!;
  const series=[0,1].map(i=>({methodologyVersion:`private-method-${i}`,provenance:{...p,dataset:'flow',universeId:null,unit:'CNY',provider:'PrivateSupplier',channel:`private-channel-${i}`,methodologyVersion:`private-method-${i}`,received:1,expected:1},rows:[{date:'2026-10-26',mainNetYuan:i ? -200 : 100,mainNetPct:null,largeNetYuan:null,extraLargeNetYuan:null,buyYuan:null,sellYuan:null}]}));
  const evaluation=evaluateStock({code:'sz000001',flow:{...syntheticMarket(),code:'sz000001',data:{snapshot:null,snapshotProvenance:null,series}}});
  const html=renderToStaticMarkup(<EvidencePanel evaluation={evaluation}/>);
  expect(html).not.toMatch(/private-method|private-channel|PrivateSupplier|flow0:/);
  expect(html).toContain('资金口径 1'); expect(html).toContain('资金口径 2');
  expect(html).toContain('-200'); expect(html).toContain('100');
});
it('renders 18 expandable evidence items, independent coverage and concrete plan gaps',async()=>{
  const engine=await import('./evaluation').catch(()=>null), panel=await import('./EvidencePanel').catch(()=>null);
  expect(engine).not.toBeNull(); expect(panel).not.toBeNull(); if(!engine||!panel)return;
  const evaluation=engine.evaluateStock({code:'sz000001'});
  const html=renderToStaticMarkup(<panel.EvidencePanel evaluation={evaluation}/>);
  expect(html.match(/data-dimension=/g)).toHaveLength(18);
  for(const text of ['通过 0','不通过 0','待验证 18','可用证据覆盖','主动买盘','结构止损','333-small']) expect(html).toContain(text);
  expect(html).not.toMatch(/规则版本|来源：/);
  expect(html).not.toContain('评分：');
  const compact=renderToStaticMarkup(<panel.EvidenceSummary evaluation={evaluation}/>);
  expect(compact).not.toContain('data-dimension=');
  expect(compact).toContain('观察触发');
});
