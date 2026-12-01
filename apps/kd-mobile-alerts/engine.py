"""Signal classification for one frozen, dated plan. All times are Asia/Shanghai."""
from datetime import datetime, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def clock(value):
    stamp = datetime.fromisoformat(str(value))
    return stamp.replace(tzinfo=TZ) if stamp.tzinfo is None else stamp.astimezone(TZ)


def minutes_in_session(t):
    minute = t.hour * 60 + t.minute
    return 570 <= minute <= 690 or 780 <= minute <= 900


def continuous(t):
    return '09:30' <= t.strftime('%H:%M') < '11:30' or '13:00' <= t.strftime('%H:%M') < '14:57'


def valid_book(q, now):
    if not q or not q.get('stamp') or not minutes_in_session(now):
        return False
    t = clock(q['stamp'])
    return (t.date() == now.date() and minutes_in_session(t) and 0 <= (now-t).total_seconds() <= 30
            and isfinite(q['price']) and q['price'] > 0)


def bar_ends(day):
    for h,m in ((9,30),(13,0)):
        opening=clock(f'{day} {h:02}:{m:02}')
        for i in range(1,25):
            yield opening+timedelta(minutes=5*i)


def retest(card, bars, now):
    """First touched complete bar and immediately following recovery, with no unobserved bars."""
    start = clock(card['from'])
    day = now.strftime('%Y-%m-%d')
    observed = {}
    for b in bars:
        if b.get('ts_code') != card['code']:
            continue
        t = clock(b['time'])
        if t in observed and observed[t] != b:
            return 'gap', None
        observed[t] = b
    touch = None
    confirmed = None
    for h,m in ((9,30),(13,0)):
        opening = clock(f'{day} {h:02}:{m:02}')
        for i in range(1,25):
            end = opening + timedelta(minutes=5*i)
            if end <= start or end > now:
                continue
            if end-timedelta(minutes=5) < start:
                continue
            b = observed.get(end)
            if not b or not all(isfinite(float(b.get(k) or 0)) and float(b.get(k) or 0)>0 for k in ('open','low','high','close','vol')):
                return 'gap', None
            if b['low'] <= card['stop']:
                return 'invalid', end
            if confirmed is not None:
                continue
            if touch:
                last,prev=touch
                if end-last != timedelta(minutes=5):
                    return 'expired', end
                if b['close']>max(b['open'],prev['high']) and b['vol']>prev['vol']:
                    confirmed=end
                    continue
                return 'expired', end
            if b['low']<=card['high'] and b['high']>=card['low']:
                if b['close']<card['low']:
                    return 'invalid',end
                touch=end,b
    if confirmed is not None:return 'confirmed',confirmed
    return ('touch',touch[0]) if touch else ('waiting',None)


