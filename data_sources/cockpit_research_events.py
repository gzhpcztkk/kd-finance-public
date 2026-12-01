"""Bounded official issuer filings, one directory + one capped page; no disk writes."""
from datetime import datetime, timedelta
import html
import json
import re
from typing import Any
from urllib.parse import urlsplit, unquote, urlencode

DIRECTORY = 'https://www.cninfo.com.cn/new/data/szse_stock.json'
QUERY = 'https://www.cninfo.com.cn/new/hisAnnouncement/query'
METHOD = 'cninfo-exact-issuer-30d-capped20-v1'


def safe_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 400 or re.search(r'[\x00-\x20\x7f\\]', value):
        raise ValueError('INVALID_OFFICIAL_URL')
    u = urlsplit(value)
    if (u.scheme != 'https' or u.username or u.password or u.port is not None or u.query or u.fragment or
            u.hostname not in ('www.cninfo.com.cn', 'static.cninfo.com.cn', 'www.sse.com.cn', 'www.szse.cn', 'www.bse.cn') or
            any(p in ('.', '..') for p in unquote(u.path).split('/')) or '%' in unquote(u.path)):
        raise ValueError('INVALID_OFFICIAL_URL')
    if u.hostname == 'static.cninfo.com.cn' and not re.fullmatch(r'/finalpage/[A-Za-z0-9_./-]+\.[pP][dD][fF]', u.path):
        raise ValueError('INVALID_OFFICIAL_URL')
    return value


def request_json(url: str, form: dict[str, Any] | None, deadline: float) -> dict[str, Any]:
    from data_sources.cockpit_research import _remaining, DataError
    from data_sources.cockpit_research_transport import bounded_curl
    if url not in (DIRECTORY, QUERY):
        raise DataError('INVALID_REQUEST')
    seconds = _remaining(deadline)
    # No -L; redirect responses are rejected by the status marker before parsing.
    cmd = ['curl', '-q', '-sS', '--noproxy', '*', '--proto', '=https', '--compressed',
           '--connect-timeout', str(min(2, seconds)), '--max-time', str(seconds),
           '--max-redirs', '0', '-A', 'Mozilla/5.0', '-w', '\n%{http_code}',
           '-H', 'Content-Type: application/x-www-form-urlencoded']
    if form is not None: cmd.extend(['--data-binary', '@-'])
    cmd.append(url)
    raw = bounded_curl(cmd, '' if form is None else urlencode(form), timeout=seconds, max_response_bytes=2000000)
    body, _, status = raw.rpartition('\n')
    if status != '200': raise DataError('SOURCE_UNAVAILABLE')
    parsed = json.loads(body)
    if not isinstance(parsed, dict) or parsed.get('error'): raise DataError('INVALID_ENVELOPE')
    return parsed


def search_links(symbol: str) -> list[dict[str, str]]:
    if symbol.startswith('bj'):
        return [dict(publisher='BSE', label='北交所官方公告检索（导航，非公告记录）', url='https://www.bse.cn/disclosure/announcement.html')]
    return [dict(publisher='CNINFO', label='巨潮资讯官方公告检索（导航，非公告记录）', url='https://www.cninfo.com.cn/new/disclosure'),
            dict(publisher='SSE' if symbol.startswith('sh') else 'SZSE', label='交易所官方公告检索（导航，非公告记录）',
                 url='https://www.sse.com.cn/disclosure/listedinfo/announcement/' if symbol.startswith('sh') else 'https://www.szse.cn/disclosure/listed/notice/index.html')]


