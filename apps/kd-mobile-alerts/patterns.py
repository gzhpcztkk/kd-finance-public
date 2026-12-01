"""Research alerts for the project's platform breakout and B-grade repair screens."""
from datetime import timedelta
from statistics import mean
from engine import clock, continuous


def prior_setup(rows):
    if len(rows) != 40 or any(r['vol'] <= 0 or r['low'] <= 0 for r in rows):
        return None
    closes = [r['close'] for r in rows]
    highs = [r['high'] for r in rows]
    last = rows[-1]
    supply = sorted({highs[i] for i in range(2,38)
                     if highs[i] >= max(highs[i-2:i+3]) and highs[i] >= max(closes[i+1:])-.001})
    roof = max(highs[-10:])
    base = min(r['low'] for r in rows[-10:])
    impulse = any(closes[i] >= 1.05*closes[i-1] and closes[i]>rows[i]['open'] for i in range(30,38))
    if (impulse and closes[-1]<closes[-2]<closes[-3] and last['vol']<mean(r['vol'] for r in rows[-6:-1])
            and closes[-1]>mean(closes[-20:])):
        mode='repair';stop=min(r['low'] for r in rows[-3:]);watch=closes[-1]
    elif roof/base<=1.15 and closes[-1]>=.97*roof:
        mode='breakout';stop=base;watch=roof
    else:
        return None
    return dict(mode=mode,stop=stop,invalidate=stop,level=watch,low=round(.995*watch,2),
                high=round(1.005*watch,2),supply=supply,source='B级修复观察' if mode=='repair' else '平台突破观察')


def signal(card,q,bars,t,market_ok):
    if q['price']<=card['stop']:
        return 'invalid',f"现价 {q['price']:.2f} 触及结构失效位 {card['stop']:.2f}。"
    at_open = t.replace(hour=9,minute=30,second=0,microsecond=0)
    if clock(card['from']) > at_open:
        return None   # The earlier path could not have been monitored under this plan.
    series={}
    for r in bars:
        at=clock(r['time'])
        if r['ts_code']!=card['code'] or at.date()!=t.date() or at>t:continue
        if at in series and series[at]!=r:return None
        series[at]=r
    if any(r['low']<=card['stop'] for r in series.values()):
        return 'invalid',f"已完成五分钟线触及结构失效位 {card['stop']:.2f}，撤销观察。" 
    complete=[]
    total_qty=total_amount=0
    previous_vwap=None
    for opening in [at_open,at_open.replace(hour=13,minute=0)]:
        for i in range(1,25):
            end=opening+timedelta(minutes=5*i)
            if end>t:break
            r=series.get(end)
            if (not r or r['vol']<=0 or r.get('amount',0)<=0
                    or not r['low']-.011<=r['amount']/r['vol']<=r['high']+.011):
                return None
            if r['low']<=card['stop']:return 'invalid',f"{end:%H:%M} 五分钟低点触及 {card['stop']:.2f}，撤销观察。"
            total_qty+=r['vol'];total_amount+=r['amount'];vwap=total_amount/total_qty
            if card['mode']=='breakout':
                confirms=r['close']>card['level']
                if confirms and (len(complete)<5 or r['vol']<2*mean(x['vol'] for x in complete[-5:])):
                    return None
            else:
                confirms=(bool(complete) and i!=1 and complete[-1]['close']<=previous_vwap and
                          r['close']>max(r['open'],vwap) and r['vol']>complete[-1]['vol'])
            if confirms:
                age=(t-end).total_seconds();ask=q.get('ask',0)
                if not (continuous(t) and market_ok and 0<=age<300 and q.get('ask_lots',0)>0
                        and 0<q.get('bid',0)<=ask and ask>card['stop']
                        and min(q['price'],ask)>=(card['level'] if card['mode']=='breakout' else vwap)):return None
                levels=list(card['supply'])
                for k in range(2,len(complete)-2):
                    pivot=complete[k]['high']
                    if pivot>=max(v['high'] for v in complete[k-2:k+3]) and pivot>=max(v['close'] for v in complete[k+1:])-.001:
                        levels.append(pivot)
                first=min((p for p in levels if p>=min(ask,r['close'])+.0049),default=0)
                rr=(first-ask-.002*ask)/(ask-card['stop']+.002*ask)
                if rr<2:return None
                return 'research',f"{card['source']}，{end:%H:%M} 放量确认；卖一 {ask:.2f}，结构失效 {card['stop']:.2f}，首压 {first:.2f}，按往返成本 0.2% 估算净盈亏比 {rr:.2f}。"
            complete.append(r);previous_vwap=vwap
    if card['low']<=q['price']<=card['high']:
        return 'watch',f"{card['source']}，现价 {q['price']:.2f} 接近观察位 {card['level']:.2f}，结构失效位 {card['stop']:.2f}。"
    return None
