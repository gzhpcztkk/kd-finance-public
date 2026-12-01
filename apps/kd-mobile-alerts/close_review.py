"""Standalone dated A-share close review. Network reads only, no orders or pushes."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import math
import re

import requests

from a_share_cockpit.breadth import summarize
from data_sources.dated_industry import fetch_industry
from engine import TZ, clock
import public_market


INDICES = {'sh000001': '上证', 'sz399001': '深成', 'sz399006': '创业板'}
KINDS = {'watch': '触及关注区', 'research': '研究触发', 'buy': '买点确认',
         'invalid': '原卡失效', 'risk': '风险待核', 'sell': '持仓卖点',
         'auction': '竞价参考', 'discovery': '盘中发现'}
POOLS = {'ZT': '涨停', 'DT': '跌停', 'ZB': '炸板'}


def _get(url, params):
    reply = requests.get(url, params=params, timeout=(3, 5))
    reply.raise_for_status()
    return reply.json()


def _numeric(value, positive=False):
    value = float(value)
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError('invalid_number')
    return value


def _index_daily(code, day):
    market = int(code[:2] == 'sh')
    p = dict(secid=f'{market}.{code[2:]}', beg=day, end=day, klt=101, fqt=0,
             fields1='f1,f2,f3', fields2='f51,f52,f53,f54,f55,f56,f57,f58,f59,f60')
    d = _get('https://push2his.eastmoney.com/api/qt/stock/kline/get', p)['data']
    if (d['code'] != code[2:] or d['market'] != market or len(d['klines']) != 1):
        raise ValueError('index_identity_or_missing')
    stamp, opened, close, high, low, _, amount, _, change, _ = d['klines'][0].split(',')
    if stamp.replace('-', '') != day:
        raise ValueError('index_date')
    return dict(source='东财日K', date=day, close=_numeric(close, True), open=_numeric(opened, True),
                high=_numeric(high, True), low=_numeric(low, True),
                change=_numeric(change), amount=_numeric(amount, True))


def _minute_index(code, day):
    obj = _get('https://web.ifzq.gtimg.cn/appstock/app/minute/query', {'code': code})['data'][code]
    data, qt = obj['data'], obj['qt'][code]
    if str(data['date']) != day or qt[2] != code[2:] or qt[30][:8] != day:
        raise ValueError('minute_date_or_code')
    ticks = {}
    for row in data['data']:
        hm, close, _, amount = row.split()
        if hm in ticks:
            raise ValueError('duplicate_minute')
        ticks[hm] = (_numeric(close, True), _numeric(amount))
    end, amount = ticks['1500']
    if abs(end - _numeric(qt[3], True)) > .011 or amount <= 0:
        raise ValueError('minute_close_conflict')
    prev = _numeric(qt[4], True)
    return dict(source='腾讯15:00分时', date=day, close=end, change=(end / prev - 1) * 100,
                amount=amount, path={hm: ticks[hm][0] for hm in ('0930','1130','1400','1500') if hm in ticks})


def _index(code, day):
    try:
        result = _index_daily(code, day)
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
        return _minute_index(code, day)
    if code == 'sh000001':
        try:
            minute = _minute_index(code, day)
            if abs(result['close'] - minute['close']) <= .011:
                result['path'] = minute['path']
                result['path_source'] = minute['source']
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
            pass
    return result


def _breadth(day, universe, checked):
    universe = universe or public_market.listed_universe(day)
    codes = universe['codes']
    bundle = public_market.universe_quotes(day, codes)
    cal = dict(status='ok', date=checked.strftime('%Y%m%d'), session=day, lastCompletedSession=day,
               isOpen=checked.strftime('%Y%m%d') == day)
    result = summarize(codes, bundle['batches'], checked, cal)
    rows = [r for r in result['constituents'] if r.get('dataMode') == 'latest_close'
            and r['classification'] != 'missing' and r['asOf'][:10].replace('-', '') == day]
    counts = Counter(r['classification'] for r in rows)
    return dict(source=universe['source']+'、腾讯逐股收盘报价', date=day,
                total=len(codes), covered=len(rows), missing=len(codes)-len(rows),
                up=counts['up'], down=counts['down'], flat=counts['flat'], no_trade=counts['noTrade'],
                first=min((r['asOf'] for r in rows), default=None),
                last=max((r['asOf'] for r in rows), default=None))


def _pool(kind, day):
    params = dict(ut='7eea3edcaed734bea9cbfc24409ed989', dpt='wz.ztzt',
                  Pageindex=0, pagesize=1000, sort='zdp:asc' if kind == 'DT' else 'fbt:asc', date=day)
    payload = _get('https://push2ex.eastmoney.com/getTopic'+kind+'Pool', params)
    data = payload['data']
    if (payload['rc'] != 0 or str(data['qdate']) != day or type(data['tc']) is not int
            or data['tc'] != len(data['pool'])):
        raise ValueError('pool_date_or_truncation')
    rows = data['pool']
    codes = [str(r['c']) for r in rows]
    if len(set(codes)) != len(codes) or any(not re.fullmatch(r'\d{6}', c) for c in codes):
        raise ValueError('pool_identity')
    result = dict(source='东方财富专题池', date=day, count=len(rows), precision='qdate')
    if kind == 'ZT':
        sectors = Counter(row['hybk'] for row in rows if row.get('hybk'))
        result['sectors'] = sectors.most_common(3)
        ranked = sorted([r for r in rows if type(r.get('lbc')) is int and r['lbc']>0],
                        key=lambda r: (-r['lbc'], r['c']))
        if ranked:
            result['height'] = ranked[0]['lbc']
            result['leaders'] = [r['n'] for r in ranked if r['lbc'] == result['height']][:3]
    return result


def _sectors(day, checked):
    rows, meta = fetch_industry(timeout=3)
    stamps = [clock(r['行情时间']) for r in rows]
    if (not rows or len(rows) != meta['total_rows'] or
            any(s.strftime('%Y%m%d') != day or s.hour < 15 or s > checked for s in stamps)):
        raise ValueError('industry_not_dated_close')
    by_net = sorted(rows, key=lambda r: r['净额(亿)'], reverse=True)
    return dict(source='东财行业资金 f124', date=day, count=len(rows),
                up=sum(r['涨跌幅'] > 0 for r in rows), down=sum(r['涨跌幅'] < 0 for r in rows),
                first=stamps and min(stamps).isoformat(),
                top=[(r['行业'], r['净额(亿)']) for r in by_net[:2]],
                bottom=(by_net[-1]['行业'], by_net[-1]['净额(亿)']))


def _sector_day(name, day):
    data = _get('https://searchapi.eastmoney.com/api/suggest/get', {
        'input':name, 'type':14, 'count':50
    })['QuotationCodeTable']['Data']
    # The topic pool shortens this industry name; require its complete board identity.
    full_name = {'汽车零部':'汽车零部件'}.get(name, name)
    codes = {r['Code'] for r in data if r['Name'] == full_name and r.get('Classify')=='BK'
             and r.get('MktNum')=='90' and re.fullmatch(r'BK\d{4,6}', r['Code'])}
    if len(codes)!=1:
        raise ValueError('sector_identity')
    code = codes.pop()
    d = _get('https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get', dict(
        secid='90.'+code, klt=101, lmt=10, fields1='f1,f2,f3', fields2='f51,f52,f53,f54,f55,f56'))['data']
    if d['code']!=code or d['market']!=90 or d['name']!=full_name:
        raise ValueError('flow_identity')
    matched = [row.split(',') for row in d['klines'] if row.split(',',1)[0].replace('-','')==day]
    if len(matched)!=1:
        raise ValueError('flow_session')
    _, net, _, _, large, extra = matched[0]
    net = _numeric(net)
    if abs(net-_numeric(large)-_numeric(extra)) > max(2,abs(net)*1e-6):
        raise ValueError('flow_buckets')
    return dict(name=full_name, code=code, net_yi=net/1e8, date=day, source='东财板块资金日K')


def _collect(db, day):
    row = db.execute('SELECT value FROM cache WHERE key=?', ('listed-v2:'+day,)).fetchone()
    universe = json.loads(row[0]) if row else None
    checked = datetime.now(TZ)
    sources = {code: ('东财日K、腾讯分时', _index, (code, day)) for code in INDICES}
    sources.update({k: ('东财'+label+'专题池', _pool, (k, day)) for k,label in POOLS.items()})
    sources['breadth'] = ('新浪/东财名单、腾讯报价', _breadth, (day, universe, checked))
    sources['sectors'] = ('东财全行业资金榜', _sectors, (day, checked))
    parts = {}
    with ThreadPoolExecutor(max_workers=8) as workers:
        futures = {k: workers.submit(loader, *args) for k, (_,loader,args) in sources.items()}
        for k, future in futures.items():
            try:
                parts[k] = future.result()
            except (requests.RequestException, RuntimeError, ValueError, TypeError, KeyError, OSError, IndexError) as e:
                parts[k] = {'error': type(e).__name__, 'source': sources[k][0]}
        if 'error' in parts['sectors']:
            sample = {}
            names = [n for n,_ in parts['ZT'].get('sectors', [])]
            sampled = {n:workers.submit(_sector_day,n,day) for n in names}
            for n, future in sampled.items():
                try:
                    sample[n] = future.result()
                except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
                    sample[n] = {'error':'日期或行业未核实'}
            parts['sectors']['sample'] = sample
    return parts


def _event_record(day, kind, body, expected_code):
    """Read quote time from the generated header, never from expiry or reason text."""
    lines = (body or '').splitlines()
    header = lines[0] if lines else ''
    codes = re.findall(r'(?<![A-Za-z0-9])((?:6\d{5}\.SH|[03]\d{5}\.SZ|[489]\d{5}\.BJ))(?![A-Za-z0-9])', header)
    if len(codes) != 1 or (expected_code and codes[0] != expected_code):
        raise ValueError('股票代码不符')
    if kind=='discovery' and len(lines)>1 and header.endswith('新增接力观察'):
        header = lines[1]
    iso = re.search(r'(?<!\d)\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?(?![\d:.+-])',header)
    dated = re.search(r'(?<![\d-])(\d{2}-\d{2} \d{2}:\d{2}:\d{2}) 北京', header)
    if iso:
        stamp = clock(iso[0])
    elif dated:
        stamp = clock(day[:4]+'-'+dated[1])
    elif kind=='auction':
        hm = re.search(r'｜(\d{2}:\d{2}:\d{2}) 北京$', header)
        if not hm or not '09:15:00' <= hm[1] < '09:30:00':
            raise ValueError('竞价时间不符')
        stamp = clock(f'{day[:4]}-{day[4:6]}-{day[6:]}T'+hm[1])
    else:
        raise ValueError('缺报价时间')
    if stamp.strftime('%Y%m%d') != day:
        raise ValueError('报价错日')
    return {'kind':kind, 'code':codes[0], 'time':stamp.strftime('%H:%M'), 'as_of':stamp.isoformat()}


def _journal(db, day):
    cards, active, latest, errors, slots = {}, {}, {}, Counter(), []
    for slot, raw in db.execute('SELECT slot,details FROM rounds WHERE slot LIKE ? ORDER BY rowid', (day+'%',)):
        if not (slot == day+'PRE' or re.fullmatch(day+r'\d{4}', slot)):
            continue
        receipt = json.loads(raw)
        slots.append(slot)
        if 'cards' in receipt:
            active = {}
        for c in receipt.get('cards', []):
            if c.get('day','').replace('-', '') == day and c.get('id'):
                active[c['code']] = c['id']
                cards[c['id']] = {k:c.get(k) for k in ('id','code','name','low','high','invalidate','from')}
        for code, q in receipt.get('observations', {}).items():
            stamp = clock(q['stamp'])
            cid = active.get(code)
            if not cid or stamp.strftime('%Y%m%d') != day:
                continue
            frozen = cards[cid].get('from')
            if (not frozen or stamp >= clock(frozen)) and (cid not in latest or stamp > clock(latest[cid]['stamp'])):
                latest[cid] = q
        errors.update(receipt.get('errors', []))
    events = {}
    for cid, kind, body in db.execute('SELECT card,kind,body FROM events WHERE day=? ORDER BY rowid', (day,)):
        if kind in KINDS:
            code = cards.get(cid, {}).get('code')
            if not code and '-holding-' in cid:
                code = cid.split('-holding-',1)[0]
            try:
                event = _event_record(day,kind,body,code)
            except ValueError:
                errors['事件代码或报价时间未通过核验'] += 1
                continue
            events.setdefault(cid, []).append(event)
    for cid, card in cards.items():
        card['events'] = events.get(cid, [])
        card['last'] = latest.get(cid)
    return list(cards.values()), events, slots, dict(errors)


def _market_lines(parts):
    lines = []
    b = parts['breadth']
    if b.get('covered'):
        sample = '' if b['covered']==b['total'] else '已核样本'
        lines.append(f"沪深京全A名单 {b['covered']}/{b['total']}。{sample}涨 {b['up']}、跌 {b['down']}、平 {b['flat']}、无成交 {b['no_trade']}，缺 {b['missing']}。")
    else:
        lines.append('沪深京全A收盘广度待核（新浪/东财名单、腾讯报价）。')
    indices = [f"{name} {parts[k]['close']:.2f}（{parts[k]['change']:+.2f}%）" if 'close' in parts[k]
               else name+'待核' for k, name in INDICES.items()]
    lines.append('，'.join(indices)+'。')
    sh, sz = parts['sh000001'], parts['sz399001']
    if 'amount' in sh and 'amount' in sz:
        lines.append(f"沪深两市成交 {(sh['amount']+sz['amount'])/1e8:,.0f} 亿元。")
    else:
        lines.append('沪深成交额待核。')
    path = sh.get('path', {})
    lines.append('上证分时（北京时间） '+ ' → '.join(f'{hm[:2]}:{hm[2:]} {px:.2f}' for hm,px in path.items()) if path else '上证盘中路径待核。')
    pools = [label+' '+str(parts[k]['count']) if 'count' in parts[k] else label+'待核' for k,label in POOLS.items()]
    zt, zb = parts['ZT'], parts['ZB']
    rate = ''
    if 'count' in zt and 'count' in zb and zt['count']+zb['count']:
        rate = f"，炸板率 {100*zb['count']/(zt['count']+zb['count']):.1f}%"
    lines.append('东财专题池（交易日口径） '+ '、'.join(pools)+rate+'。')
    if zt.get('leaders'):
        lines.append(f"最高 {zt['height']} 板 {'、'.join(zt['leaders'])}。")
    s = parts['sectors']
    if 'count' in s:
        top = '、'.join(f'{n} {v:+.1f}' for n,v in s['top'])
        worst, net = s['bottom']
        lines.append(f"东财 {s['count']} 行业，涨 {s['up']}、跌 {s['down']}。主力净额前二 {top}，末位 {worst} {net:+.1f} 亿元。")
    else:
        label = '、'.join(f'{n} {v}只' for n,v in zt.get('sectors', []))
        lines.append('东财全行业广度、资金排名待核。'+('涨停池内最多 '+label+'。' if label else '涨停行业分布也待核。'))
        sample = s.get('sample', {})
        if sample:
            money = '、'.join(f"{n} {row['net_yi']:+.1f}" if 'net_yi' in row else n+'待核' for n,row in sample.items())
            lines.append('上述行业主力净额（亿元） '+money+'。')
    if (b.get('covered') and b['covered']==b['total'] and
            all('change' in parts[k] for k in INDICES)):
        up, down = b['up'], b['down']
        index_up = sum(parts[k]['change']>0 for k in INDICES)
        index_down = sum(parts[k]['change']<0 for k in INDICES)
        if up > down and index_up >= 2:
            posture = '多数个股上涨，指数与广度同向偏强'
        elif down > up and index_down >= 2:
            posture = '多数个股下跌，指数与广度同向偏弱'
        else:
            posture = '指数与个股表现分化'
        lines.insert(0, '盘面 '+posture+'。')
    else:
        lines.insert(0, '盘面方向待核，指数与完整广度需同时到齐。')
    return lines


def _price(value):
    return '待核' if value is None else f'{value:.2f}'


def render(db, day, t, counts):
    """Return the mobile text and JSON-serializable SQLite receipt, without sending."""
    session = datetime.strptime(day,'%Y%m%d').replace(hour=15,tzinfo=TZ)
    if clock(t.isoformat()) < session or datetime.now(TZ) < session:
        raise ValueError('session_has_not_closed')
    parts = _collect(db, day)
    cards, events, slots, errors = _journal(db, day)
    lines = [session.strftime('%m月%d日 A股收盘复盘'), *_market_lines(parts)]
    if cards:
        lines.append(f'逐卡回看（{len(cards)} 张）')
    else:
        lines.append('本机没有留存当日观察卡，触价与失效无法回放。')
    for c in cards:
        steps = ' → '.join((e['time']+' ' if e['time'] else '')+KINDS[e['kind']] for e in c['events'])
        q = c['last']
        last = f"最近报价 {clock(q['stamp']):%H:%M:%S} {q['price']:.2f}" if q else '无当日报价回执'
        invalid = any(e['kind']=='invalid' for e in c['events'])
        next_check = '旧卡作废，次日先建新结构。' if invalid else '次日重新核价，首个五分钟核承接。'
        lines.append(f"{c['name']} {c['code']} 原区 {_price(c['low'])}–{_price(c['high'])}，失效参考 {_price(c['invalidate'])}。{steps or '未记触发或失效'}。{last}。{next_check}")
    intraday_slots = [s for s in slots if s[-4:].isdigit() and int(s[-2:]) % 5 == 0
                     and ('0930' <= s[-4:] <= '1130' or '1300' <= s[-4:] <= '1500')]
    recorded = len(intraday_slots)
    extra = '、'.join(f'{KINDS[k]} {counts[k]}' for k in ('discovery','auction','sell','risk') if counts.get(k))
    lines.append(f'本机盘中采样 {recorded}/50 轮'+('，'+extra if extra else '')+'。未接入成交回报，收益及胜率不计。')
    missing = '、'.join(p['source'] for p in parts.values() if 'error' in p)
    lines.append('覆盖回执 '+('缺 '+missing if missing else '各项行情源均有返回')+'。'+(f'盘中另有 {sum(errors.values())} 项异常记录。' if errors else ''))
    lines.append('下个交易日先核竞价和首个五分钟承接。已失效的原卡须重新定价，广度与板块均转弱时暂停新增。')
    lines.append('本轮优化：保留收盘时间、实际采样和事前原卡；下次核对漏采轮次与未确认触价。')
    return '\n'.join(lines), dict(day=day, as_of=t.isoformat(), fetched_at=datetime.now(TZ).isoformat(),
                                  market=parts, cards=cards, events=events, rounds=len(slots),
                                  intraday_rounds=recorded, slots=slots, errors=errors, counts=dict(counts))