def parse_page(page: dict[str, Any], symbol: str, issuer: str, now: datetime) -> dict[str, Any]:
    from data_sources.cockpit_research import DataError, SHANGHAI
    count, rows = page.get('totalAnnouncement'), page.get('announcements')
    if type(count) is not int or count < 0: raise DataError('INVALID_ROWS')
    if rows is None and count == 0: rows = []
    if (not isinstance(rows, list) or len(rows) > 20 or len(rows) > count or (count and not rows) or
            ('hasMore' in page and type(page['hasMore']) is not bool)):
        raise DataError('PAGINATION_UNVERIFIED')
    complete = len(rows) == count and page.get('hasMore') is not True
    if len(rows) == count and page.get('hasMore') is True: raise DataError('PAGINATION_UNVERIFIED')
    if len(rows) < count and page.get('hasMore') is False: raise DataError('PAGINATION_UNVERIFIED')
    items, seen = [], set()
    for row in rows:
        if (not isinstance(row, dict) or row.get('secCode') != symbol[2:] or
                row.get('orgId') != issuer):
            raise DataError('WRONG_ISSUER')
        ident, stamp, path = row.get('announcementId'), row.get('announcementTime'), row.get('adjunctUrl')
        if (not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', ident) or
                type(stamp) not in (float, int) or not isinstance(path, str)):
            raise DataError('INVALID_ROWS')
        published = datetime.fromtimestamp(stamp / 1000, SHANGHAI)
        if not (now.date()-timedelta(days=30) <= published.date() <= now.date()) or published > now:
            raise DataError('OUT_OF_WINDOW')
        url = safe_url('https://static.cninfo.com.cn/' + path)
        if path.rsplit('/', 1)[-1].lower() != ident.lower() + '.pdf': raise DataError('INVALID_ROWS')
        raw_title = row.get('announcementTitle')
        if not isinstance(raw_title, str) or not raw_title or len(raw_title) > 2000: raise DataError('INVALID_ROWS')
        title = html.unescape(raw_title)
        title = re.sub(r'<[^>]*>', '', title)
        title = re.sub(r'[<>\x00-\x1f\x7f]', '', title).strip()[:300]
        if not title: raise DataError('INVALID_ROWS')
        if url in seen: continue
        seen.add(url)
        items.append(dict(id=ident, code=symbol, title=title, publisher='CNINFO',
                          publishedAt=published.isoformat(timespec='seconds'), eventAt=None,
                          url=url, kind='filing', verifiedIssuer=True))
    return dict(items=items, searchLinks=search_links(symbol),
                coverage=dict(start=(now.date()-timedelta(days=30)).isoformat(), end=now.date().isoformat(),
                              lookbackDays=30, reportedTotal=count, received=len(rows), complete=complete,
                              truncated=not complete, pagesFetched=1),
                sourceStatus='verified_empty_window' if complete and not items else 'complete' if complete else 'partial')


def run(symbol: str, now: datetime, deadline: float) -> dict[str, Any]:
    from data_sources.cockpit_research import DataError
    # This constrains the already documented directory/query scope, not an
    # instrument-kind classification. Context alone verifies stock membership.
    if not re.fullmatch(r'(?:sh6\d{5}|sz[03]\d{5})', symbol): raise DataError('UNSUPPORTED_MARKET')
    directory = request_json(DIRECTORY, None, deadline)
    stocks = directory.get('stockList')
    if not isinstance(stocks, list) or len(stocks) > 10000 or any(not isinstance(r, dict) for r in stocks):
        raise DataError('INVALID_IDENTITY')
    matches = [r for r in stocks if r.get('code') == symbol[2:]]
    if len(matches) != 1 or not isinstance(matches[0].get('orgId'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', matches[0]['orgId']):
        raise DataError('INVALID_IDENTITY')
    issuer = matches[0]['orgId']
    form = dict(pageNum=1, pageSize=20, tabName='fulltext', column='sse' if symbol.startswith('sh') else 'szse',
                stock=f'{symbol[2:]},{issuer}', searchkey='', secid='', plate='', category='', trade='',
                seDate=f'{(now.date()-timedelta(days=30)).isoformat()}~{now.date().isoformat()}',
                sortName='time', sortType='desc', isHLtitle='true')
    data = parse_page(request_json(QUERY, form, deadline), symbol, issuer, now)
    complete = data['coverage']['complete']
    p = dict(dataset='events', frequency='event', universeId=None, timestampPrecision='unknown', provider='CNINFO',
             channel='cninfo-filings', upstreamOrigin='CNINFO', methodologyVersion=METHOD, tradeDate=None, asOf=None,
             fetchedAt=now.isoformat(timespec='seconds'), dataMode='unverified', stale=True, unit='none', adjustment='none',
             expected=data['coverage']['reportedTotal'], received=data['coverage']['received'], complete=complete)
    return dict(status='ok' if complete else 'partial', data=data, provenance=p, warnings=[], attempts=[])
