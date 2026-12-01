import { expect, it } from 'vitest';
import { renderToStaticMarkup as render } from 'react-dom/server';
import { Source, Status } from './shared';
import { SourcePanel, ResearchHealthContent } from './stock/SourcePanel';
import { ProvenanceNote, ResultNote } from './stock/panelShared';
import { EmotionContent } from './stock/EmotionPanel';
import { syntheticMarket } from './stock/emotion.fixture';
import { modeLabel } from './model';

it('shows readable data modes and never leaks unknown technical identifiers', () => {
  expect(modeLabel('intraday_snapshot')).toBe('盘中快照');
  expect(modeLabel('historical_daily')).toBe('历史日线');
  expect(modeLabel('new_internal_mode_v9')).toBe('未核验');
});

it('hides provider and debug details, but retains dates, partial and stale warnings', () => {
  const result = syntheticMarket();
  result.state = 'partial'; result.reason = 'TIMEOUT'; result.provenance!.stale = true;
  const html = render(<><Source meta={{ sources: ['Tushare'], dataMode: 'latest_close', asOf: '2026-10-26', warnings: ['TIMEOUT'] }}/><SourcePanel label="市场数据" result={result} stale/><ProvenanceNote value={result.provenance}/><ResultNote result={result}/><Status error="TIMEOUT Tushare"/></>);
  expect(html).not.toMatch(/Tushare|TIMEOUT|tushare-emotion|non-st-actual|single_origin/);
  expect(html).toContain('2026-10-26'); expect(html).toContain('部分'); expect(html).toContain('上次快照'); expect(html).toContain('过期');
});

it('emotion timeout is a concise unavailable state, never a fabricated cycle', () => {
  const result = {...syntheticMarket(), state:'unavailable' as const, data:null, provenance:null, reason:'TIMEOUT'};
  const html = render(<EmotionContent result={result}/>);
  expect(html).not.toMatch(/TIMEOUT|诊断规则|emotion-diagnostic-v1|来源与覆盖|支持 \/ 反证/);
  expect(html).toContain('暂不能判断'); expect(html).toContain('稍后刷新');
  expect(html).not.toContain('市场情绪 · 上升');
});

it('emotion retains dated metrics and conflict warnings without supplier labels', () => {
  const result=syntheticMarket(); result.data!.days[2].gaps=['DOWN_POOL_CONFLICT']; result.data!.days[2].complete=false; result.state='partial';
  const html=render(<EmotionContent result={result}/>);
  expect(html).toContain('2026-10-26'); expect(html).toContain('跌停统计不一致');
  expect(html).not.toMatch(/Tushare|供应商|D 池|emotion-diagnostic-v1/);
});

it('health aggregates availability without exposing raw channel diagnostics', () => {
  const result={...syntheticMarket(),data:{channels:[{channel:'tushare-emotion',dataset:'market',provider:'Tushare',upstreamOrigin:null,accepted:true,methodologyVersion:'v1',status:'error' as const,lastAttemptAt:Date.parse('2026-10-26T01:00:00Z'),reason:'TIMEOUT',failures:3,cooldownUntil:null}]}};
  const html=render(<ResearchHealthContent result={result}/>);
  expect(html).not.toMatch(/Tushare|tushare-emotion|TIMEOUT|v1/);
  expect(html).toContain('不可用 1'); expect(html).toContain('2026-10-26');
});
