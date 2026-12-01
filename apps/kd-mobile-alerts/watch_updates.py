"""Publish dated research-only watch revisions to the same ledger both quote workers read."""
import hashlib
import json
import math
import re
from datetime import time
from pathlib import Path

from engine import clock


def active_cards(db, t, base):
    key = 'published-watch:'+t.date().isoformat()
    row = db.execute('SELECT value FROM cache WHERE key=?',(key,)).fetchone()
    updates = json.loads(row[0]) if row else {}
    paused = db.execute('SELECT 1 FROM cache WHERE key=?',('watch-paused:'+t.date().isoformat(),)).fetchone()
    cards = {c['code']:c for c in updates.values() if not paused and clock(c['from']) <= t and t.time() < time(15)}
    retired = db.execute('SELECT value FROM cache WHERE key=?', ('watch-retired:'+t.date().isoformat(),)).fetchone()
    hidden = set(json.loads(retired[0]) if retired else ()) | set(updates)
    for c in base:
        if c['code'] not in hidden:
            cards.setdefault(c['code'], c)
    invalid = {r[0] for r in db.execute("SELECT card FROM events WHERE day=? AND kind='invalid'",
                                        (t.strftime('%Y%m%d'),))}
    return [c for c in cards.values() if c['id'] not in invalid][:5]


def publish(db, t, document, root):
    origin = Path(document['source'])
    if origin.is_absolute() or '..' in origin.parts or not (root/origin).is_file():
        raise ValueError('计划来源文件无效')
    stamp = clock(document['as_of'])
    if not origin.name.startswith(t.date().isoformat()+'-') or stamp>t or t.time()>=time(15):
        raise ValueError('仅可发布当日收盘前已形成的计划')
    day = t.date().isoformat()
    cards = {}
    for r in document['cards']:
        code = r['code']
        if not re.fullmatch(r'\d{6}\.(?:SH|SZ|BJ)',code) or code in cards:
            raise ValueError('重复或无效代码')
        low,high,level = (float(r[k]) for k in ('low','high','review_below'))
        if not all(math.isfinite(x) for x in (low,high,level)) or not 0<level<=low<=high:
            raise ValueError('观察区或复核价无效')
        if not all(isinstance(r[k],str) and r[k].strip() for k in ('name','condition')):
            raise ValueError('观察说明缺失')
        # Only these fields cross the publication boundary. A watch revision cannot approve an entry.
        uid = f"watch-{code}-{stamp:%Y%m%d%H%M%S}"
        cards[code] = dict(id=uid,day=day,code=code,name=r['name'],low=low,high=high,invalidate=level,
                           condition=r['condition'],source=str(origin),mode='published_watch',as_of=stamp.isoformat(),
                           **{'from':t.isoformat()})
    if len(cards)>5:raise ValueError('每版最多 5 张观察卡')
    key='published-watch:'+day
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT value FROM cache WHERE key=?',(key,)).fetchone()
        saved=json.loads(row[0]) if row else {}
        paused = db.execute('SELECT 1 FROM cache WHERE key=?',('watch-paused:'+day,)).fetchone()
        for code,c in cards.items():
            old=saved.get(code)
            if not paused and old and all(old[k]==c[k] for k in ('low','high','invalidate','condition','name')):
                c['id'],c['from']=old['id'],old['from']
        meta_key='watch-version:'+day
        meta=db.execute('SELECT value FROM cache WHERE key=?',(meta_key,)).fetchone()
        version=json.loads(meta[0]) if meta else max((c['as_of'] for c in saved.values()),default='')
        if stamp.isoformat()<version:raise ValueError('观察卡版本较早')
        migrating = False
        if stamp.isoformat()==version:
            if cards.keys()!=saved.keys() or any(dict(c, **{'from':saved[k]['from']})!=saved[k] for k,c in cards.items()):
                raise ValueError('同一时刻的观察单内容冲突')
            if meta:return 0
            cards=saved
            migrating=True
        retired_key='watch-retired:'+day
        old=db.execute('SELECT value FROM cache WHERE key=?',(retired_key,)).fetchone()
        retired=set(json.loads(old[0]) if old else []) | set(saved) | set(cards)
        # Retain superseded IDs for late quotes returned by an in-flight worker.
        base=db.execute('SELECT value FROM cache WHERE key=?',('mobile-plan-v4:'+t.strftime('%Y%m%d'),)).fetchone()
        prior_cards=list(saved.values())+(json.loads(base[0]).get('cards',[]) if base else [])
        for c in prior_cards:
            if c['code'] in retired and c['id'] not in {r['id'] for r in cards.values()}:
                db.execute('INSERT OR REPLACE INTO cache VALUES(?,?)',('withdrawn:'+t.strftime('%Y%m%d')+':'+c['id'],'true'))
                db.execute("UPDATE events SET expires=? WHERE day=? AND card=? AND delivered IS NULL",
                           (t.isoformat(),t.strftime('%Y%m%d'),c['id']))
        if not migrating:
            db.execute("UPDATE events SET expires=? WHERE day=? AND kind='plan' AND delivered IS NULL",
                       (t.isoformat(),t.strftime('%Y%m%d')))
        db.execute('DELETE FROM cache WHERE key=?',('watch-paused:'+day,))
        db.executemany('INSERT OR REPLACE INTO cache VALUES(?,?)',[(key,json.dumps(cards,ensure_ascii=False)),
                       (retired_key,json.dumps(sorted(retired))),(meta_key,json.dumps(stamp.isoformat()))])
        if migrating:return 0
        changed=list(cards.values())
        ref=hashlib.sha256((str(origin)+stamp.isoformat()).encode()).hexdigest()[:20]
        body=[f'{stamp:%H:%M} 研究更新，{t:%H:%M:%S} 北京起监测，今日收盘到期。']
        for c in changed:
            body.append(f"{c['name']} {c['code']}　观察区 {c['low']:.2f}–{c['high']:.2f} 元。{c['condition']}")
        body.append('仅关注回踩，达到区间后再核验。' if changed else '本版已撤下研究观察卡。')
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,NULL)',
                   (day+'/watch-update/'+ref,day.replace('-',''),ref,'plan','观察计划更新 · '+ ('、'.join(c['name'] for c in changed) or '撤下观察卡'),
                    '\n\n'.join(body),t.replace(hour=15,minute=0,second=0,microsecond=0).isoformat()))
    return len(changed)


