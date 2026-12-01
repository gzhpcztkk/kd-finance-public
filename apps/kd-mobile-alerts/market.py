"""Read dated public data using the project's providers; never call a broker."""
from datetime import timedelta
import json
import re

from a_share_cockpit.market_worker import curl
from a_share_cockpit.breadth import summarize
import public_market as public

from engine import clock


def cached(db,key,loader):
    row=db.execute('SELECT value FROM cache WHERE key=?',(key,)).fetchone()
    if row:return json.loads(row[0])
    value=loader()
    with db:db.execute('INSERT OR REPLACE INTO cache VALUES (?,?)',(key,json.dumps(value,ensure_ascii=False)))
    return value


def sessions(db,now):
    day=now.strftime('%Y%m%d')
    return cached(db,'szse-long:'+day,lambda:public.calendar(now))


def build_plan(db,cal,day,now,seed):
    cut=cal.index(day)
    prior=cal[cut-8:cut]
    if len(prior)!=8:raise ValueError('warmup_missing')
    import requests
    from pathlib import Path
    boards=[];missing_pools=[]
    for d in prior:
        def source():
            archive=Path.home()/'Library/Application Support/KD-Mobile-Alerts/runtime/board-history'/(d+'.json')
            return json.loads(archive.read_text()) if archive.exists() else public.pool(d)
        try:boards.append(cached(db,'public-boards:'+d,source))
        except (ValueError,KeyError,TypeError,requests.RequestException):
            boards.append([]);missing_pools.append(d)
    if not boards[-1] and prior[-1] in missing_pools:raise ValueError('previous_pool_unavailable')
    history,history_coverage,setups=public.histories(db,prior,boards,cached,cal[max(0,cut-40):cut])
    iso=f'{day[:4]}-{day[4:6]}-{day[6:]}'
    cards=[dict(p) for p in seed if p['day']==iso]
    names={c['code'] for c in cards}
    candidates=[]
    for i,pool in enumerate(boards):
        for b in pool:
            code=b['ts_code'];name=b['name'];last=history[-1].get(code)
            if b.get('limit_times')!=1 or 'ST' in name.upper() or '退' in name or not last or code in names:continue
            if i==7 and b.get('open_times')==0 and str(b.get('first_time') or '999999').zfill(6)<'100000':
                # This is a watch for a retest of the previous board, not a buy ticket.
                level=b['close']; low=round(level*.99,2); high=round(level*1.01,2)
                extra={};kind='一进二观察';inv=low;order=(1,-(b.get('fd_amount') or 0))
            elif i<=5 and i+2<len(history):
                trail=[m.get(code) for m in history[i:]]
                if not all(r and 'low' in r for r in trail):continue
                d1,d2,d3=trail[:3]; base=d1['low'];roof=d1['high'];span=roof-base
                if not (span>0 and d2['close']>roof and d3['close']<d2['close'] and d3['amount']<2*d2['amount'] and min(r['low'] for r in trail[2:])>base):continue
                low,high=round(roof-.8*span,2),round(roof-.6*span,2)
                if not .98*low<=last['close']<=1.05*high:continue
                pressures=[r['high'] for r in trail[1:] if high<r['high']<roof]
                extra=dict(stop=base,target=min([roof]+pressures));kind='N形回踩粗筛';inv=base
                order=(0,abs(last['close']-(low+high)/2)/high)
            else:continue
            candidates.append((order,code,dict(id=f'{day}-{code}-{prior[i]}',day=iso,
                code=code,name=name,low=low,high=high,invalidate=inv,source=kind,**{'from':now.isoformat()},**extra)))
    board_names={r['ts_code']:r['name'] for pool in boards for r in pool}
    for code,setup in setups.items():
        if code in names or 'ST' in board_names[code].upper() or '退' in board_names[code]:continue
        order=(2 if setup['mode']=='repair' else 3,-history[-1][code]['amount'])
        candidates.append((order,code,dict(setup,id=f"{day}-{code}-{setup['mode']}",code=code,
                         name=board_names[code],day=iso,**{'from':now.isoformat()})))
    ranked=sorted(candidates,key=lambda x:(x[0],x[1]))
    modes=set()
    for diversify in (True,False):
        for _,code,card in ranked:
            if len(cards)>=4:break
            if code in names or (diversify and card['source'] in modes):continue
            cards.append(card);names.add(code);modes.add(card['source'])
    leaders={r['industry'] for r in boards[-1] if (r.get('limit_times') or 0)>=2}
    relay={r['ts_code']:{'name':r['name'],'industry':r['industry']} for r in boards[-1]
           if r.get('limit_times')==1 and r.get('industry') in leaders and 'ST' not in r['name'] and '退' not in r['name']}
    return {'day':day,'previous':prior[-1],'missing_pools':missing_pools,'history_coverage':history_coverage,'pool_rows':sum(map(len,boards)),'cards':cards[:5],'relay':relay}


