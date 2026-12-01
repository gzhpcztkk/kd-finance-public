"""One independently scheduled Mac poll. Durable, expiring Android alert outbox."""
import argparse
from datetime import datetime,timedelta
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import sys

import requests

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from engine import TZ,clock,evaluate,holding_signal,minutes_in_session,valid_book,continuous
from message_detail import card_text, discovery_text, plan_text
from market import sessions,build_plan,breadth,book,bars,cached
from watch_updates import active_cards, sync_latest

HOME=Path.home()/'Library/Application Support/KD-Mobile-Alerts'
TITLES={'watch':'关注区触发','discovery':'新观察线索','invalid':'观察计划失效','research':'买点条件触发 · 研究级','buy':'买入条件确认 · 人工决策','sell':'持仓卖点触发','risk':'风险待核','plan':'盘前观察单','close':'收盘回顾','health':'行情核验受阻','test':'安卓配对测试'}


def now():return datetime.now(TZ)


def read(name,default):
    p=HOME/name
    return json.loads(p.read_text()) if p.exists() else default


def connect(filename="monitor.sqlite"):
    HOME.mkdir(mode=0o700,parents=True,exist_ok=True)
    db=sqlite3.connect(HOME/filename,timeout=10)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, day TEXT, card TEXT, kind TEXT, title TEXT, body TEXT, expires TEXT, delivered TEXT);
    CREATE TABLE IF NOT EXISTS delivery_attempts(id TEXT PRIMARY KEY, started TEXT NOT NULL, state TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS rounds(slot TEXT PRIMARY KEY, details TEXT NOT NULL);
    """)
    return db


def event(db,day,card,kind,body,expires,*,title=None):
    key=f'{day}/{card}/{kind}'
    title=title or TITLES[kind]
    with db:
        if not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM cache WHERE key=?',('withdrawn:'+day+':'+card,)).fetchone():return
        if kind in ('watch','buy','research') and db.execute("SELECT 1 FROM events WHERE day=? AND card=? AND kind='invalid'",(day,card)).fetchone():
            return
        if kind=='invalid':
            db.execute("UPDATE events SET expires=? WHERE day=? AND card=? AND kind IN ('watch','research','buy') AND delivered IS NULL",(now().isoformat(),day,card))
        db.execute("""INSERT INTO events VALUES(?,?,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET
                   title=excluded.title, body=excluded.body, expires=excluded.expires
                   WHERE events.delivered IS NULL AND events.expires<=?""",
                   (key,day,card,kind,title,body,expires.isoformat(),now().isoformat()))



def send(key,title,body,kind=None):
    from message_detail import push_content
    content,mode=push_content(body)
    prefix = '[f]🔴 KD · ' if kind in {'plan','auction','discovery','watch','research','buy','sell','risk','invalid','close'} else 'KD · '
    res=requests.post('https://push.i-i.me/',data={'push_key':key,'title':prefix+title,'content':content,'type':mode},timeout=8,allow_redirects=False)
    if res.status_code!=200 or res.text.strip()!='success':raise RuntimeError('push_gateway_rejected')


def dispatch(db):
    with (HOME/'dispatch.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        _dispatch_locked(db)


def _dispatch_locked(db):
    p=HOME/'device.key'
    if not p.exists():return
    key=p.read_text().strip()
    pending=db.execute("""SELECT e.id FROM events e LEFT JOIN delivery_attempts a ON e.id=a.id
                       WHERE delivered IS NULL AND a.id IS NULL AND expires>? ORDER BY e.rowid""",(now().isoformat(),)).fetchall()
    for (eid,) in pending:
        with db:
            db.execute("INSERT INTO delivery_attempts VALUES(?,?,'inflight')",(eid,now().isoformat()))
        try:
            with db:
                # The quote lane may invalidate an event while an earlier message is being delivered.
                db.execute('BEGIN IMMEDIATE')
                title,body,expiry,kind,delivered,day,card=db.execute(
                    'SELECT title,body,expires,kind,delivered,day,card FROM events WHERE id=?',(eid,)).fetchone()
                at=now()
                if db.execute('SELECT 1 FROM cache WHERE key=?',('withdrawn:'+day+':'+card,)).fetchone():
                    db.execute('UPDATE events SET expires=? WHERE id=?',(at.isoformat(),eid))
                    db.execute('DELETE FROM delivery_attempts WHERE id=?',(eid,))
                    continue
                if delivered or at>=clock(expiry) or (kind in ('research','buy','sell') and not continuous(at)):
                    db.execute('DELETE FROM delivery_attempts WHERE id=?',(eid,))
                    continue
                send(key,title,body+'\n事件 '+hashlib.sha256(eid.encode()).hexdigest()[:10],kind)
                db.execute('UPDATE events SET delivered=? WHERE id=?',(now().isoformat(),eid))
                db.execute('DELETE FROM delivery_attempts WHERE id=?',(eid,))
        except (requests.ConnectTimeout, RuntimeError):
            with db:db.execute('DELETE FROM delivery_attempts WHERE id=?',(eid,))
            raise
        except requests.RequestException:
            # The gateway may already have accepted this POST. Keep the receipt ambiguous, never replay blindly.
            with db:db.execute("UPDATE delivery_attempts SET state='unknown' WHERE id=?",(eid,))
            raise


def plan_for(db,cal,day,t):
    manual=read('plans.json',[])
    seed=json.loads((HERE/'seed.json').read_text())
    bycode={p['code']:p for p in [*seed,*manual] if p['day']==f'{day[:4]}-{day[4:6]}-{day[6:]}'}
    try:
        base=cached(db,'mobile-plan-v4:'+day,lambda:build_plan(db,cal,day,t,list(bycode.values())))
    except (RuntimeError,ValueError,TypeError,KeyError,requests.RequestException):
        if not bycode:raise
        base={'cards':list(bycode.values()),'relay':{},'day':day,'coverage_warning':'自动筛选数据待核，仅保留有日期的事前卡。'}
    # Permit newer hand-frozen plans to supersede the same stock, including after morning generation.
    cards={p['code']:p for p in base['cards']}
    for p in manual:
        if p['day']==f'{day[:4]}-{day[4:6]}-{day[6:]}' and clock(p['from'])<=t:cards[p['code']]=p
    for code,c in list(cards.items()):
        c=dict(c);c['verified_context']=False;cards[code]=c
        ref=c.get('approval_ref','')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,90}\.json',ref):continue
        evidence=read('approved/'+ref,{})
        if not evidence:continue
        ts=clock(evidence['verified_at'])
        c['verified_at']=ts.isoformat()
        c['verified_context']=(evidence.get('card_id')==c['id'] and evidence.get('code')==code
            and evidence.get('day')==c['day'] and 0<=(t-ts).total_seconds()<=300
            and all(evidence.get(k) is True for k in ('portfolio_ok','sector_front','order_flow','health_ok','regime_ok','first_resistance_ok','prior_confirmation_ok'))
            and 0<=evidence.get('limit_downs',-1)<evidence.get('limit_ups',0)
            and 0<=evidence.get('failed_board_ratio',1)<.35)
    return dict(base,cards=active_cards(db,t,cards.values()))


def intraday(db,day,plan,t):
    errors=[]
    try:market=breadth(db,t,day,plan['relay'],{c['code'] for c in plan['cards']})
    except Exception as e:market={'ok':False};errors.append('广度/'+type(e).__name__)
    if len(plan['cards'])<5 and market.get('discovery'):
        pick=market['discovery'][0]
        event(db,day,'intraday-discovery','discovery',
              discovery_text(pick,market),now()+timedelta(minutes=4),
              title=f"{TITLES['discovery']} · {pick['name']}")
    cards={c['code']:c for c in plan['cards']}
    receipt={'breadth':market,'observations':{},'cards':plan['cards'],'errors':errors}
    for code,card in cards.items():
        try:
            try:history=bars(code)
            except Exception as e:
                history=[];errors.append(code+'/分钟/'+type(e).__name__)
            q=book(code);at=now()
            if at.date()!=t.date() or not valid_book(q,at):
                errors.append(code+'/无新鲜报价');continue
            receipt['observations'][code]={'stamp':q['stamp'],'price':q['price']}
            cid=card['id']
            if db.execute("SELECT 1 FROM events WHERE day=? AND card=? AND kind='invalid'",(day,cid)).fetchone():continue
            outcome=evaluate(card,q,history,at,market['ok'])
            if outcome:
                kind,body=outcome
                demoted=""
                if kind=='buy':
                    prior=db.execute("SELECT card FROM events WHERE day=? AND kind='buy'",(day,)).fetchall()
                    groups={p['id']:p.get('theme') for p in cards.values()}
                    if len(prior)>=2 or not card.get('theme') or any(groups.get(x[0])==card['theme'] for x in prior):
                        kind='research'
                        demoted='降为研究级：当日名额、同主线限制或主题登记未通过。' 
                expires=at+timedelta(minutes=4)
                if kind in ('research','buy'):
                    end=at.replace(minute=(at.minute//5)*5,second=0,microsecond=0)+timedelta(minutes=5)
                    expires=min(expires,end,clock(q['stamp'])+timedelta(seconds=30))
                if kind=='buy':expires=min(expires,clock(card['verified_at'])+timedelta(minutes=5))
                event(db,day,cid,kind,card_text(card,kind,body,q,market,expires,demoted),expires,
                      title=f"{TITLES[kind]} · {card['name']}")
                if kind in ('buy','research'):
                    try:dispatch(db)
                    except (requests.RequestException,RuntimeError):errors.append('推送通道待重试')
        except Exception as e:errors.append(code+'/'+type(e).__name__)
    return receipt


def check_positions(db,day,t,quotes=None):
    errors=[]
    quotes={} if quotes is None else quotes
    for h in read('holdings.json',[]):
        code=h['code']
        try:
            if code not in quotes:quotes[code]=book(code)
            q=quotes[code];at=now()
            if not valid_book(q,at):
                errors.append(code+'/持仓报价待核')
                continue
            result=holding_signal(h,q,at)
            if result:
                side='stop' if q['price']<=h['stop'] else 'target'
                event(db,day,f"{code}-holding-{h['entry_day']}-{side}",result[0],
                      f"{code}｜{clock(q['stamp']):%m-%d %H:%M:%S} 北京\n{result[1]}\n计划止损 {h['stop']:.2f} 元，第一目标 {h['target']:.2f} 元。买入日 {h['entry_day']}。比对券商可卖额度及当前买一后再决定。",at+timedelta(minutes=4))
        except (KeyError,TypeError,ValueError,RuntimeError) as e:
            errors.append(code+'/持仓/'+type(e).__name__)
    return errors


def cycle(db,t):
    day=t.strftime('%Y%m%d');hhmm=t.strftime('%H%M')
    if t.weekday()>4 or not ('0845'<=hhmm<='1535'):return '非监测时段'
    cal=sessions(db,t)
    if day not in cal:return '交易所休市'
    if '1131'<=hhmm<'1300' or '1501'<=hhmm<'1520':return '午休或等待收盘数据'
    slot=day+('PRE' if hhmm<'0930' else 'CLOSE' if hhmm>='1520' else t.strftime('%H')+f'{t.minute//5*5:02}')
    if db.execute('SELECT 1 FROM rounds WHERE slot=?',(slot,)).fetchone():return '本轮已记录'
    position_errors=[]
    if minutes_in_session(t):
        position_errors=check_positions(db,day,t)
        try:dispatch(db)
        except (requests.RequestException,RuntimeError):position_errors.append('持仓推送通道待重试')
    plan_error=None
    try:plan=plan_for(db,cal,day,t) if hhmm<'1520' else {}
    except Exception as e:
        plan_error='观察单/'+type(e).__name__
        plan={'cards':active_cards(db,t,[]),'relay':{}}
    if hhmm<'0930':
        if plan_error:raise RuntimeError('plan_sources_missing')
        body=plan_text(plan,t)
        event(db,day,'market','plan',body,t.replace(hour=9,minute=30,second=0))
        details=plan
        if plan.get('coverage_warning'):
            event(db,day,'screen','health',plan['coverage_warning'],t+timedelta(minutes=5))
    elif hhmm>='1520':
        from public_market import pool
        try:cached(db,'public-boards:'+day,lambda:pool(day))
        except (requests.RequestException,ValueError,TypeError,KeyError):
            event(db,day,'closing-pool','health','收盘涨停池未核实，下一交易日候选覆盖可能受限。',t+timedelta(minutes=10))
        counts=dict(db.execute('SELECT kind,count(*) FROM events WHERE day=? GROUP BY kind',(day,)))
        rounds=db.execute('SELECT count(*) FROM rounds WHERE slot LIKE ?',(day+'%',)).fetchone()[0]
        body=f"{day} 已记录 {rounds} 轮；"+'，'.join(f'{TITLES.get(k,k)} {n} 次' for k,n in counts.items())
        from close_review import render
        try:body,details=render(db,day,t,counts)
        except Exception as exc:
            body+='。详细复盘数据待核。'
            details={'rounds':rounds,'counts':counts,'review_error':type(exc).__name__}
        event(db,day,'market','close',body,t.replace(hour=21,minute=0))
    else:
        details=intraday(db,day,plan,t)
        details['errors'].extend(position_errors)
        if plan_error:details['errors'].append(plan_error)
        if plan.get('coverage_warning'):details['errors'].append(plan['coverage_warning'])
        if details['errors']:
            event(db,day,'data','health','部分数据待核：'+'；'.join(details['errors'])[:240],t+timedelta(minutes=4))
    with db:db.execute('INSERT OR REPLACE INTO rounds VALUES (?,?)',(slot,json.dumps(details,ensure_ascii=False)))
    return slot


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['poll','preview','status','pair','positions'])
    args=parser.parse_args();db=connect()
    if args.command=='pair':
        from getpass import getpass
        key=getpass('安卓 PushMe → 获取 Push Key，在此粘贴（隐藏输入）：').strip()
        if not key:raise SystemExit('未配对')
        send(key,TITLES['test'],'KD 独立 Mac 服务通道测试。请在安卓锁屏核实提示。')
        tmp=HOME/'device.new';tmp.write_text(key);tmp.chmod(0o600);tmp.replace(HOME/'device.key')
        print('推送服务已接受测试消息。请在手机核验实际送达。');return
    if args.command=='positions':
        from positions import manage
        manage(HOME);return
    if args.command=='status':
        for lane,label in [('focus','A股重点报价'),('tape','全球盘面'),('news','消息面')]:
            status=read(lane+'-health.json',{})
            print(label,'最近检查',status.get('checked','尚无回执'),status.get('phase') or status.get('error',''))
            if status.get('last_gap'):print('最近轮询间隔异常',status['last_gap'])
        for lane in ('news','tape'):
            latest=read(lane+'-latest.json',{})
            if latest:
                from world import tape_text
                print(latest.get('coverage',{}).get('summary','') if lane=='news' else tape_text(latest))
        health=read('health.json',{})
        print('安卓通道：'+('已配对' if (HOME/'device.key').exists() else '等待配对'))
        print('Mac 最近检查：',health.get('checked','尚未运行'),health.get('round',health.get('error','')))
        if health.get('push_error'):print('推送通道上轮异常：',health['push_error'])
        for store in ('monitor.sqlite','world-news.sqlite','world-tape.sqlite'):
            if not (HOME/store).exists():continue
            with connect(store) as audit:
                ambiguous=audit.execute("SELECT count(*) FROM delivery_attempts").fetchone()[0]
                if ambiguous:print(store,'有',ambiguous,'条发送结果待核，请在手机按事件编号对照。')
        for title,body,sent in db.execute('SELECT title,body,delivered FROM events ORDER BY rowid DESC LIMIT 8'):
            print('\n',title,'·',('网关已接受' if sent else '无发送回执'),'\n',body)
        return
    if args.command=='preview':
        t=now();cal=sessions(db,t);today=t.strftime('%Y%m%d')
        day=next(d for d in cal if d>today or (d==today and t.strftime('%H%M')<'1500'))
        print(json.dumps(plan_for(db,cal,day,t),ensure_ascii=False,indent=2));return
    with (HOME/'poll.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        t=now();status={}
        if t.weekday()<5 and '08:45'<=t.strftime('%H:%M')<'15:00':
            try:
                if t.strftime('%Y%m%d') in sessions(db,t):
                    workspace=read('research-workspace.json',str(ROOT))
                    status['watch_update']=sync_latest(db,t,Path(workspace))
            except Exception as e:
                status['watch_update_error']=type(e).__name__+': '+str(e)[:130]
                event(db,t.strftime('%Y%m%d'),'watch-publication','health','研究观察单同步失败，当前使用上次已登记版本。',t+timedelta(minutes=4))
        try:status['round']=cycle(db,t)
        except Exception as e:
            status['error']=type(e).__name__
            if minutes_in_session(t):event(db,t.strftime('%Y%m%d'),'worker','health','监测数据异常，当前信号未核准。',t+timedelta(minutes=4))
        try:dispatch(db)
        except Exception as e:status['push_error']=type(e).__name__
        status['checked']=t.isoformat()
        tmp=HOME/'health.tmp';tmp.write_text(json.dumps(status,ensure_ascii=False));tmp.replace(HOME/'health.json')
if __name__=='__main__':main()
