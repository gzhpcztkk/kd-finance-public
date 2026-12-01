import { expect, it, vi, afterEach } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { intradayFixture, intradayNow } from './intraday.fixture';
afterEach(()=>vi.restoreAllMocks());
it('rejects malformed totals without crashing pool rendering',async()=>{
  vi.spyOn(Date,'now').mockReturnValue(intradayNow);
  const {Pools}=await import('./market');const {poolQuoteView}=await import('./intraday');
  const f=intradayFixture();Object.assign(f.components[0],{total:{count:1}});
  expect(poolQuoteView(f.components[0],f,intradayNow).expected).toBeNull();
  expect(()=>renderToStaticMarkup(<Pools market={f} onPick={()=>{}}/>)).not.toThrow();
});
it('rejects complete quote evidence with conflicting row or coverage counts',async()=>{
  const {poolQuoteView}=await import('./intraday');
  for(const mutation of ['extra','expected','received']){
    const f=intradayFixture(),p=f.components[0];
    if(mutation==='extra')p.rows!.push({...p.rows![0],code:'000002',quoteStatus:'unavailable'});
    else Object.assign(p.coverage!,{[mutation]:2});
    expect(poolQuoteView(p,f,intradayNow).label).toBe('报价待核验');
  }
});
it('schedules local expiry exactly and respects the fractional lunch boundary',async()=>{
  const m=await import('./intraday');
  expect(m.intradayView(intradayFixture(),Date.parse('2026-10-27T11:30:00.001+08:00')).label).toBe('午间暂停');
  expect(m.nextEvidenceCheck).toBeTypeOf('function');
  if(!m.nextEvidenceCheck)return;
  expect(m.nextEvidenceCheck(intradayFixture(),intradayNow+89_500)).toBe(intradayNow+90_001);
  const beforeLunch=Date.parse('2026-10-27T11:29:59.900+08:00');
  expect(m.nextEvidenceCheck(undefined,beforeLunch)).toBe(beforeLunch+101);
});
it('pool UI separates list date from member quotes and preserves unknown membership time',async()=>{
  vi.spyOn(Date,'now').mockReturnValue(intradayNow);
  const {Pools}=await import('./market');
  const html=renderToStaticMarkup(<Pools market={intradayFixture()} onPick={()=>{}}/>);
  expect(html).toContain('名单日期');expect(html).toContain('成分股报价');expect(html).toContain('报价已核验');
  expect(html).toContain('整池更新时刻未核验');expect(html).toContain('不证明名单实时完整');
});
it('completed-day emotion is explicitly separate from intraday',async()=>{
  const {EmotionContent}=await import('./stock/EmotionPanel');
  expect(renderToStaticMarkup(<EmotionContent/>)).toContain('收盘三日情绪');
});

it('qualifies only coherent complete same-day evidence and never uses pool counts',async()=>{
  const m=await import('./intraday').catch(()=>null);expect(m?.intradayView).toBeTypeOf('function');if(!m)return;
  const f=intradayFixture();expect(m.intradayView(f,intradayNow).label).toBe('偏强');
  f.components=[];expect(m.intradayView(f,intradayNow).label).toBe('偏强');
  f.intraday!.metrics!.up=30;expect(m.intradayView(f,intradayNow).label).toBe('暂不能判断');
});
it('expires without fetching and blocks retained, future, next-day and invalid calendar evidence',async()=>{
  const m=await import('./intraday').catch(()=>null);expect(m?.intradayView).toBeTypeOf('function');if(!m)return;
  expect(m.intradayView(intradayFixture(),intradayNow+90_000).label).toBe('偏强');
  expect(m.intradayView(intradayFixture(),intradayNow+90_001).label).toBe('暂不能判断');
  expect(m.intradayView(intradayFixture(),intradayNow,true).label).toBe('暂不能判断');
  expect(m.intradayView(intradayFixture(),intradayNow-60_000).label).toBe('暂不能判断');
  expect(m.intradayView(intradayFixture(),intradayNow+86400_000).label).toBe('暂不能判断');
  const f=intradayFixture();f.calendar!.status='unavailable';expect(m.intradayView(f,intradayNow).label).toBe('暂不能判断');
});
it('does not keep a live label through lunch, auction or close',async()=>{
  const m=await import('./intraday').catch(()=>null);expect(m?.intradayView).toBeTypeOf('function');if(!m)return;
  for(const [time,label] of [['12:00:00','午间暂停'],['14:58:00','非连续交易时段'],['15:01:00','非盘中时段']]){
    expect(m.intradayView(intradayFixture(),Date.parse(`2026-10-27T${time}+08:00`)).label).toBe(label);
  }
});
it('rejects forged classification and invalid count or time-range contracts',async()=>{
  const m=await import('./intraday').catch(()=>null);expect(m?.intradayView).toBeTypeOf('function');if(!m)return;
  for(const mutate of [
    (f:ReturnType<typeof intradayFixture>)=>{f.intraday!.label='偏弱';},
    (f:ReturnType<typeof intradayFixture>)=>{f.intraday!.metrics!.indexUp=3;},
    (f:ReturnType<typeof intradayFixture>)=>{f.intraday!.latestAsOf='2026-10-27T09:59:00+08:00';},
    (f:ReturnType<typeof intradayFixture>)=>{f.intraday!.reasons=['MISSING'];},
  ]){const f=intradayFixture();mutate(f);expect(m.intradayView(f,intradayNow).label).toBe('暂不能判断');}
});
it('keeps pool membership time unknown even when all member quotes are verified',async()=>{
  const m=await import('./intraday').catch(()=>null);expect(m?.poolQuoteView).toBeTypeOf('function');if(!m)return;
  const f=intradayFixture(),p=f.components[0];
  expect(m.poolQuoteView(p,f,intradayNow).label).toBe('报价已核验');
  expect(m.poolQuoteView(p,f,intradayNow+121_000).label).toBe('报价已过期');
  expect(m.poolQuoteView(p,f,intradayNow,true).label).toBe('报价待核验');
  p.quoteVerification!.verified=0;expect(m.poolQuoteView(p,f,intradayNow).label).toBe('报价待核验');
});
it('renders intraday identity, dates and caveats without provider diagnostics',async()=>{
  const m=await import('./IntradayPanel').catch(()=>null);expect(m?.IntradayContent).toBeTypeOf('function');if(!m)return;
  const html=renderToStaticMarkup(<m.IntradayContent market={intradayFixture()} now={intradayNow}/>);
  expect(html).toContain('今日盘中情绪 · 偏强');expect(html).toContain('含 ST');
  expect(html).toContain('不等同于三日情绪周期');expect(html).toContain('09:59:30');
  expect(html).not.toMatch(/Tushare|Tencent|intraday-breadth-index-v1/);
  expect(renderToStaticMarkup(<m.IntradayContent market={intradayFixture()} now={intradayNow} stale/>)).toContain('暂不能判断');
});
