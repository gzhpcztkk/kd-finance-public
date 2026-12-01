const names = {quotes:'指数与观察股',breadth:'全市场宽度',industry:'行业资金',limit_up:'涨停专题池',limit_down:'跌停专题池',failed_board:'炸板专题池'};
const statuses = {ok:'读取成功',partial:'覆盖不全',unavailable:'不可用',timeout:'超时',loading:'尚未读取'};
const modes = {live:'盘中时效已核验',latest_close:'最新收盘',daily_close:'盘后日频 · 日期已核验',historical_daily:'历史日频 · 非当前',session_date_verified:'池日期已核验 · 非实时认证',historical:'历史',intraday_snapshot:'盘中快照',auction_snapshot:'竞价快照',snapshot_unverified:'源时点未核验',cached_stale:'过期缓存',unavailable:'不可用'};
export const modeLabel = mode => modes[mode] ?? '未核验';
export const evidenceRows = (data, disconnected=false) => data?[{checkedAt:data.checkedAt,payloadJson:JSON.stringify({...data,clientDisconnected:disconnected})}]:[];
export function expireMarket(data, now, disconnected=false) {
 if(!data) return data;
 const age=now-Date.parse(data.checkedAt);
 if(!disconnected && Number.isFinite(age) && age>=0 && age<=30000) return data;
 return {...data,status:'degraded',clientExpired:true,clientDisconnected:disconnected,components:data.components.map(c=>({...c,dataMode:'cached_stale',stale:true,rows:c.rows.map(r=>({...r,dataMode:'cached_stale',stale:true})),...(c.constituents?{constituents:c.constituents.map(r=>({...r,dataMode:'cached_stale',stale:true}))}:{})}))};
}
export function timeEvidenceText(evidence) {
 if(evidence?.precision==='trading_day') return `日级：${evidence.field}=${evidence.value}；无时分秒`;
 if(evidence?.precision==='second') return `秒级：${evidence.field}，${evidence.verifiedRows}行；${timeText(evidence.min)} — ${timeText(evidence.max)}`;
 return '见源端时间；未提供独立精度证据';
}
export function timeText(value) {
 if(/^\d{8}$/.test(value??'')) return `${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6,8)}（仅日期）`;
 if (!value || !Number.isFinite(Date.parse(value))) return '未知';
 return new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).format(new Date(value));
}
export function validateMarket(value) {
 function finite(item) {
  if(typeof item==='number' && !Number.isFinite(item)) throw new Error('invalid_number');
  if(item && typeof item==='object') Object.values(item).forEach(finite);
 }
 if(!value || value.readOnly!==true || !Array.isArray(value.components) || !['ok','degraded','unavailable','loading'].includes(value.status)) throw new Error('invalid_market');
 const ids = new Set();
 for(const c of value.components) {
  if(!c || !names[c.id] || ids.has(c.id) || !Array.isArray(c.rows) || !statuses[c.status]) throw new Error('invalid_component');
  ids.add(c.id);
 }
 finite(value);
 return value;
}
export function quoteRows(data, disconnected=false) {
 const c=data?.components?.find(c=>c.id==='quotes');
 return (c?.rows ?? []).map(r=>({...r,dataMode:disconnected?'cached_stale':r.dataMode??c.dataMode,stale:disconnected?true:r.stale}));
}
export function healthRows(data, disconnected=false) {
 const c=data?.calendar;
 const calendar={...c,id:'calendar',label:'交易日历',source:c?.source??'Tushare trade_cal',status:c?.status??'loading',dataMode:data?.clientExpired?'日历待重检':c?.status==='ok'?'日历已核验':'日历未核验',asOf:c?.asOf??null,fetchedAt:c?.fetchedAt??null,note:c?.note??'收盘与盘中判定依赖日历，不按工作日猜测。',received:null,expected:null};
 const rows=Object.entries(names).map(([id,label])=>{
  const c=data?.components?.find(c=>c.id===id);
  return {id,label,source:c?.source??'未返回',status:c?.status??'loading',dataMode:modeLabel(c?.dataMode),asOf:c?.asOf??null,checkedAt:c?.checkedAt,fetchedAt:c?.fetchedAt??null,received:c?.coverage?.received??null,expected:c?.coverage?.expected??null,note:c?.note??'未覆盖，不能按零解释。',error:c?.error,attempts:c?.attempts??[],timeEvidenceText:timeEvidenceText(c?.timeEvidence)};
 });
 return [calendar,...rows].map(r=>({...r,status:disconnected?'客户端失联':statuses[r.status]??r.status,dataMode:disconnected?'过期缓存':r.dataMode}));
}
