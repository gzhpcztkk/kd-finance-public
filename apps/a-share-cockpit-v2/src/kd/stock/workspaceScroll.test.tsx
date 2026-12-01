import { beforeEach, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import type { ContextPayload, ResearchResult } from './types';
import { Workspace } from './Workspace';

// Inspect the registered hook and invoke only its commit callback; parent browser QA
// verifies actual layout. No network effects or browser-wide scrolling are executed.
const harness=vi.hoisted(()=>({effects:[] as {run:()=>void;deps:unknown[]}[],ref:{current:null as {scrollTop:number}|null}}));
vi.mock('react',async importOriginal=>({...await importOriginal<typeof import('react')>(),
  useEffect:(run:()=>void,deps:unknown[])=>harness.effects.push({run,deps}),
  useRef:()=>harness.ref,
}));
beforeEach(()=>{harness.effects=[];harness.ref.current={scrollTop:720};});
const context={ok:true,schemaVersion:1,code:'sz000001',state:'partial',provenance:null,verification:'not_comparable',attempts:[],data:{identity:{name:'测试'},coverageReasons:[],frontRowEvidence:[]}} as unknown as ResearchResult<ContextPayload>;

it('resets the own stock scroller on panel/code changes, not refresh or arriving data',()=>{
  const render=(code:string,panel:'evidence'|'finance',refresh:number,ctx=context)=>{
    harness.effects=[];
    renderToStaticMarkup(<Workspace code={code} panel={panel} context={ctx} refresh={refresh} onPanel={()=>{}} onClose={()=>{}}/>);
    const effect=harness.effects.find(e=>e.deps.length===2&&e.deps[0]===code&&e.deps[1]===panel);
    expect(effect,'local scroll reset hook uses exactly code and panel').toBeDefined();
    return effect!;
  };
  const first=render('sz000001','evidence',0);
  first.run(); expect(harness.ref.current!.scrollTop).toBe(0);
  harness.ref.current!.scrollTop=910;
  const refreshed=render('sz000001','evidence',1,{...context});
  expect(refreshed.deps).toEqual(first.deps); // React does not rerun an equal dependency list.
  expect(harness.ref.current!.scrollTop).toBe(910);
  const next=render('sz000001','finance',1);
  expect(next.deps).not.toEqual(first.deps); next.run();
  expect(harness.ref.current!.scrollTop).toBe(0);
  harness.ref.current!.scrollTop=330;
  const stock=render('sh600519','finance',1);
  expect(stock.deps).not.toEqual(next.deps); stock.run();
  expect(harness.ref.current!.scrollTop).toBe(0);
  harness.ref.current=null; expect(()=>stock.run()).not.toThrow();
});
