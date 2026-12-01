"""Independent, always-on lanes for worldwide prices and public news."""
import hashlib
import json
import math
import os
import sqlite3
import sys
from datetime import timedelta

import monitor as m
from engine import clock


def save_json(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False))
    tmp.replace(path)


def previous(db, key):
    row = db.execute('SELECT value FROM cache WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else None


def put(db, key, value):
    with db:
        db.execute('INSERT OR REPLACE INTO cache VALUES(?,?)', (key, json.dumps(value, ensure_ascii=False)))


def short_id(value):
    return hashlib.sha256(value.encode()).hexdigest()[:20]


def watchlist(t):
    result = {p['code'] for p in m.read('holdings.json', [])}
    result.update(p['code'] for p in m.read('plans.json', []) if p.get('day') == t.date().isoformat())
    path = m.HOME/'monitor.sqlite'
    if not path.exists():
        return result
    with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as db:
        record = db.execute("SELECT value FROM cache WHERE key >= ? AND key < ? ORDER BY key LIMIT 1",
                            ('mobile-plan-v4:'+t.strftime('%Y%m%d'), 'mobile-plan-v4:'+(t+timedelta(days=8)).strftime('%Y%m%d'))).fetchone()
    if record:
        result.update(p['code'] for p in json.loads(record[0]).get('cards', []))
    return result


def news_block(item):
    tag = f"【{item['wire_tag']}】" if item.get('wire_tag') else ''
    lines = [tag + item['title'], f"{item['source']}｜发布 {item.get('published') or '时间待核'}",
             item['body']]
    if item.get('first_seen'):
        lines.append('首次采集 '+str(item['first_seen']))
    if str(item.get('url', '')).startswith('https://'):
        lines.append(item.get('link_label', '原文')+' '+item['url'])
    return '\n'.join(lines)


def tape_text(packet):
    lines=[]
    for row in packet.get('rows',[]):
        if row.get('stamp') and row.get('price') is not None:
            tag='更新报价' if row['state']=='fresh' else '最近已知报价'
            change=row.get('change_pct')
            label=f"{change:+.2f}%" if isinstance(change,(int,float)) else '涨跌待核'
            lines.append(f"{row['name']} {row['price']:g}（{label}），{clock(row['stamp']):%m-%d %H:%M} 北京 · {tag}")
        else:lines.append(f"{row['name']} 报价时间待核")
    return '跨市场行情（各市场涨跌基准见报价源）\n'+'\n'.join(lines)


def news_events(db, packet, t):
    items = packet['items']
    prior = previous(db,'initialised')
    candidates=packet.get('pending_items',[i for i in items if i.get('urgent')])
    new={str(i['id']):i for i in candidates if not previous(db,'sent:'+short_id(str(i['id'])))
         and (not i.get('pending_since') or 0<=(t-clock(i['pending_since'])).total_seconds()<1200)}
    db.execute('CREATE TABLE IF NOT EXISTS wire_outbox(item_id TEXT PRIMARY KEY, event_id TEXT NOT NULL)')
    if prior and new:
        for wire in (False, True):
            ordered = [i for i in new.values() if bool(i.get('rolling_wire')) == wire]
            if wire:
                ordered.sort(key=lambda i: i['published'], reverse=True)
            for start in range(0,len(ordered),4):
                batch=ordered[start:start+4]
                prefix = '7×24 快讯' if wire else '市场消息'
                tag = f"【{batch[0]['wire_tag']}】" if wire and batch[0].get('wire_tag') else ''
                body=f"{t:%m-%d %H:%M} 北京｜{prefix} · 本组 {len(batch)} 条\n\n"
                body+='\n\n'.join(news_block(i) for i in batch)
                body+='\n\n'+packet['coverage'].get('summary','渠道覆盖详见本机值守记录。')
                ids=sorted(str(i['id']) for i in batch)
                with db:
                    # Stable per-item markers and the outbox are committed together.
                    event_id=short_id('|'.join(ids))
                    expires=min([t+timedelta(minutes=15)]+[clock(i['pending_since'])+timedelta(minutes=20)
                                for i in batch if i.get('pending_since')])
                    db.execute("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,NULL)",
                               ('news/'+event_id,t.strftime('%Y%m%d'),event_id,'news',prefix+' · '+tag+batch[0]['title'][:30],
                                body,expires.isoformat()))
                    db.executemany('INSERT OR REPLACE INTO cache VALUES(?,?)',
                                   [('sent:'+short_id(i),json.dumps(t.isoformat())) for i in ids])
                    db.executemany('INSERT OR REPLACE INTO wire_outbox VALUES(?,?)',
                                   [(i,'news/'+event_id) for i in ids] if wire else [])
    with db:
        if items:
            db.execute("INSERT OR REPLACE INTO cache VALUES('initialised','true')")
        db.execute("DELETE FROM cache WHERE key LIKE 'sent:%' AND value < ?",(json.dumps((t-timedelta(days=14)).isoformat()),))
    if packet.get('wire_window'):
        reconcile_wire(db, packet, t)
    # One briefing per window, even on Saturday and Sunday. Outside these windows only changes alert.
    for hour, start in ((8,30),(12,0),(20,30)):
        if t.hour == hour and start <= t.minute < start+15 and items:
            body = f"{t:%m-%d %H:%M} 北京｜重点消息\n\n" + '\n\n'.join(news_block(i) for i in items[:3])
            body += '\n\n'+packet['coverage'].get('summary','来源覆盖待核。')
            tape=m.read('tape-latest.json',{})
            if tape and 0<=(t-clock(tape['captured'])).total_seconds()<=180:
                body+='\n\n'+tape_text(tape)
            m.event(db,t.strftime('%Y%m%d'),f'digest-{hour}','digest',body,t+timedelta(minutes=30),
                    title='市场消息简报 · '+items[0]['title'][:24])


def reconcile_wire(db, packet, t):
    """Queue visible unsent headlines together, independently of research ranking and first-seen time."""
    source = packet['coverage']['sources'][packet['wire_source']]['source']
    window = sorted(packet['wire_window'], key=lambda r:r['published'], reverse=True)
    missing = []
    unresolved = 0
    with db:
        db.execute('BEGIN IMMEDIATE')
        for row in window:
            status = db.execute('''SELECT e.delivered,e.expires,a.state FROM wire_outbox w
                JOIN events e ON e.id=w.event_id LEFT JOIN delivery_attempts a ON a.id=e.id
                WHERE w.item_id=?''', (row['id'],)).fetchone()
            if status and (status[0] or status[1] > t.isoformat() or status[2]):
                continue
            if status is None and previous(db,'sent:'+short_id(row['id'])):
                # Older releases tracked batch membership only in the sent marker.
                # Recover the associated event without retrying an ambiguous delivery.
                signatures = ['\n'+row['title']+'\n'+source+'｜发布 '+row['published']+'\n']
                if row.get('wire_tag'):
                    signatures.append('\n【'+row['wire_tag']+'】'+signatures[0][1:])
                legacy = db.execute("""SELECT e.id,e.delivered,e.expires FROM events e
                    LEFT JOIN delivery_attempts a ON a.id=e.id WHERE e.kind='news'
                    AND (instr(e.body,?)>0 OR instr(e.body,?)>0)
                    ORDER BY (e.delivered IS NOT NULL) DESC,(a.state IS NOT NULL) DESC,
                             e.expires DESC LIMIT 1""",(signatures[0],signatures[-1])).fetchone()
                if legacy:
                    db.execute('INSERT INTO wire_outbox VALUES(?,?)',(row['id'],legacy[0]))
                    if legacy[1] or legacy[2]>t.isoformat() or db.execute(
                            'SELECT 1 FROM delivery_attempts WHERE id=?',(legacy[0],)).fetchone():
                        continue
                else:
                    unresolved += 1
                    continue
            missing.append(row)
        for start in range(0,len(missing),20):
            batch = missing[start:start+20]
            event_id = 'wire-catchup/'+short_id('|'.join(sorted(r['id'] for r in batch)))
            title = f"7×24 快讯补齐 · {batch[-1]['published'][11:16]}–{batch[0]['published'][11:16]} · {len(batch)} 条"
            blocks = []
            for r in batch:
                tag = f"【{r['wire_tag']}】" if r['wire_tag'] else ''
                blocks.append(f"{r['published'][5:16].replace('T',' ')}　{tag}{r['title']}\n{r['link_label']} {r['url']}")
            body = source+' · 窗口补发，以下为原发布时间（北京）\n\n'+'\n\n'.join(blocks)
            db.execute("""INSERT INTO events VALUES(?,?,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET
                          expires=excluded.expires WHERE events.delivered IS NULL""",
                       (event_id,t.strftime('%Y%m%d'),event_id,'news',title,body,(t+timedelta(hours=2)).isoformat()))
            db.executemany('INSERT OR REPLACE INTO wire_outbox VALUES(?,?)',[(r['id'],event_id) for r in batch])
            db.executemany('INSERT OR REPLACE INTO cache VALUES(?,?)',
                           [('sent:'+short_id(r['id']),json.dumps(t.isoformat())) for r in batch])
    packet['wire_reconciliation'] = dict(visible=len(window), added=len(missing), legacy_unresolved=unresolved, source=source)


def market_events(db, packet, t):
    for row in packet['rows']:
        if row.get('state') != 'fresh' or not row.get('stamp'):
            continue
        px = row.get('price')
        if not isinstance(px,(int,float)) or not math.isfinite(px) or px<=0:
            continue
        stamp = clock(row['stamp'])
        if not 0 <= (t-stamp).total_seconds() <= 180:
            continue
        key = 'window:'+row['code']
        snapshot = {'price':px, 'stamp':stamp.isoformat()}
        prior = previous(db,key) or []
        if prior and clock(prior[-1]['stamp'])>=stamp:
            continue
        window=[s for s in prior if 0<(stamp-clock(s['stamp'])).total_seconds()<=900]
        if not window:
            put(db,key,[snapshot])
            continue
        baseline=max(window,key=lambda s:abs(px/s['price']-1))
        delta=100*(px/baseline['price']-1)
        if abs(delta)<0.5:
            put(db,key,window+[snapshot])
            continue
        body = (f"{row['name']}｜{stamp:%m-%d %H:%M:%S} 北京\n"
                f"从 {clock(baseline['stamp']):%H:%M:%S} 的 {baseline['price']:g} 变至 {px:g}，"
                f"区间变动 {delta:+.2f}%。\n来源：{row['source']}。"
                "\n核验：两次报价均有源时间；留意相关市场是否跟随。")
        m.event(db,t.strftime('%Y%m%d'),row['code']+stamp.isoformat(),'tape',body,t+timedelta(minutes=3),
                title=f"盘面异动 · {row['name']} {delta:+.2f}%")
        put(db,key,[snapshot])


def run(lane):
    os.umask(0o077)
    db = m.connect('world-'+lane+'.sqlite')
    t = m.now()
    old = previous(db,'last-start')
    gap = (t-clock(old)).total_seconds() if old else None
    cadence = 20 if lane=='news' else 60
    put(db,'last-start',t.isoformat())
    health = {'checked':t.isoformat(),'cadence_seconds':cadence}
    if gap is not None and gap>cadence*2.5:
        put(db,'last-gap',{'start':old,'end':t.isoformat(),'seconds':round(gap)})
    health['last_gap'] = previous(db,'last-gap')
    try:
        if lane == 'news':
            from news_feed import collect
            packet = collect(t,watchlist(t),cache_dir=m.HOME/'news-cache')
            news_events(db,packet,m.now())
        else:
            from global_tape import collect
            packet = collect(t)
            market_events(db,packet,m.now())
        captured = m.now()
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS history(id TEXT PRIMARY KEY, observed TEXT, value TEXT)')
            if lane=='tape':
                values=[(captured.strftime('%Y%m%d%H%M'), captured.isoformat(), json.dumps(packet['rows'],ensure_ascii=False))]
            else:
                values=[(short_id(str(i['id'])),captured.isoformat(),json.dumps(i,ensure_ascii=False)) for i in packet['items']]
            db.executemany('INSERT OR IGNORE INTO history VALUES(?,?,?)',values)
            db.execute('DELETE FROM history WHERE observed<?',((captured-timedelta(days=14)).isoformat(),))
        packet['captured'] = captured.isoformat()
        save_json(m.HOME/(lane+'-latest.json'),packet)
        health['coverage'] = packet['coverage']
    except Exception as exc:
        health['error'] = type(exc).__name__
    try:
        m.dispatch(db)
    except Exception as exc:
        health['push_error'] = type(exc).__name__
    save_json(m.HOME/(lane+'-health.json'),health)
    db.close()


if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1] not in ('news','tape'):
        raise SystemExit('world.py news|tape')
    run(sys.argv[1])