def evaluate(card, q, bars, now, market_ok):
    if card['day'] != now.date().isoformat() or clock(card['from'])>now or not valid_book(q,now):
        return None
    px=q['price']
    if card.get('mode')=='published_watch':
        if not continuous(now) or clock(q['stamp'])<clock(card['from']):return None
        if px<card['invalidate']:
            return 'risk',f"报价低于 {card['invalidate']:.2f}，需要复核原文中的失守条件。"
        if card['low']<=px<=card['high']:
            return 'watch',f"报价进入当版观察区 {card['low']:.2f}–{card['high']:.2f}。"
        return None
    if card.get('mode') in ('repair','breakout'):
        from patterns import signal
        return signal(card,q,bars,now,market_ok)
    if card.get('cancel_on_gap') and q.get('open',0)>=card['cancel_on_gap']:
        return 'invalid',f"开盘 {q['open']:.2f} 已接近或超过原卡压力，放弃这张旧卡。"
    if card.get('volume_break'):
        completed=sorted((b for b in bars if b.get('ts_code')==card['code'] and
            clock(card['from'])<=clock(b['time'])<=now and clock(b['time']).date()==now.date()),key=lambda b:clock(b['time']))
        for k in range(5,len(completed)):
            b=completed[k];window=completed[k-5:k+1]
            if (all((clock(y['time'])-clock(x['time'])).total_seconds()==300 for x,y in zip(window,window[1:])) and
                all(float(v['vol'])>0 for v in window) and b['close']<card['invalidate'] and b['vol']>=1.5*sum(v['vol'] for v in window[:-1])/5):
                return 'invalid',f"已完成五分钟线收破 {card['invalidate']:.2f}，量达前五根均量的 1.5 倍。"
        if px<card['invalidate']:return 'risk',f"价格低于 {card['invalidate']:.2f}，原卡要求的放量跌破尚待核实。"
    elif px < card['invalidate'] or (card.get('stop') and px<=card['stop']):
        return 'invalid',f"现价 {px:.2f} 跌破计划防守位，撤销本卡。"
    if not card.get('volume_break'):
        for bar in bars:
            if bar.get('ts_code')!=card['code']:continue
            end=clock(bar['time'])
            if (end.date()==now.date() and clock(card['from'])<=end-timedelta(minutes=5) and end<=now
                    and (0<bar['low']<card['invalidate'] or 0<bar['low']<=card.get('stop',0))):
                return 'invalid',f"{end:%H:%M} 已完成五分钟线触及计划失效条件，撤销本卡。"
    if card.get('stop') and card.get('target'):
        state,t = retest(card,bars,now)
        if state in ('expired','invalid'):
            return 'invalid', f"{t:%H:%M} 首次回踩失败，本卡失效。"
        if state=='confirmed' and 0 <= (now-t).total_seconds() < 300:
            ask=q.get('ask',0)
            if not (continuous(now) and market_ok and 0<q.get('bid',0)<=ask and q.get('ask_lots',0)>0 and card['stop']<ask<=card['high'] and ask>=card['low'] and ask<card['target']):
                return None
            risk=ask-card['stop']+.002*ask
            rr=(card['target']-ask-.002*ask)/risk
            if rr>=2:
                completed=sorted([bar for bar in bars if bar['ts_code']==card['code'] and clock(bar['time']).date()==now.date() and clock(bar['time'])<=t],key=lambda b:clock(b['time']))
                previous=completed[-21:-1]
                volume=sum(float(b['vol']) for b in completed)
                amount=sum(float(b.get('amount') or 0) for b in completed)
                approved=(card.get('grade')=='A' and card.get('score',0)>=88 and card.get('approved_18d') is True
                          and bool(card.get('approval_ref')) and card.get('confirmed_before_retest') is True
                          and len(previous)==20 and all(b['low']<=min(b['close'],b['open'])<=max(b['close'],b['open'])<=b['high'] for b in completed) and completed[-1]['vol']>=1.5*sum(b['vol'] for b in previous)/20
                          and all(isfinite(float(b.get('amount') or 0)) and float(b.get('amount') or 0)>0 and b['low']-.011<=b['amount']/b['vol']<=b['high']+.011 for b in completed)
                          and [clock(b['time']) for b in completed]==[end for end in bar_ends(t.date()) if end<=t]
                          and card.get('verified_context') is True and card.get('verified_at')
                          and 0<=(now-clock(card['verified_at'])).total_seconds()<300
                          and min(px,ask,completed[-1]['close'])>amount/volume
                          and 0<card.get('limit_down',0)<ask<card.get('limit_up',0))
                kind='buy' if approved else 'research'
                return kind,f"{t:%H:%M} 放量收复；卖一 {ask:.2f}，结构失效 {card['stop']:.2f}，第一压力 {card['target']:.2f}，净盈亏比 {rr:.2f}。按每条路径 0.2% 成本估算。"
    if card['low']<=px<=card['high']:
        return 'watch',f"现价 {px:.2f} 进入 {card['low']:.2f}–{card['high']:.2f}，等回踩承接；失效参考 {card['invalidate']:.2f}。"
    return None


def holding_signal(h,q,now):
    if (h.get('tracking')!='manual_lot' and h.get('as_of_day')!=now.date().isoformat()) or not valid_book(q,now):return None
    px=q['price']
    reason='破结构止损' if px<=h['stop'] else '到达计划止盈位' if px>=h['target'] else None
    if not reason:return None
    available=int(h['available'])
    tradable=(continuous(now) and h['entry_day']<now.date().isoformat() and available>0 and q.get('bid',0)>0 and q.get('bid_lots',0)>0)
    detail=f"买一 {q['bid']:.2f}，显示有买盘和可卖持仓" if tradable else '交易时段、T+1、可卖量或买一条件待核'
    return ('sell' if tradable else 'risk'),f"{reason}，现价 {px:.2f}，{detail}。请核对实际持仓。"
