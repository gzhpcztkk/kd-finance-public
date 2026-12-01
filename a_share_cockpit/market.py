"""Read-only, bounded market collection with an in-memory single-flight cache."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import sys
import threading
import time

from .market_time import SHANGHAI, calendar_from_rows, classify_time, local_now, parse_time, apply_time_evidence
from .intraday import apply_intraday_layers

ROOT = Path(__file__).resolve().parents[1]
QUOTES = {'sh000001':('上证指数','index'), 'sz399001':('深证成指','index'),
          'sz399006':('创业板指','index'), 'sh603919':('金徽酒','stock'),
          'sh600584':('长电科技','stock'), 'sh603186':('华正新材','stock')}
LABELS = {'quotes':'指数与关注股', 'breadth':'市场广度', 'industry':'行业资金流',
          'limit_up':'涨停池', 'limit_down':'跌停池', 'failed_board':'炸板池'}
SOURCES = {'quotes':'Tencent qt.gtimg.cn', 'breadth':'Eastmoney all-A / Tencent auction-universe fallback',
           'industry':'Tonghuashun industry flow', 'limit_up':'Eastmoney ZT pool',
           'limit_down':'Eastmoney DT pool', 'failed_board':'Eastmoney ZB pool'}


def component(key, now, source=None, expected=None, error=None):
    return {'id':key, 'label':LABELS[key], 'source':source or SOURCES[key],
            'status':'unavailable', 'checkedAt':now.isoformat(), 'fetchedAt':None,
            'asOf':None, 'dataMode':'unavailable', 'stale':None,
            'coverage':{'expected':expected,'received':None,'complete':False},
            'note':'尚无可验证数据。', 'error':error, 'rows':[], 'attempts':[]}


def finite(value, positive=False):
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) and (not positive or result > 0) else None


def parse_quotes(raw, now, calendar):
    result = component('quotes', now, expected=len(QUOTES))
    rows = {}
    for code, content in re.findall(r'v_((?:sh|sz)\d{6})="([^"\r\n]*)";', raw):
        fields = content.split('~')
        if code not in QUOTES or len(fields) <= 32 or fields[2] != code[2:]:
            continue
        price, previous = finite(fields[3], True), finite(fields[4], True)
        if price is None or previous is None:
            continue
        change = finite((price / previous - 1) * 100)
        if change is None:
            continue
        mode, stale, asof = classify_time(fields[30], now, calendar)
        # Code identity and names are fixed locally; never echo arbitrary provider text.
        rows[code] = {'code':code, 'name':QUOTES[code][0], 'kind':QUOTES[code][1],
                      'price':price,'previousClose':previous,
                      'changePct':round(change, 4),
                      'asOf':asof,'fetchedAt':now.isoformat(),'dataMode':mode,'stale':stale}
    result['rows'] = [rows[code] for code in QUOTES if code in rows]
    if rows:
        result.update(status='ok' if len(rows)==len(QUOTES) else 'partial', fetchedAt=now.isoformat(),
                      note='腾讯原始字段 30 为行情时间；接口获取时间单独显示。')
        result['coverage'].update(received=len(rows),complete=len(rows)==len(QUOTES))
        aggregate_quote_time(result)
    else:
        result['error'] = 'INVALID_QUOTES'
    return result


def aggregate_quote_time(result):
    rows = result['rows']
    modes = {row['dataMode'] for row in rows}
    result['dataMode'] = next(iter(modes)) if len(modes)==1 else 'snapshot_unverified'
    times = [row['asOf'] for row in rows if row.get('asOf')]
    result['asOf'] = min(times) if len(times)==len(rows) and times else None
    states = [row.get('stale') for row in rows]
    result['stale'] = True if True in states else (None if None in states else False)


def parse_pool(payload, key, day, now):
    result = component(key, now)
    data = payload.get('data') if isinstance(payload, dict) else None
    if (not isinstance(data, dict) or payload.get('rc') != 0 or str(data.get('qdate')) != day
            or type(data.get('tc')) is not int or data['tc'] < 0 or not isinstance(data.get('pool'), list)):
        result['error'] = 'INVALID_POOL'
        return result
    pool, total = data['pool'], data['tc']
    if any(not isinstance(row, dict) for row in pool) or len(pool) > total:
        result['error'] = 'INVALID_POOL'
        return result
    def event_time(value):
        # Eastmoney seal events are HHMMSS integers/strings, not snapshot time.
        if type(value) is int:
            value = str(value).zfill(6)
        if not isinstance(value, str) or not re.fullmatch(r'\d{6}', value):
            return None
        hour, minute, second = int(value[:2]), int(value[2:4]), int(value[4:])
        if not (0 <= minute < 60 and 0 <= second < 60 and
                (92500 <= int(value) <= 113000 or 130000 <= int(value) <= 150000)):
            return None
        return f'{hour:02}:{minute:02}:{second:02}'

    rows, seen = [], set()
    for row in pool[:300]:
        code = str(row.get('c', ''))
        if not re.fullmatch(r'\d{6}', code) or code in seen:
            continue
        seen.add(code)
        item = {'code':code,'name':str(row.get('n',''))[:30], 'changePct':finite(row.get('zdp'))}
        if key == 'limit_up':
            height, industry, broken = row.get('lbc'), row.get('hybk'), row.get('zbc')
            first_seal, last_seal = event_time(row.get('fbt')), event_time(row.get('lbt'))
            if first_seal is not None and last_seal is not None and first_seal > last_seal:
                first_seal = last_seal = None
            exchange_now = now.astimezone(SHANGHAI) if now.tzinfo is not None else now
            if day == exchange_now.strftime('%Y%m%d'):
                observed_clock = exchange_now.strftime('%H:%M:%S')
                if first_seal is not None and first_seal > observed_clock:
                    first_seal = None
                if last_seal is not None and last_seal > observed_clock:
                    last_seal = None
            item.update(height=height if type(height) is int and 1 <= height <= 100 else None,
                        industry=industry if isinstance(industry,str) and industry.strip() == industry and
                            re.fullmatch(r'[\w\u4e00-\u9fff ().（）&·-]{1,40}',industry) else None,
                        firstSeal=first_seal, lastSeal=last_seal,
                        brokenCount=broken if type(broken) is int and 0 <= broken <= 10000 else None)
        rows.append(item)
    complete = len(rows) == total
    result.update(status='ok' if complete else 'partial', fetchedAt=now.isoformat(), asOf=day,
                  dataMode='snapshot_unverified', total=total, rows=rows,
                  timeEvidence={'precision':'trading_day','field':'qdate','value':str(data['qdate']),'basis':'pool_date'},
                  coverage={'expected':total,'received':len(rows),'complete':complete},
                  note='池日期已核对；源端无可验证时分秒，不声称实时或收盘。')
    return result


def run_bounded(command, timeout, max_bytes=2_000_000):
    """Bound runtime/output and kill the entire process group, including curl."""
    process = None
    selector = selectors.DefaultSelector()
    output = bytearray()
    error = None
    try:
        process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   start_new_session=True, env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        selector.register(process.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + timeout
        while selector.get_map():
            remaining = deadline-time.monotonic()
            if remaining <= 0:
                error = 'SOURCE_TIMEOUT'
                break
            for key, _ in selector.select(min(remaining, 0.1)):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                else:
                    output.extend(chunk)
                    if len(output) > max_bytes:
                        error = 'RESPONSE_TOO_LARGE'
                        break
            if error:
                break
        if not error:
            process.wait(timeout=max(0.01, deadline-time.monotonic()))
            if process.returncode:
                error = 'SOURCE_FAILED'
    except subprocess.TimeoutExpired:
        error = 'SOURCE_TIMEOUT'
    except (OSError, ValueError):
        error = 'SOURCE_FAILED'
    finally:
        if process is not None:
            # Also removes any descendant that outlived a normally exited worker.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            if process.stdout:
                process.stdout.close()
        selector.close()
    if error:
        return {'error':error}
    try:
        value = json.loads(output)
        return value if isinstance(value, dict) else {'error':'INVALID_RESPONSE'}
    except (ValueError, UnicodeError):
        return {'error':'INVALID_RESPONSE'}


def worker(kind, now, day='', timeout=10):
    started = local_now()
    result = run_bounded([sys.executable,'-B','-m','a_share_cockpit.market_worker',kind,started.isoformat(),day], timeout)
    result.update(checkedAt=started.isoformat(),completedAt=local_now().isoformat())
    return result


def failed_component(key, now, payload, attempts=None):
    allowed = {'SOURCE_TIMEOUT','SOURCE_FAILED','RESPONSE_TOO_LARGE','INVALID_RESPONSE',
               'INVALID_QUOTES','INVALID_POOL','CALENDAR_UNAVAILABLE'}
    error = payload.get('error')
    result = component(key, now, error=error if error in allowed else 'SOURCE_FAILED')
    result['checkedAt'] = payload.get('checkedAt', now.isoformat())
    result['status'] = 'timeout' if error == 'SOURCE_TIMEOUT' else 'unavailable'
    result['attempts'] = attempts or []
    return result


def collect_market(now):
    """A single bounded batch. Threads coordinate isolated subprocesses only."""
    def breadth():
        cal = calendar_future.result()
        day = cal.get('session')
        primary={'error':'CALENDAR_UNAVAILABLE'}
        attempts=[]
        if day:
            from .breadth import summarize
            primary=worker('breadth_full',now,day,timeout=18)
            attempts=[{'source':'Tushare full SH/SZ/BJ listing + Tencent timestamps','status':'failed' if primary.get('error') else 'ok'}]
            if isinstance(primary.get('codes'),list) and isinstance(primary.get('batches'),list):
                result=summarize(primary['codes'],primary['batches'],parse_time(primary.get('fetchedAt')) or now,cal)
                if primary.get('listingSource'):
                    result['source'] = primary['listingSource'] + ' + Tencent field 30'
                    result['universeEvidence']['source'] = primary['listingSource']
                result['checkedAt']=primary.get('checkedAt',now.isoformat())
                result['attempts']=primary.get('attempts',attempts)
                return result
            secondary = worker('breadth_fallback', now, day, timeout=6)
            attempts.append({'source':'Tencent / auction-derived universe','status':'failed' if secondary.get('error') else 'ok'})
            if not secondary.get('error'):
                secondary['attempts'] = attempts
                return secondary
            primary = secondary
        return failed_component('breadth', now, primary, attempts)
    def industry_job():
        cal=calendar_future.result()
        attempts=[]
        # Publication may lag the close. Only the independently verified prior
        # completed session may be tried; both dated reads share the old 8s cap.
        deadline=time.monotonic()+8
        dates=[cal.get(key) for key in ('lastCompletedSession','previousCompletedSession')]
        for day in dict.fromkeys(day for day in dates if day):
            remaining=deadline-time.monotonic()
            if remaining <= 0:
                break
            dated=worker('industry_dated',now,day,timeout=min(4,remaining))
            attempts+=dated.get('attempts',[{'source':'Tushare moneyflow_ind_ths','status':'failed' if dated.get('error') else 'ok'}])
            if dated.get('id')=='industry' and not dated.get('error'):
                apply_time_evidence(dated,parse_time(dated.get('fetchedAt')) or now,cal)
                dated['attempts']=attempts
                return dated
        eastmoney = worker('industry_eastmoney', now, timeout=8)
        valid = eastmoney.get('id') == 'industry' and not eastmoney.get('error')
        attempts.append({'source':'Eastmoney clist', 'status':'ok' if valid else 'failed'})
        if valid:
            eastmoney['attempts'] = attempts
            return eastmoney
        fallback=worker('industry',now,timeout=10)
        fallback['attempts']=attempts+fallback.get('attempts',[{'source':'Tonghuashun undated HTML','status':'failed' if fallback.get('error') else 'ok'}])
        return fallback
    def calendar_job():
        payload = worker('calendar', now, timeout=7)
        calendar = calendar_from_rows(payload.get('rows', []), parse_time(payload.get('completedAt')) or now,
                                      exchange='SZSE' if payload.get('exchange') == 'SZSE' else 'SSE')
        calendar['checkedAt'] = payload.get('checkedAt',now.isoformat())
        error = payload.get('error')
        safe = error if error in ('SOURCE_TIMEOUT','SOURCE_FAILED','RESPONSE_TOO_LARGE','INVALID_RESPONSE') else None
        if error:
            calendar['error'] = safe or 'SOURCE_FAILED'
            calendar['status'] = 'timeout' if safe == 'SOURCE_TIMEOUT' else 'unavailable'
        else:
            calendar['error'] = None if calendar['status']=='ok' else 'INVALID_CALENDAR'
        if calendar['status']=='ok':
            calendar['fetchedAt'] = payload.get('fetchedAt',calendar['fetchedAt'])
        calendar['attempts'] = [{'source':calendar['source'],
                                 'status':'ok' if calendar['status']=='ok' else 'timeout' if calendar['status']=='timeout' else 'failed'}]
        if payload.get('exchange') == 'SZSE':
            calendar['attempts'].insert(0, {'source':'Tushare trade_cal / SSE', 'status':'failed'})
        return calendar
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix='market-source') as pool:
        calendar_future = pool.submit(calendar_job)
        quote_future = pool.submit(worker, 'quotes', now, timeout=9)
        industry_future = pool.submit(industry_job)
        breadth_future = pool.submit(breadth)
        cal = calendar_future.result()
        pool_futures = {key:pool.submit(worker,key,now,cal['session'],timeout=9)
                        for key in ('limit_up','limit_down','failed_board') if cal.get('session')}
        raw = quote_future.result()
        quotes = (parse_quotes(raw['raw'], parse_time(raw.get('fetchedAt')) or now, cal) if isinstance(raw.get('raw'), str)
                  else failed_component('quotes', now, raw))
        quotes['attempts'] = raw.get('attempts', [])
        quotes['checkedAt'] = raw.get('checkedAt',quotes['checkedAt'])
        industry = industry_future.result()
        if industry.get('error'):
            industry = failed_component('industry',now,industry,industry.get('attempts'))
        results = {'quotes':quotes,'breadth':breadth_future.result(),'industry':industry}
        for key in ('limit_up','limit_down','failed_board'):
            raw = pool_futures[key].result() if key in pool_futures else {'error':'CALENDAR_UNAVAILABLE'}
            results[key] = (parse_pool(raw['payload'],key,cal['session'],parse_time(raw.get('fetchedAt')) or now) if 'payload' in raw
                            else failed_component(key,now,raw))
            results[key]['attempts'] = raw.get('attempts',[])
            results[key]['checkedAt'] = raw.get('checkedAt',results[key]['checkedAt'])
            apply_time_evidence(results[key],parse_time(raw.get('fetchedAt')) or now,cal)
    return {'calendar':cal, 'components':[results[key] for key in LABELS]}


class MarketService:
    def __init__(self, collector=None, now=None, ttl=30):
        self.collector = collector or collect_market
        self.now = now or local_now
        self.ttl = max(30, ttl)
        self._lock = threading.Lock()
        self._cache = None
        self._checked = None
        self._last_good = {}

    def get(self, refresh=True):
        now = self.now()
        due = self._checked is None or (now-self._checked).total_seconds() >= self.ttl
        if refresh and due and self._lock.acquire(blocking=False):
            try:
                # Recheck after acquisition to avoid refresh races.
                if self._checked is None or (now-self._checked).total_seconds() >= self.ttl:
                    try:
                        data = deepcopy(self.collector(now))
                    except Exception:
                        data = {'calendar':calendar_from_rows([], now),
                                'components':[failed_component(key,now,{'error':'SOURCE_FAILED'}) for key in LABELS]}
                    for part in data['components']:
                        key = part['id']
                        if part.get('status') in ('ok','partial'):
                            self._last_good[key] = deepcopy(part)
                        elif key in self._last_good:
                            old = self._last_good[key]
                            for name in ('rows','source','fetchedAt','asOf','coverage','total','constituents','timeEvidence','universeEvidence'):
                                if name in old:
                                    part[name] = deepcopy(old[name])
                            part.update(dataMode='cached_stale',stale=True,
                                        note='本次源端失败；仅保留上次成功结果，非当前数据。')
                            for row in part['rows']+part.get('constituents',[]):
                                row.update(dataMode='cached_stale',stale=True)
                    self._cache, self._checked = data, now
                    return self._serve(self.now(), False)
            finally:
                self._lock.release()
        return self._serve(now, True)

    def _serve(self, now, cached):
        if self._cache is None:
            data = {'calendar':calendar_from_rows([],now),
                    'components':[component(key,now) for key in LABELS]}
            checked, age, status = now, 0, 'loading'
        else:
            data = deepcopy(self._cache)
            checked = self._checked
            age = max(0, (now-checked).total_seconds())
            for part in data['components']:
                apply_time_evidence(part,now,data['calendar'])
                if part['id'] == 'quotes' and part.get('rows') and part['dataMode'] != 'cached_stale':
                    for row in part['rows']:
                        mode, stale, asof = classify_time(row.get('asOf'),now,data['calendar'])
                        row.update(dataMode=mode,stale=stale,asOf=asof)
                    aggregate_quote_time(part)
                elif age > self.ttl and part['dataMode'] != 'unavailable':
                    part.update(dataMode='cached_stale',stale=True)
                elif part['id']=='breadth' and part.get('dataMode') != 'cached_stale':
                    if part.get('dataMode') in ('live','latest_close','intraday_snapshot','auction_snapshot'):
                        mode,stale,_=classify_time(part.get('asOf'),now,data['calendar'])
                        part.update(dataMode=mode,stale=stale)
                    for row in part.get('constituents',[]):
                        mode,stale,_=classify_time(row.get('asOf'),now,data['calendar'])
                        row.update(dataMode=mode,stale=stale)
                if part['dataMode']=='cached_stale':
                    for row in part.get('rows',[])+part.get('constituents',[]):
                        row.update(dataMode='cached_stale',stale=True)
            statuses = [part['status'] for part in data['components']]
            verified = all(part['dataMode'] in ('live','latest_close','daily_close') for part in data['components'])
            status = ('ok' if statuses and all(s=='ok' for s in statuses) and verified and data['calendar'].get('status')=='ok'
                      else 'degraded' if any(s in ('ok','partial') for s in statuses) else 'unavailable')
        apply_intraday_layers(data, now)
        return {'readOnly':True, 'checkedAt':checked.isoformat(), 'servedAt':now.isoformat(),
                'cacheAgeSeconds':round(age,3), 'cached':cached, 'status':status, **data}