def sync_latest(db, t, root):
    day=t.date().isoformat()
    pre=root/'docs/trading-plans'
    live=root/'docs/daily-reviews'
    prefix=re.escape(day)
    def latest(folder,pattern):
        choices=[]
        for doc in folder.iterdir():
            match=re.fullmatch(pattern,doc.name)
            if match and (len(match.groups())==1 or match[1]<=t.strftime('%H%M')):
                choices.append((tuple(int(x) for x in match.groups()),doc))
        return max(choices)[1] if choices else None
    doc=None
    if t.time()>=time(9,15):
        doc=latest(live,prefix+r'-(\d{4})-market-targets-v(\d+)\.md')
    doc=doc or latest(pre,prefix+r'-premarket-news-v(\d+)\.md')
    if not doc:return '当日无研究更新'
    sidecar=doc.with_suffix('.watch.json')
    if sidecar.is_file():
        data=json.loads(sidecar.read_text())
        if data['source']!=str(doc.relative_to(root)):raise ValueError('观察卡与原文路径不符')
        publish(db,t,data,root)
        return doc.name+' · 已登记'
    # Prose is a research notice. Numeric observations in prose alone do not authorize price alerts.
    raw=doc.read_text()
    if not raw.strip():raise ValueError('研究原文为空')
    revision=hashlib.sha256((doc.name+raw).encode()).hexdigest()[:20]
    key=day+'/research-note/'+revision
    if not db.execute('SELECT 1 FROM events WHERE id=?',(key,)).fetchone():
        body=f'{doc.stem}\n文字版更新，上一版研究价位提醒暂停，待本版登记。\n\n'+raw[:4500]
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT OR REPLACE INTO cache VALUES(?,?)',('watch-paused:'+day,json.dumps(doc.name)))
            old=db.execute('SELECT value FROM cache WHERE key=?',('published-watch:'+day,)).fetchone()
            for c in (json.loads(old[0]).values() if old else ()):
                db.execute('INSERT OR REPLACE INTO cache VALUES(?,?)',('withdrawn:'+t.strftime('%Y%m%d')+':'+c['id'],'true'))
                db.execute('UPDATE events SET expires=? WHERE day=? AND card=? AND delivered IS NULL',
                           (t.isoformat(),t.strftime('%Y%m%d'),c['id']))
            db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,NULL)',
                       (key,day.replace('-',''),revision,'plan','研究观察单更新 · '+raw.splitlines()[0].lstrip('# ')[:50],
                        body,t.replace(hour=15,minute=0,second=0,microsecond=0).isoformat()))
    return doc.name+' · 文字更新'
