"""Fast quotes for holdings and dated observation cards; never approves entries."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import os

import monitor as m
from engine import clock, continuous, valid_book
from message_detail import card_text


def run(db,t):
    day=t.strftime('%Y%m%d')
    if t.weekday()>4 or not ('09:15' <= t.strftime('%H:%M') <= '15:00') or day not in m.sessions(db,t):
        return {'phase':'A股休市'}
    hhmm=t.strftime('%H:%M')
    if '11:30' < hhmm < '13:00':
        return {'phase':'A股午休'}
    row=db.execute('SELECT value FROM cache WHERE key=?',('mobile-plan-v4:'+day,)).fetchone()
    plan=json.loads(row[0]) if row else {}
    seed=json.loads((m.HERE/'seed.json').read_text())
    cards={c['code']:c for c in [*seed,*plan.get('cards',[]),*m.read('plans.json',[])]
           if c['day']==t.date().isoformat() and clock(c['from'])<=t}
    cards={c['code']:c for c in m.active_cards(db,t,cards.values())}
    codes = sorted(set(cards) | {h['code'] for h in m.read('holdings.json',[])})
    auction='09:15' <= hhmm < '09:30'
    def query(code):
        try:return m.book(code,auction=True) if auction else m.book(code)
        except (ValueError,OSError,RuntimeError):return None
    with ThreadPoolExecutor(max_workers=4) as workers:
        quotes=dict(zip(codes,workers.map(query,codes)))
    at=m.now()
    if not auction:
        m.check_positions(db,day,t,quotes)
    observed=0
    for code,card in cards.items():
        q=quotes[code]
        if not q:continue
        stamp=clock(q['stamp'])
        if auction:
            if stamp<clock(card['from']):continue
            if not (stamp.date()==t.date() and '09:15'<=stamp.strftime('%H:%M')<'09:30'
                    and 0<=(at-stamp).total_seconds()<=30 and q.get('price',0)>0):continue
            observed+=1
            if card['low']<=q['price']<=card['high']:
                body=(f"{card['name']} {code}｜{stamp:%H:%M:%S} 北京\n报价源价格 {q['price']:.2f} 元，"
                      f"处于观察区 {card['low']:.2f}–{card['high']:.2f}。\n竞价阶段，仅记录报价变化；开盘后再核实际成交与买卖盘。")
                m.event(db,day,card['id'],'auction',body,at+timedelta(seconds=30),
                        title='竞价参考 · '+card['name'])
            continue
        if not valid_book(q,at):continue
        observed+=1
        if card.get('mode')=='published_watch':
            outcome=m.evaluate(card,q,[],at,False)
            if outcome:
                kind,reason=outcome
                m.event(db,day,card['id'],kind,card_text(card,kind,reason,q,{}),at+timedelta(seconds=30),
                        title=m.TITLES[kind]+' · '+card['name'])
            continue
        # Only quote-based triggers. The slower strategy lane replays all completed bars.
        invalid=not card.get('volume_break') and (q['price']<card['invalidate'] or
                (card.get('stop') is not None and q['price']<=card['stop']))
        if card.get('cancel_on_gap') and q.get('open',0)>=card['cancel_on_gap']:
            kind='invalid';reason=f"开盘 {q['open']:.2f}，触及原卡高开撤销条件。"
        elif invalid:
            kind='invalid';reason=f"最新报价 {q['price']:.2f} 元，触及原卡失效条件。"
        elif continuous(at) and card['low']<=q['price']<=card['high']:
            kind='watch';reason=f"报价进入观察区，开始核对后续承接。"
        else:continue
        m.event(db,day,card['id'],kind,card_text(card,kind,reason,q,{}),at+timedelta(seconds=30),
                title=m.TITLES[kind]+' · '+card['name'])
    m.dispatch(db)
    return {'phase':'开盘竞价' if auction else '盘中','requested':len(codes),'cards_observed':observed,
            'published_watch_ids':[c['id'] for c in cards.values() if c.get('mode')=='published_watch']}


if __name__=='__main__':
    os.umask(0o077)
    db=m.connect()
    t=m.now()
    try:status=run(db,t)
    except Exception as e:status={'error':type(e).__name__}
    status['checked']=t.isoformat()
    p=m.HOME/'focus-health.tmp'
    p.write_text(json.dumps(status,ensure_ascii=False))
    p.replace(m.HOME/'focus-health.json')
    db.close()
