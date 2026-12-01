import type {Component,Row} from './model';
import {normalizeCode} from './model';
import type {EmotionDay,MarketResearchPayload,ResearchResult} from './stock/types';
import {validEmotionPayload,EMOTION_UNIVERSE} from './stock/emotion';

export type IndustrySort='net-desc'|'net-asc'|'pct-desc'|'pct-asc';
const finite=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v);
const integer=(v:unknown):v is number=>finite(v)&&Number.isSafeInteger(v)&&v>=0&&v<=100000;
const height=(v:unknown):v is number=>integer(v)&&v>=1&&v<=100;
const record=(v:unknown):v is Row=>!!v&&typeof v==='object'&&!Array.isArray(v);
const str=(v:unknown)=>typeof v==='string'?v:'';
export const stockCode=(v:unknown):v is string=>typeof v==='string'&&/^(sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})$/.test(v);
export const industryCode=(v:unknown):v is string=>typeof v==='string'&&/^\d{6}\.TI$/.test(v);
export function industrySnapshotRows(s?:Component):Row[]{
  return (Array.isArray(s?.rows)?s.rows:[]).filter(record).filter(r=>!r.asOf||r.asOf===s?.asOf);
}
export function sortIndustries(rows:Row[],sort:IndustrySort,query=''):Row[]{
  const key=sort.startsWith('net')?'netYi':'changePct',sign=sort.endsWith('asc')?1:-1,q=query.trim().toLowerCase();
  return rows.filter(record).filter(r=>`${str(r.name)} ${str(r.code)}`.toLowerCase().includes(q)).slice().sort((a,b)=>{
    const av=a[key],bv=b[key];
    if(!finite(av))return finite(bv)?1:0;
    if(!finite(bv))return -1;
    return sign*(av-bv);
  });
}
export interface LadderRow {code:string;name:string;height:number|null;industry:string;firstSeal:string;lastSeal:string;brokenCount:number|null}
export function searchLadderGroups(groups:{level:number;rows:LadderRow[]}[],query:string){
  const q=query.trim().toLowerCase();
  return groups.map(g=>{const rows=g.rows.filter(r=>`${r.code} ${r.name} ${r.industry}`.toLowerCase().includes(q));
    return {...g,rows,total:g.rows.length,matched:rows.length,open:q?rows.length>0:g.level>=2};});
}
export function ladderSummary(rows:LadderRow[],complete:boolean){
  const known=rows.filter(r=>r.height!==null),max=known.length?Math.max(...known.map(r=>r.height!)):0;
  const levels=new Set(known.map(r=>r.height));
  const holes=complete?Array.from({length:max},(_,i)=>i+1).filter(n=>!levels.has(n)):[];
  const grouped=[1,2,3,4,0].map(level=>({level,rows:rows.filter(r=>level===0?r.height===null:level===4?r.height!==null&&r.height>=4:r.height===level)}));
  const industryMap=new Map<string,number>();
  for(const r of rows)if(r.industry)industryMap.set(r.industry,(industryMap.get(r.industry)??0)+1);
  const industries=[...industryMap].map(([name,count])=>({name,count})).sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name,'zh-CN'));
  return {rows,complete,max,holes,grouped,industries,unknownIndustry:rows.filter(r=>!r.industry).length};
}
export function poolLadder(p:Component|undefined,session?:string,stale=false){
  const raw=Array.isArray(p?.rows)?p.rows:[],seen=new Set<string>();let invalid=false;
  const rows:LadderRow[]=[];
  for(const r of raw){
    if(!record(r)||!/^\d{6}$/.test(str(r.code))||!stockCode(normalizeCode(str(r.code)))||seen.has(str(r.code))){invalid=true;continue;}
    seen.add(str(r.code));
    const time=(v:unknown)=>typeof v==='string'&&/^(?:09|10|11|13|14|15):[0-5]\d:[0-5]\d$/.test(v)?v:'';
    rows.push({code:normalizeCode(str(r.code)),name:str(r.name)||str(r.code),height:height(r.height)?r.height:null,industry:str(r.industry),firstSeal:time(r.firstSeal),lastSeal:time(r.lastSeal),brokenCount:integer(r.brokenCount)?r.brokenCount:null});
  }
  rows.sort((a,b)=>(b.height??-1)-(a.height??-1)||a.code.localeCompare(b.code));
  const complete=!stale&&p?.stale!==true&&p?.status==='ok'&&p.dataMode==='session_date_verified'&&!!session&&p.asOf===session&&/^\d{8}$/.test(session)&&
    integer(p.total)&&raw.length===p.total&&p.coverage?.complete===true&&p.coverage.expected===p.total&&p.coverage.received===p.total&&!invalid&&rows.every(r=>r.height!==null);
  return {...ladderSummary(rows,complete),date:p?.asOf??null};
}
function validClosedDay(d:EmotionDay){
  const rows=d.ladder;
  return d.complete&&d.gaps.length===0&&integer(d.limitUp)&&integer(d.height)&&d.height<=100&&Array.isArray(rows)&&rows.length===d.limitUp&&rows.length<=10000&&
    new Set(rows.map(r=>r?.code)).size===rows.length&&rows.every((r,i)=>record(r)&&Object.keys(r).length===2&&stockCode(r.code)&&height(r.height)&&(!i||rows[i-1].height>r.height||rows[i-1].height===r.height&&rows[i-1].code<r.code))&&
    Math.max(0,...rows.map(r=>r.height))===d.height;
}
export function closedLadder(result?:ResearchResult<MarketResearchPayload>,selectedDate?:string,stale=false){
  const p=result?.provenance,data=result?.data;
  const qualified=!stale&&result?.ok===true&&result.schemaVersion===1&&result.code===null&&['ok','partial'].includes(result.state)&&
    ['single_origin','independent_match'].includes(result.verification)&&p?.dataset==='market'&&p.frequency==='daily'&&p.timestampPrecision==='trade_date'&&p.universeId===EMOTION_UNIVERSE&&
    p.methodologyVersion==='non-st-actual-limits-prior-basket-v3'&&p.unit==='ratio'&&p.adjustment==='none'&&['latest_close','historical'].includes(p.dataMode)&&p.stale===false&&validEmotionPayload(data)&&
    p.tradeDate===data.days.at(-1)?.date&&p.asOf===p.tradeDate&&typeof p.fetchedAt==='string'&&Number.isFinite(Date.parse(p.fetchedAt))&&
    Date.parse(p.fetchedAt)<=Date.now()&&Date.parse(`${p.tradeDate}T15:00:00+08:00`)<=Date.now();
  const dates=qualified?data!.days.map(d=>d.date):[];
  const effective=selectedDate&&dates.includes(selectedDate)?selectedDate:dates.at(-1);
  const day=qualified?data!.days.find(d=>d.date===effective):undefined;
  const complete=!!day&&validClosedDay(day);
  const rows:LadderRow[]=complete?day!.ladder!.map(r=>({...r,name:r.code,industry:'',firstSeal:'',lastSeal:'',brokenCount:null})):[];
  return {...ladderSummary(rows,complete),date:day?.date??null,dates,transition:null};
}

export interface IndustryMembers {readOnly:boolean;code:string;state:string;asOf:null;fetchedAt:string;rows:{code:string;name:string}[]}
export function validIndustryMembers(v:IndustryMembers|undefined,code:string):v is IndustryMembers {
  return !!v&&v.readOnly===true&&v.state==='ok'&&v.code===code&&v.asOf===null&&typeof v.fetchedAt==='string'&&Number.isFinite(Date.parse(v.fetchedAt))&&
    Array.isArray(v.rows)&&v.rows.length<=5000&&new Set(v.rows.map(r=>r?.code)).size===v.rows.length&&v.rows.every(r=>record(r)&&stockCode(r.code)&&typeof r.name==='string'&&r.name.length>0&&r.name.length<=60);
}