def breadth(db,now,day,relay,excluded):
    universe=cached(db,'listed-v2:'+day,lambda:public.listed_universe(day))
    codes=universe['codes']
    bundle=public.universe_quotes(day,codes)
    # The provider finishes after the original poll time.
    from a_share_cockpit.market_time import local_now
    end=local_now()
    result=summarize(bundle['codes'],bundle['batches'],end,{'status':'ok','isOpen':True,'date':day,'session':day,'lastCompletedSession':day})
    xs=result['constituents'];live=[r for r in xs if r.get('asOf') and r.get('classification') in ('up','down','flat') and 0<=(end-clock(r['asOf'])).total_seconds()<=180]
    up=sum(r['classification']=='up' for r in live);down=sum(r['classification']=='down' for r in live)
    market_ok=len(live)>=.9*len(xs) and up>down
    picks=[]
    for r in live:
        code=r['code'][2:]+'.'+r['code'][:2].upper()
        if code not in relay or code in excluded:continue
        change=100*(r['price']/r['previousClose']-1)
        if 3<=change<=7:
            picks.append(dict(code=code,change=round(change,2),stamp=r['asOf'],price=r['price'],**relay[code]))
    picks.sort(key=lambda x:(-x['change'],x['code']))
    return dict(source=universe['source'],listed=len(xs),fresh=len(live),up=up,down=down,ok=market_ok,discovery=picks[:1] if market_ok else [])


def book(code, *, auction=False):
    sym=code[-2:].lower()+code[:6]
    raw,_=curl('https://qt.gtimg.cn/q='+sym,timeout=4)
    if not raw:return None
    matched=re.fullmatch(r'v_'+sym+r'="(.*?)";',raw.decode('gb18030',errors='replace').strip())
    if not matched:return None
    f=matched[1].split('~')
    if len(f)<38 or f[2]!=code[:6] or not re.fullmatch(r'\d{14}',f[30]) :return None
    if not auction and float(f[6] or 0)<=0:return None
    from datetime import datetime
    if auction and float(f[6] or 0)<=0:
        # Use matched indicative buy/sell prices only. Yesterday's last price is not an auction tick.
        bid,ask=float(f[9] or 0),float(f[19] or 0)
        if not (bid==ask and bid>0 and float(f[10] or 0)>0 and float(f[20] or 0)>0):return None
        price=bid
    else:price=float(f[3])
    return dict(stamp=datetime.strptime(f[30],'%Y%m%d%H%M%S').isoformat(),price=price,open=float(f[5]),
                bid=float(f[9] or 0),bid_lots=float(f[10] or 0),ask=float(f[19] or 0),ask_lots=float(f[20] or 0))


def bars(code):
    from a_share_cockpit.market_time import local_now
    day=local_now().strftime('%Y%m%d')
    return public.klines(code,day,day,5)
