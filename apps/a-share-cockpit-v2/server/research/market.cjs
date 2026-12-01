'use strict';
const UNIVERSE = 'cn-a-non-st-daily-membership-v1';
const GAPS = new Set(['ST_MEMBERSHIP_UNAVAILABLE','SUSPENSION_UNAVAILABLE','DAILY_COVERAGE_INCOMPLETE','NO_TRADE_UNRESOLVED','BREADTH_ZERO_DENOMINATOR','ACTUAL_LIMITS_INCOMPLETE','SEAL_ZERO_DENOMINATOR','LADDER_UNAVAILABLE','UP_POOL_CONFLICT','DOWN_POOL_CONFLICT','PRIOR_BASKET_UNAVAILABLE','SELECTED_RETURN_MISSING','RETURN_PRICE_CONFLICT']);
const record = v => v && typeof v === 'object' && !Array.isArray(v);
const exact = (v, keys) => record(v) && Object.keys(v).length === keys.length && keys.every(k=>Object.hasOwn(v,k));
const day = v => typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0,10) === v;
const count = v => Number.isSafeInteger(v) && v >= 0 && v <= 100000;
const finite = v => typeof v === 'number' && Number.isFinite(v);
const same = (a,b) => finite(a) && finite(b) && Math.abs(a-b) < 1e-10;
const countKeys = ['total','covered','up','down','flat','suspended','noTrade','missing'];
const validCounts = v => record(v) && countKeys.every(k=>count(v[k])) && v.total > 0 && v.covered + v.missing === v.total && v.up+v.down+v.flat+v.suspended+v.noTrade === v.covered;
function validPremium(p,d) {
  if (!exact(p,['version','basketDate','observationDate','adjustment','sampleCount','missingCount','openMean','closeMean','samples']) ||
      p.version!=='prior-fixed-basket-t1-v1' || p.adjustment!=='none' || p.basketDate!==d.basketDate || p.observationDate!==d.date ||
      !Array.isArray(p.samples) || p.sampleCount!==d.basket.length || p.samples.length!==p.sampleCount || !count(p.missingCount) ||
      !p.samples.every((r,i)=>exact(r,['code','height','openReturn','closeReturn']) && r.code===d.basket[i].code && r.height===d.basket[i].height &&
        r.closeReturn===d.basket[i].return && (r.closeReturn===null || finite(r.closeReturn) && r.closeReturn> -1) &&
        (r.openReturn===null || finite(r.openReturn) && r.openReturn> -1))) return false;
  if (p.missingCount!==p.samples.filter(r=>r.openReturn===null || r.closeReturn===null).length || p.closeMean!==d.coreReturn) return false;
  return ['open','close'].every(column=>{
    const values=p.samples.map(r=>r[`${column}Return`]);
    return values.length && values.every(finite) ? same(p[`${column}Mean`],values.reduce((a,b)=>a+b,0)/values.length) : p[`${column}Mean`]===null;
  });
}
function validMarket(value) {
  if (!exact(value,['universeId','expectedDates','priorDate','days']) || value.universeId !== UNIVERSE || !day(value.priorDate) ||
      !Array.isArray(value.expectedDates) || value.expectedDates.length !== 3 || !value.expectedDates.every(day) ||
      [value.priorDate,...value.expectedDates].some((v,i,arr)=>i>0 && v<=arr[i-1]) ||
      !Array.isArray(value.days) || !value.days.length || value.days.length>3) return false;
  const seen = new Set();
  return value.days.every((d,i) => {
    if (!record(d)) return false;
    const keys = [...countKeys,'allA','date','universeId','complete','limitUp','failedClose','limitDown','height','breadth','seal','coreReturn','basketDate','basket','supplierU','supplierD','supplierZ','downVerifiedCodes','upVerified','gaps'];
    if (Object.hasOwn(d, 'ladder')) keys.push('ladder');
    if (Object.hasOwn(d, 't1Premium')) keys.push('t1Premium');
    if (!exact(d,keys) || !value.expectedDates.includes(d.date) || seen.has(d.date) || i>0 && d.date<=value.days[i-1].date || d.universeId!==UNIVERSE ||
        !validCounts(d) || !exact(d.allA,countKeys) || !validCounts(d.allA) || countKeys.some(k=>d[k]>d.allA[k]) ||
        !Array.isArray(d.gaps) || d.gaps.length>GAPS.size || new Set(d.gaps).size!==d.gaps.length || !d.gaps.every(g=>GAPS.has(g)) ||
        typeof d.complete!=='boolean' || d.complete !== (d.gaps.length===0) ||
        !['limitUp','failedClose','limitDown','height','supplierU','supplierD','supplierZ'].every(k=>d[k]===null || count(d[k])) ||
        ['limitUp','failedClose','limitDown'].some(k=>d[k]!==null && d[k]>d.up+d.down+d.flat) || d.height>100 ||
        !['breadth','seal'].every(k=>d[k]===null || finite(d[k]) && d[k]>=0 && d[k]<=1) ||
        !(d.coreReturn===null || finite(d.coreReturn) && d.coreReturn>=-1 && d.coreReturn<=100)) return false;
    seen.add(d.date);
    if (Object.hasOwn(d,'ladder') && d.ladder!==null) {
      if (!d.complete || !Array.isArray(d.ladder) || d.ladder.length!==d.limitUp ||
          new Set(d.ladder.map(r=>r?.code)).size!==d.ladder.length ||
          !d.ladder.every((r,j)=>exact(r,['code','height']) && typeof r.code==='string' && /^(sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})$/.test(r.code) &&
            Number.isSafeInteger(r.height) && r.height>=1 && r.height<=100 && (!j || d.ladder[j-1].height>r.height || d.ladder[j-1].height===r.height && d.ladder[j-1].code<r.code)) ||
          (d.ladder.length ? d.ladder[0].height : 0)!==d.height) return false;
    }
    if (!Array.isArray(d.downVerifiedCodes) || d.downVerifiedCodes.length>6000 ||
        !d.downVerifiedCodes.every((c,i)=>typeof c==='string' && /^(sh6\d{5}|sz[03]\d{5})$/.test(c) && (!i || c>d.downVerifiedCodes[i-1])) ||
        d.downVerifiedCodes.length && (!count(d.supplierD) || !count(d.limitDown) || d.supplierD+d.downVerifiedCodes.length>d.limitDown)) return false;
    if (!Array.isArray(d.upVerified) || d.upVerified.length>6000 ||
        !d.upVerified.every((r,j)=>exact(r,['code','height']) && typeof r.code==='string' && /^(sh6\d{5}|sz[03]\d{5})$/.test(r.code) &&
          Number.isSafeInteger(r.height) && r.height>=1 && r.height<=3 && (!j || r.code>d.upVerified[j-1].code) &&
          (d.height===null || r.height<=d.height) && (!Array.isArray(d.ladder) || d.ladder.some(x=>x.code===r.code && x.height===r.height))) ||
        d.upVerified.length && (!count(d.supplierU) || !count(d.limitUp) || d.supplierU+d.upVerified.length>d.limitUp)) return false;
    const verifiedDown = new Set(d.downVerifiedCodes);
    if (d.upVerified.some(r=>verifiedDown.has(r.code)) ||
        Array.isArray(d.ladder) && d.ladder.some(r=>verifiedDown.has(r.code))) return false;
    if (d.breadth !== null && !same(d.breadth,d.up/(d.up+d.down)) || d.seal!==null && (!count(d.limitUp) || !count(d.failedClose) || !same(d.seal,d.limitUp/(d.limitUp+d.failedClose)))) return false;
    const expectedBasketDate = [value.priorDate,...value.expectedDates][value.expectedDates.indexOf(d.date)];
    if (!Array.isArray(d.basket) || d.basket.length>5 || !(d.basketDate===null || d.basketDate===expectedBasketDate) ||
        d.basket.length>0 && d.basketDate===null || new Set(d.basket.map(r=>r?.code)).size !== d.basket.length) return false;
    if (!d.basket.every((r,index)=>exact(r,['code','height','return']) && /^(sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})$/.test(r.code) && count(r.height) && r.height>=1 && r.height<=100 &&
        (r.return===null || finite(r.return) && r.return>=-1 && r.return<=100) && (index===0 || d.basket[index-1].height>r.height || d.basket[index-1].height===r.height && d.basket[index-1].code<r.code))) return false;
    const available = d.basket.length>0 && d.basket.every(r=>finite(r.return));
    if (d.coreReturn!==null && (!available || !same(d.coreReturn,d.basket.reduce((sum,r)=>sum+r.return,0)/d.basket.length))) return false;
    if (Object.hasOwn(d,'t1Premium') && !validPremium(d.t1Premium,d)) return false;
    if (d.complete && (['breadth','seal','height','coreReturn','limitUp','failedClose','limitDown'].some(k=>d[k]===null) || d.missing || d.noTrade || !available || !count(d.supplierU) || d.supplierU+d.upVerified.length!==d.limitUp || !count(d.supplierD) || d.supplierD+d.downVerifiedCodes.length!==d.limitDown)) return false;
    return true;
  });
}
module.exports = { validMarket, UNIVERSE };
