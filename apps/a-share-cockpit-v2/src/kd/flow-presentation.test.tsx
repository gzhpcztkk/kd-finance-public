import {expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {IndustryPanel} from './IndustryPanel';
import {FlowPanel} from './stock/FlowPanel';
import type {FlowSeries} from './stock/types';
import {filterIndustryDirection,industryFlowLabel,preferredFlowSeries,flowDefinitionLabel} from './flow-presentation';

const series=(main=true,date='2026-10-27',stale=false):FlowSeries=>({methodologyVersion:main?'main-v1':'classified-v1',provenance:{dataset:'flow',frequency:'daily',universeId:null,timestampPrecision:'trade_date',provider:'hidden',channel:'hidden',upstreamOrigin:'hidden',methodologyVersion:main?'main-v1':'classified-v1',tradeDate:date,asOf:date,fetchedAt:'2026-10-27T16:00:00+08:00',dataMode:'latest_close',stale,unit:'CNY',adjustment:'none',expected:1,received:1,complete:true},rows:[{date,mainNetYuan:main?8362000:null,mainNetPct:main?1.06:null,netYuan:main?null:1230000,netDefinition:main?undefined:'classified',largeNetYuan:main?-22784800:null,extraLargeNetYuan:main?31146800:null,buyYuan:null,sellYuan:null}]});
it('direction filters keep missing and zero distinct and never mutate source',()=>{
 const rows=[{netYi:3},{netYi:-4},{netYi:0},{netYi:null},{netYi:NaN}];
 expect(filterIndustryDirection(rows,'inflow')).toEqual([rows[0]]);
 expect(filterIndustryDirection(rows,'outflow')).toEqual([rows[1]]);
 expect(filterIndustryDirection(rows,'all')).toEqual(rows);expect(rows).toHaveLength(5);
});
it('industry direction label states sign and missing explicitly',()=>{
 expect(industryFlowLabel(3)).toBe('净流入 +3.00');expect(industryFlowLabel(-4)).toBe('净流出 -4.00');
 expect(industryFlowLabel(0)).toBe('净额持平 0.00');expect(industryFlowLabel(null)).toBe('净额未提供');
});
it('prefers verified fresh main series independent of source ordering',()=>{
 const classified=series(false),main=series();expect(preferredFlowSeries([classified,main])).toBe(main);
 const stale=series(true,'2026-10-26',true);expect(preferredFlowSeries([stale,classified])).toBe(classified);
 const older=series(true,'2026-10-23');expect(preferredFlowSeries([older,main])).toBe(main);
 expect(preferredFlowSeries([])).toBeUndefined();
});
it('never prioritizes an unverified series as current main',()=>{
 const bad=series();bad.provenance.dataMode='unverified';const good=series(false);
 expect(preferredFlowSeries([bad,good])).toBe(good);
});
it('unknown freshness never outranks explicitly fresh evidence',()=>{
 const unknown=series(true);unknown.provenance.stale=null;const fresh=series(true,'2026-10-26');
 expect(preferredFlowSeries([unknown,fresh])).toBe(fresh);
});
it('labels methodologies instead of providers or opaque numbers',()=>{
 expect(flowDefinitionLabel(series())).toBe('主力资金（大单＋超大单）');
 expect(flowDefinitionLabel(series(false))).toBe('分类净额（非主力净额）');
 const active=series(false);active.methodologyVersion='tushare-active-l2-net-not-bucket-sum-v1';
 expect(flowDefinitionLabel(active)).toBe('主动买卖净额');
});
it('industry exposes direction and sort alongside search',()=>{
 const html=renderToStaticMarkup(<IndustryPanel market={{components:[]}}/>);
 for(const text of ['资金方向','仅净流入','仅净流出','资金流排序'])expect(html).toContain(text);
});
it('daily selected main KPIs precede the independent intraday snapshot',()=>{
 const main=series();const html=renderToStaticMarkup(<FlowPanel result={{ok:true,schemaVersion:1,code:'sh600000',state:'ok',verification:'not_comparable',attempts:[],provenance:null,data:{series:[series(false),main],snapshot:null,snapshotProvenance:null}}}/>);
 expect(html.indexOf('收盘资金')).toBeLessThan(html.indexOf('盘中资金快照'));
 for(const text of ['最新主力净额','主力净占比','5 日净额合计','20 日净额合计','1.06%','大单净额','超大单净额'])expect(html).toContain(text);
 expect(html).not.toContain('口径 1');expect(html.replace(/<[^>]*>/g,'')).not.toContain('hidden');
});
