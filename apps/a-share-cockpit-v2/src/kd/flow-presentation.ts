import type {Row} from './model';
import type {FlowSeries} from './stock/types';
import {verifiedCompleteFlowDates} from './stock/metrics';
import {finite} from './stock/chartgeometry';
export type FlowDirection='all'|'inflow'|'outflow';
export function filterIndustryDirection(rows:Row[],direction:FlowDirection){
  return rows.filter(row=>direction==='all'||finite(row.netYi)&&(direction==='inflow'?row.netYi>0:row.netYi<0));
}
export function industryFlowLabel(value:unknown){
  return !finite(value)?'净额未提供':value>0?`净流入 +${value.toFixed(2)}`:value<0?`净流出 ${value.toFixed(2)}`:'净额持平 0.00';
}
export const flowField=(series:FlowSeries):'mainNetYuan'|'netYuan'=>series.rows.some(row=>finite(row.mainNetYuan))||!series.rows.some(row=>row.netDefinition)?'mainNetYuan':'netYuan';
export function preferredFlowSeries(series:FlowSeries[]){
  const rank=(s:FlowSeries)=>{
    const valid=verifiedCompleteFlowDates(s)!==null,available=finite(s.rows.at(-1)?.[flowField(s)]);
    return (valid?4:0)+(valid&&s.provenance.stale===false?8:0)+(available?2:0)+(flowField(s)==='mainNetYuan'?1:0);
  };
  return [...series].sort((a,b)=>rank(b)-rank(a)||(b.rows.at(-1)?.date??'').localeCompare(a.rows.at(-1)?.date??''))[0];
}
export function flowDefinitionLabel(series:FlowSeries){
  return series.methodologyVersion==='tushare-active-l2-net-not-bucket-sum-v1'?'主动买卖净额':flowField(series)==='mainNetYuan'?'主力资金（大单＋超大单）':'分类净额（非主力净额）';
}
