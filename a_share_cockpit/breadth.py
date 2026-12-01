"""Full listed A-share universe, source-timestamped quotes; no persistent cache."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
import re

from .market import component, finite
from .market_time import classify_time, local_now


def validated_listing(payload, exchange):
    """Retain provider completeness signals until the envelope is validated."""
    data=payload.get('data') if isinstance(payload,dict) else None
    if not isinstance(data,dict) or type(payload.get('code')) is not int or payload['code']!=0:
        raise ValueError('INVALID_UNIVERSE')
    fields,items=data.get('fields'),data.get('items')
    if (not isinstance(fields,list) or not all(isinstance(f,str) for f in fields)
            or len(fields)!=len(set(fields)) or not {'ts_code','list_date'}.issubset(fields)
            or not isinstance(items,list) or not 0<len(items)<6000):
        raise ValueError('INVALID_UNIVERSE')
    for obj in (payload,data):
        if obj.get('has_more') or ('total' in obj and (type(obj['total']) is not int or obj['total']!=len(items))):
            raise ValueError('TRUNCATED_UNIVERSE')
    if any(not isinstance(row,list) or len(row)!=len(fields) for row in items):
        raise ValueError('INVALID_UNIVERSE')
    rows=[dict(zip(fields,row)) for row in items]
    suffix={'SSE':'.SH','SZSE':'.SZ','BSE':'.BJ'}[exchange]
    if any(not str(r.get('ts_code','')).endswith(suffix) for r in rows):
        raise ValueError('INVALID_UNIVERSE')
    return rows


def listed_codes(rows, day):
    """Validate listed A-share identities; never silently substitute auction members."""
    datetime.strptime(day, '%Y%m%d')
    codes = []
    seen = set()
    for row in rows:
        code, listing = row.get('ts_code'), row.get('list_date')
        if not isinstance(code, str) or not re.fullmatch(r'(?:6\d{5}\.SH|[03]\d{5}\.SZ|[489]\d{5}\.BJ)', code):
            raise ValueError('INVALID_UNIVERSE')
        datetime.strptime(str(listing), '%Y%m%d')
        if code in seen:
            raise ValueError('DUPLICATE_UNIVERSE')
        seen.add(code)
        if listing <= day:
            symbol, exchange = code.split('.')
            codes.append(exchange.lower()+symbol)
    if not codes:
        raise ValueError('EMPTY_UNIVERSE')
    return codes


def summarize(codes, batches, now, calendar):
    expected = set(codes)
    if len(expected) != len(codes) or not expected:
        raise ValueError('INVALID_UNIVERSE')
    result = component('breadth', now, 'Tushare stock_basic (SH/SZ/BJ) + Tencent field 30', expected=len(codes))
    target = calendar.get('session')
    if calendar.get('isOpen') and now.time() < time(9,15):
        target = calendar.get('lastCompletedSession')
    parsed, duplicates = {}, set()
    for raw in batches:
        for code, body in re.findall(r'v_((?:sh|sz|bj)\d{6})="([^"\r\n]*)";',raw):
            if code not in expected:
                continue
            if code in parsed:
                duplicates.add(code)
                continue
            fields = body.split('~')
            if len(fields)<=30 or fields[2]!=code[2:]:
                continue
            price, previous, volume = finite(fields[3],True),finite(fields[4],True),finite(fields[6])
            mode, stale, stamp = classify_time(fields[30],now,calendar)
            reason = None
            if price is None or previous is None or volume is None or volume<0:
                reason='INVALID_VALUES'
            elif not stamp or stamp[:10].replace('-','')!=target or mode in ('historical','snapshot_unverified'):
                reason='SOURCE_TIME_UNVERIFIED'
            classification = ('noTrade' if volume==0 else 'up' if price>previous else 'down' if price<previous else 'flat') if not reason else 'missing'
            parsed[code]={'code':code,'price':price,'previousClose':previous,'volumeLots':volume,
                          'asOf':stamp,'classification':classification,'reason':reason,'dataMode':mode,'stale':stale}
    for code in duplicates:
        parsed[code].update(classification='missing',reason='DUPLICATE_QUOTE')
    constituents = [parsed.get(code,{'code':code,'classification':'missing','asOf':None,'reason':'MISSING_QUOTE'}) for code in codes]
    counts = Counter(row['classification'] for row in constituents)
    received = len(codes)-counts['missing']
    complete = received==len(codes)
    valid = [r for r in constituents if r['classification']!='missing']
    stamps = [r['asOf'] for r in valid]
    modes = {r['dataMode'] for r in valid}
    mode = next(iter(modes)) if complete and len(modes)==1 else 'snapshot_unverified'
    result.update(status='ok' if complete else 'partial' if received else 'unavailable',
                  fetchedAt=now.isoformat(),asOf=min(stamps) if complete and stamps else None,
                  dataMode=mode,stale=any(r.get('stale') is True for r in valid) if valid else None,
                  coverage={'expected':len(codes),'received':received,'complete':complete},
                  rows=[{**{k:counts[k] for k in ('up','down','flat','noTrade','missing')},'total':len(codes),'covered':received,'scope':'all_A_listed'}],
                  constituents=constituents,
                  timeEvidence={'precision':'second','field':'Tencent[30]','min':min(stamps) if stamps else None,'max':max(stamps) if stamps else None,'verifiedRows':received},
                  universeEvidence={'source':'Tushare stock_basic list_status=L','exchanges':['SH','SZ','BJ'],'members':len(codes),'listingCutoff':target},
                  note='沪深京上市A股名单逐只核对；涨/跌/平+无成交+缺失=名单总数。无成交单列，不推断停牌、不混入平盘；非同秒原子快照。')
    return result


def eastmoney_listed_codes(day):
    from data_sources.eastmoney_breadth_client import PAGE_SIZE, _fetch_page

    def page(number):
        return _fetch_page(number, timeout=2, retries=0)['data']

    first = page(1)
    total = first['total']
    if type(total) is not int or not 0 < total <= 12000:
        raise ValueError('INVALID_UNIVERSE')
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = [first, *pool.map(page, range(2, (total + PAGE_SIZE - 1) // PAGE_SIZE + 1))]
    rows, seen = [], set()
    for number, data in enumerate(pages):
        batch = data['diff']
        if data['total'] != total or len(batch) != min(PAGE_SIZE, total - number * PAGE_SIZE):
            raise ValueError('TRUNCATED_UNIVERSE')
        for item in batch:
            code = item['f12']
            if code in seen:
                raise ValueError('DUPLICATE_UNIVERSE')
            seen.add(code)
            if item['f26'] in (0, '-') and item['f5'] in (0, '-') and item['f2'] in (0, '-'):
                continue
            if item['f13'] == 1:
                exchange = 'SH'
            elif item['f13'] == 0:
                exchange = 'SZ' if code.startswith(('0','3')) else 'BJ'
            else:
                raise ValueError('INVALID_UNIVERSE')
            rows.append({'ts_code':f'{code}.{exchange}', 'list_date':str(item['f26'])})
    return listed_codes(rows, day)


def fetch_full_breadth(now, day):
    """Network reads execute inside the parent's hard-deadline worker process."""
    from data_sources.tushare_client import query_via_curl
    from .market_worker import curl
    # Read each exchange separately: do not rely on a single future-growing page.
    source = 'Tushare stock_basic / SSE,SZSE,BSE'
    attempts = []
    try:
        universe = []
        for exchange in ('SSE','SZSE','BSE'):
            payload = query_via_curl('stock_basic', {'exchange':exchange, 'list_status':'L'},
                                     'ts_code,list_date', attempts=1, timeout=2)
            universe.extend(validated_listing(payload, exchange))
        codes = listed_codes(universe, day)
    except (ValueError, TypeError, KeyError, RuntimeError):
        attempts.append({'source':source, 'status':'failed'})
        source = 'Eastmoney A-share clist / listing date f26'
        codes = eastmoney_listed_codes(day)
    batches=[codes[i:i+250] for i in range(0,len(codes),250)]
    def fetch_batch(batch):
        raw, attempts = curl('https://qt.gtimg.cn/q='+','.join(batch),timeout=3,
                             validate=lambda b:bool(re.search(rb'v_(?:sh|sz|bj)\d{6}="[^"\r\n]*~',b)))
        # Keep only consumed upstream fields before crossing the worker boundary.
        # This bounds output without dropping a single constituent or timestamp.
        compact=[]
        if raw:
            for code,body in re.findall(r'v_((?:sh|sz|bj)\d{6})="([^"\r\n]*)";',raw.decode('gb18030',errors='replace')):
                fields=body.split('~')
                if len(fields)>30:
                    kept=['']*31
                    for i in (2,3,4,6,30): kept[i]=fields[i]
                    compact.append('v_'+code+'="'+'~'.join(kept)+'";')
        return ''.join(compact), attempts
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(fetch_batch,batches))
    return {'codes':codes,'batches':[r[0] for r in results], 'fetchedAt':local_now().isoformat(),
            'batchCount':len(batches),'failedBatches':sum(not r[0] for r in results),
            'listingSource':source, 'attempts':attempts+[{'source':source,'status':'ok'},
                        {'source':'Tencent batched quotes','status':'partial' if any(not r[0] for r in results) else 'ok'}]}
