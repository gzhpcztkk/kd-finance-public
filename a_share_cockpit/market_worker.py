"""Isolated source worker: stdout contains sanitized JSON only; no cache writes."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
import io
import json
import re
import subprocess
import sys
from urllib.parse import urlencode

from .market import QUOTES, component, finite, parse_quotes
from .market_time import local_now


def curl(url, timeout=3, validate=None):
    attempts = []
    for route in ('direct', 'inherited_proxy'):
        command = ['curl','-sS','--fail','--compressed','--connect-timeout','2',
                   '--max-time',str(timeout),'--max-filesize','1500000']
        if route == 'direct':
            command += ['--noproxy','*']
        try:
            response = subprocess.run(command+[url],capture_output=True,timeout=timeout+0.5,check=True)
            if validate is not None and not validate(response.stdout):
                attempts.append({'source':route,'status':'invalid'})
                continue
            attempts.append({'source':route,'status':'ok'})
            return response.stdout, attempts
        except (subprocess.SubprocessError, OSError):
            attempts.append({'source':route,'status':'failed'})
    return None, attempts


def valid_quotes(raw):
    text = raw.decode('gb18030',errors='replace')
    return bool(parse_quotes(text,local_now(),{})['rows'])


def valid_pool(raw, day):
    try:
        payload = json.loads(raw)
        data = payload.get('data')
        return (payload.get('rc') == 0 and isinstance(data,dict) and str(data.get('qdate'))==day
                and type(data.get('tc')) is int and data['tc']>=0 and isinstance(data.get('pool'),list))
    except (ValueError, AttributeError):
        return False


def execute(kind, now, day):
    if kind == 'industry_members':
        from .industry_members import fetch_members
        return fetch_members(now,day)
    if kind == 'breadth_full':
        from .breadth import fetch_full_breadth
        return fetch_full_breadth(now,day)
    if kind == 'industry_dated':
        from .dated_sources import fetch_dated_industry
        return fetch_dated_industry(now,day)
    if kind == 'calendar':
        from data_sources.tushare_client import query_via_curl, rows_from_payload
        try:
            payload = query_via_curl('trade_cal', {'exchange':'SSE', 'start_date':(now-timedelta(days=35)).strftime('%Y%m%d'),
                                                   'end_date':now.strftime('%Y%m%d')},
                                     'exchange,cal_date,is_open,pretrade_date', attempts=1, timeout=2)
            rows = rows_from_payload(payload)
            from .market_time import calendar_from_rows
            if calendar_from_rows(rows, now)['status'] == 'ok':
                return {'rows':rows, 'fetchedAt':local_now().isoformat()}
        except (RuntimeError, ValueError, TypeError, KeyError):
            pass
        import requests
        from data_sources.dated_industry import szse_calendar_rows
        with requests.Session() as session:
            session.trust_env = False
            rows = szse_calendar_rows(session, now, timeout=1.5)
        return {'exchange':'SZSE', 'rows':rows, 'fetchedAt':local_now().isoformat()}
    if kind == 'quotes':
        raw, attempts = curl('https://qt.gtimg.cn/q='+','.join(QUOTES),validate=valid_quotes)
        return {'raw':raw.decode('gb18030',errors='replace'),'fetchedAt':local_now().isoformat(),'attempts':attempts} if raw else {'error':'SOURCE_FAILED','attempts':attempts}
    if kind in ('limit_up','limit_down','failed_board'):
        from data_sources.limit_pool_client import BASE_URLS, DEFAULT_SORT
        if not re.fullmatch(r'\d{8}',day):
            return {'error':'CALENDAR_UNAVAILABLE'}
        pool_type = {'limit_up':'zt','limit_down':'dt','failed_board':'zb'}[kind]
        params = {'ut':'7eea3edcaed734bea9cbfc24409ed989','dpt':'wz.ztzt','Pageindex':'0',
                  'pagesize':'300','sort':DEFAULT_SORT[pool_type],'date':day}
        raw, attempts = curl(BASE_URLS[pool_type]+'?'+urlencode(params),validate=lambda raw:valid_pool(raw,day))
        return {'payload':json.loads(raw),'fetchedAt':local_now().isoformat(),'attempts':attempts} if raw else {'error':'SOURCE_FAILED','attempts':attempts}
    if kind == 'industry_eastmoney':
        from data_sources.dated_industry import fetch_industry
        records, meta = fetch_industry(timeout=2)
        result = component('industry', now, meta['source'], expected=len(records))
        rows = [{'code':r['代码'], 'name':r['行业'], 'netYi':r['净额(亿)'],
                 'changePct':r['涨跌幅'], 'asOf':r['行情时间']} for r in records]
        result.update(status='ok', fetchedAt=meta['fetched_at'], asOf=meta['as_of'],
                      dataMode=meta['data_mode'], stale=meta['stale'], rows=rows,
                      classification=meta['classification'],
                      coverage={'expected':meta['total_rows'], 'received':len(rows), 'complete':True},
                      timeEvidence={'precision':'second', 'field':'f124', 'min':meta['as_of'],
                                    'max':max(row['asOf'] for row in rows)},
                      note='东财行业分类，主力净额单位亿元；逐行行情时间来自 f124。')
        return result
    if kind == 'industry':
        from data_sources.fund_flow_client import _fund_flow_table, THS_INDUSTRY_FUND_FLOW_PATH
        frame, _ = _fund_flow_table(THS_INDUSTRY_FUND_FLOW_PATH,'hyzjl',timeout=3)
        if frame.empty:
            return {'error':'INVALID_RESPONSE'}
        rows = []
        for record in frame.head(100).to_dict(orient='records'):
            name = record.get('行业',record.get('行业名称',record.get('名称')))
            if name is None:
                continue
            change = record.get('涨跌幅',record.get('涨跌幅(%)'))
            if isinstance(change,str):
                change = change.rstrip('%')
            net = record.get('净额(亿)')
            rows.append({'name':str(name)[:40],'changePct':finite(change),'netYi':finite(net)})
        if not rows:
            return {'error':'INVALID_RESPONSE'}
        now = local_now()
        result = component('industry',now,expected=len(frame))
        result.update(status='ok' if len(rows)==len(frame) else 'partial',fetchedAt=now.isoformat(),
                      dataMode='snapshot_unverified',rows=rows,
                      coverage={'expected':len(frame),'received':len(rows),'complete':len(rows)==len(frame)},
                      note='源表无可验证行情时间；不作实时排名或收盘断言。净额仅识别明确的亿元列。',
                      attempts=[{'source':'Tonghuashun HTTPS / HTTP compatibility','status':'ok'}])
        return result
    if kind in ('breadth','breadth_fallback'):
        if kind == 'breadth':
            from data_sources.eastmoney_breadth_client import fetch_a_share_breadth
            summary = fetch_a_share_breadth(timeout=1,retries=0).to_dict()
            source, note = 'Eastmoney all-A quote list', '全 A 分页报价统计；源行无时间戳，不声称实时。'
        else:
            from data_sources.realtime_breadth_client import fetch_a_share_breadth_tencent
            summary = fetch_a_share_breadth_tencent(trade_date=day).to_dict()
            source, note = 'Tencent / Tushare auction-derived universe', '仅竞价可交易股票宇宙，不等于全 A；腾讯报价解析无源时间，非竞价行情亦非已验证实时。'
        total, covered = summary.get('total'),summary.get('covered')
        if type(total) is not int or type(covered) is not int or total<=0 or not 0<covered<=total:
            return {'error':'INVALID_RESPONSE'}
        counts = {key:summary.get(key) for key in ('up','down','flat')}
        if any(type(value) is not int or value<0 for value in counts.values()) or sum(counts.values())!=covered:
            return {'error':'INVALID_RESPONSE'}
        complete = bool(summary.get('coverage_complete')) and covered==total
        now = local_now()
        result = component('breadth',now,source,expected=total)
        result.update(status='ok' if complete else 'partial',fetchedAt=now.isoformat(),
                      dataMode='snapshot_unverified',note=note,
                      coverage={'expected':total,'received':covered,'complete':complete},
                      rows=[{**counts,'total':total,'covered':covered,'scope':'all_A' if kind=='breadth' else 'auction_universe'}])
        return result
    return {'error':'INVALID_RESPONSE'}


def main():
    try:
        now = datetime.fromisoformat(sys.argv[2])
        # Do not forward incidental library output or exception text (credentials/URLs).
        with redirect_stdout(io.StringIO()):
            result = execute(sys.argv[1],now,sys.argv[3] if len(sys.argv)>3 else '')
        serialized = json.dumps(result,ensure_ascii=False,allow_nan=False)
    except Exception:
        serialized = '{"error":"SOURCE_FAILED"}'
    print(serialized)


if __name__ == '__main__':
    main()
