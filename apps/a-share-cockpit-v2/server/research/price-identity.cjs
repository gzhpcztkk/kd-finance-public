'use strict';
const exact=(v,keys)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));
const day=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const clock=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(s)&&day(s.slice(0,10))&&Number.isFinite(Date.parse(s));
function validPriceIdentity(e,code,p,bars,now=Date.now()){
 if(!exact(e,['version','checkedAt','identity'])||e.version!=='active-stock-basic-exact-v1'||!clock(e.checkedAt)||e.checkedAt!==p?.fetchedAt||
    !Number.isFinite(now)||Date.parse(e.checkedAt)>now||!/^(sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})$/.test(code))return false;
 const i=e.identity;
 if(!exact(i,['code','tsCode','name','exchange','market','listDate','listStatus','provider']))return false;
 const checkDay=new Date(Date.parse(e.checkedAt)+8*3600000).toISOString().slice(0,10);
 return i.code===code&&i.tsCode===`${code.slice(2)}.${code.slice(0,2).toUpperCase()}`&&i.exchange===({sh:'SSE',sz:'SZSE',bj:'BSE'})[code.slice(0,2)]&&
  i.provider==='Tushare'&&i.listStatus==='L'&&['主板','创业板','科创板','北交所','中小板','CDR'].includes(i.market)&&
  typeof i.name==='string'&&i.name.trim().length>0&&i.name.length<=80&&!/[<>\x00-\x1f\x7f]/.test(i.name)&&
  day(i.listDate)&&i.listDate<=checkDay&&day(p.tradeDate)&&i.listDate<=p.tradeDate&&Array.isArray(bars)&&bars.length>0&&
  bars.every(b=>day(b.date)&&b.date>=i.listDate);
}
module.exports={validPriceIdentity};
