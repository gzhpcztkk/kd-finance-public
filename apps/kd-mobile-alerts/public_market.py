"""Credential-free HTTPS sources for the standalone worker."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import re
import requests

from a_share_cockpit.breadth import eastmoney_listed_codes
from a_share_cockpit.market_worker import curl
from data_sources.dated_industry import szse_calendar_rows

def listed_universe(day):
    """Use the provider's count plus every distinct, sorted Shanghai/Shenzhen/Beijing page."""
    root = 'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.'
    try:
        count = requests.get(root+'getHQNodeStockCount', params={'node':'hs_a'}, timeout=5)
        count.raise_for_status()
        total = int(count.json())
        if not 4000 < total < 12000:
            raise ValueError('invalid_sina_total')
        def page(i):
            r = requests.get(root+'getHQNodeData', params=dict(node='hs_a', page=i, num=80, sort='symbol', asc=1), timeout=6)
            r.raise_for_status()
            return [row['symbol'] for row in r.json()]
        with ThreadPoolExecutor(4) as workers:
            codes = [code for batch in workers.map(page, range(1,(total+79)//80+1)) for code in batch]
        if (len(codes)!=total or len(set(codes))!=total or {c[:2] for c in codes}!={'sh','sz','bj'}
                or not all(re.fullmatch(r'(?:sh6|sz[03]|bj[489])\d{5}',c) for c in codes)):
            raise ValueError('invalid_sina_membership')
        return {'codes':codes,'source':'新浪沪深京A股分页名单'}
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return {'codes':eastmoney_listed_codes(day),'source':'东方财富沪深京上市名单'}


def calendar(t):
    with requests.Session() as session:
        dates=szse_calendar_rows(session,t,5)
        earlier=(t.replace(day=1)-timedelta(days=32)).replace(day=1)
        if sum(r['is_open'] and r['cal_date']<=t.strftime('%Y%m%d') for r in dates)<41:
            dates+=szse_calendar_rows(session,earlier,5)
        if not any(r['is_open'] and r['cal_date']>t.strftime('%Y%m%d') for r in dates):
            next_month=(t.replace(day=28)+timedelta(days=5)).replace(day=1)
            # Intraday operation only needs today; future-month publication may lag.
            try:dates+=szse_calendar_rows(session,next_month,5)
            except (requests.RequestException,ValueError,KeyError):pass
    return sorted({r['cal_date'] for r in dates if r['is_open']})

def pool(day):
    url='https://push2ex.eastmoney.com/getTopicZTPool'
    r=requests.get(url,params=dict(ut='7eea3edcaed734bea9cbfc24409ed989',dpt='wz.ztzt',Pageindex=0,pagesize=1000,sort='fbt:asc',date=day),timeout=8)
    r.raise_for_status();d=r.json()['data']
    if str(d['qdate'])!=day or int(d['tc'])!=len(d['pool']):raise ValueError('pool_date_or_truncation')
    return [dict(ts_code=b['c']+('.SH' if b['m']==1 else '.SZ' if b['c'][0] in '03' else '.BJ'),name=b['n'],industry=b['hybk'],limit_times=b['lbc'],open_times=b['zbc'],first_time=str(b['fbt']).zfill(6),fd_amount=b['fund'],close=b['p']/1000) for b in d['pool']]

def klines(code,start,end,freq):
    params=dict(secid=('1.' if code.endswith('.SH') else '0.')+code[:6],klt=freq,fqt=0,beg=start,end=end,lmt=1000,fields1='f1,f2,f3,f4,f5,f6',fields2='f51,f52,f53,f54,f55,f56,f57')
    r=requests.get('https://push2his.eastmoney.com/api/qt/stock/kline/get',params=params,timeout=6)
    r.raise_for_status();d=r.json()['data']
    if not d or d['code']!=code[:6]:raise ValueError('history_identity')
    result=[]
    for row in d['klines']:
        stamp,o,c,h,l,v,a=row.split(',');day=stamp[:10].replace('-','')
        if start<=day<=end:result.append(dict(ts_code=code,time=stamp,trade_date=day,open=float(o),close=float(c),high=float(h),low=float(l),vol=float(v)*100,amount=float(a)))
    return result

def histories(db,days,pools,cache,lookback):
    # Limit expensive individual histories to the largest first-board orders each day.
    names=set()
    for rows in pools[:-2]:
        first=[r for r in rows if r['limit_times']==1]
        names.update(r['ts_code'] for r in sorted(first,key=lambda r:-(r.get('fd_amount') or 0))[:20])
    def fetch(code):
        try:return klines(code,lookback[0],days[-1],101)
        except (ValueError,KeyError,requests.RequestException,TypeError):return []
    hist={d:{} for d in days};missing=[];setups={}
    from patterns import prior_setup
    with ThreadPoolExecutor(5) as pool:
        for code,rows in zip(sorted(names),pool.map(fetch,sorted(names))):
            if not rows:missing.append(code)
            by_day={r['trade_date']:r for r in rows}
            if len(by_day)==len(rows) and len(lookback)==40 and all(d in by_day for d in lookback):
                setup=prior_setup([by_day[d] for d in lookback])
                if setup:setups[code]=setup
            for d in days:
                if d in by_day:hist[d][code]=by_day[d]
    # Prior closed first-board prices are already verified by the dated pool.
    for b in pools[-1]:hist[days[-1]].setdefault(b['ts_code'],dict(close=b['close']))
    return [hist[d] for d in days],dict(requested=len(names),missing=missing),setups

def universe_quotes(day,codes):
    def fetch(batch):
        raw,_=curl('https://qt.gtimg.cn/q='+','.join(batch),timeout=4)
        return raw.decode('gb18030',errors='replace') if raw else ''
    with ThreadPoolExecutor(5) as workers:
        batches=list(workers.map(fetch,[codes[i:i+200] for i in range(0,len(codes),200)]))
    return {'codes':codes,'batches':batches}
