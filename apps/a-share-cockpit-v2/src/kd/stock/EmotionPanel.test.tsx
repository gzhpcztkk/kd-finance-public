import { afterEach, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { syntheticMarket } from './emotion.fixture';
afterEach(()=>vi.unstubAllGlobals());
it('market wrapper includes a conservative action card and controlled sector detail is exact',async()=>{
  const {EmotionPanel}=await import('./EmotionPanel');
  expect(renderToStaticMarkup(<EmotionPanel/>)).toContain('市场行动卡');
  const {IndustryPanel}=await import('../IndustryPanel');
  const html=renderToStaticMarkup(<IndustryPanel selectionRequest={{code:'880002.TI',revision:1}} market={{components:[{id:'industry',asOf:'20261026',rows:[{code:'880001.TI',name:'不选行业'},{code:'880002.TI',name:'目标行业'}]}]}}/>);
  expect(html).toContain('目标行业 · 成分研究');
  expect(html).not.toContain('不选行业 · 成分研究');
});
it('distinguishes fully verified mixed signals from missing data and shows both directions',async()=>{
  const {EmotionContent}=await import('./EmotionPanel');
  const r=syntheticMarket();
  r.data!.days[2].coreReturn=0;r.data!.days[2].basket[0].return=0;
  const html=renderToStaticMarkup(<EmotionContent result={r}/>);
  expect(html).toContain('信号混合');
  expect(html).toContain('数据已齐全，但指标方向不一致');
  expect(html).toContain('等权收益 0.00%');
  expect(html).not.toContain('部分指标尚未核验');
});
it('synthetic emotion panel renders dated metrics, basket, scope, conflicts and no trade authority',async()=>{
  const m=await import('./EmotionPanel').catch(()=>null);expect(m?.EmotionContent).toBeTypeOf('function');if(!m)return;
  const r=syntheticMarket();const html=renderToStaticMarkup(<m.EmotionContent result={r}/>);
  for(const text of ['修复','非 ST','全 A','2026-10-26','封板率','收盘未封','sh600001','实际 1 只','不构成交易许可']) expect(html).toContain(text);
  expect(html).not.toMatch(/Tushare|emotion-diagnostic-v1|效果待前向验证/);
  r.data!.days[2].gaps=['DOWN_POOL_CONFLICT'];r.data!.days[2].complete=false;r.state='partial';
  const partial=renderToStaticMarkup(<m.EmotionContent result={r}/>);expect(partial).toContain('暂不能判断');expect(partial).toContain('跌停统计不一致');expect(partial).toContain('2026-10-26');
});
it('market reader allows only days=3 global endpoint and rejects malformed market payload',async()=>{
  const {readResearch}=await import('./readResearch');
  const r=syntheticMarket();const fetcher=vi.fn(async()=>new Response(JSON.stringify(r)));vi.stubGlobal('fetch',fetcher);
  expect(await readResearch('/api/research-market?days=3')).toEqual(r);
  await expect(readResearch('/api/research-market?days=4')).rejects.toThrow();
  await expect(readResearch('/api/research-market?days=3&code=sh600519')).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
  r.data!.days[0].basket[0].return=null;
  await expect(readResearch('/api/research-market?days=3')).rejects.toThrow();
});
