"""Public-source news for the standalone Mac monitor. No push or trading calls."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlencode, urljoin, urlsplit
from xml.etree import ElementTree

TZ = timezone(timedelta(hours=8))
DEFAULT_CACHE = Path.home() / 'Library/Application Support/KD-Mobile-Alerts/news'
CN = 'https://www.cninfo.com.cn/new/hisAnnouncement/query'
GOV = 'https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json'
NDRC = 'https://www.ndrc.gov.cn/xwdt/xwfb/'
EAST = ('https://np-listapi.eastmoney.com/comm/web/getFastNewsList?'
        'client=web&biz=web_news_col&fastColumn=100&sortEnd=0&pageSize=40&req_trace=1')
WS = 'https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit=50'
FED = 'https://www.federalreserve.gov/feeds/press_all.xml'
CNBC = 'https://www.cnbc.com/id/100727362/device/rss/rss.html'
SINA = 'https://zhibo.sina.com.cn/api/zhibo/feed?page=1&page_size=60&zhibo_id=152&tag_id=0'
SINA_COLUMN = 'https://finance.sina.com.cn/7x24/'
GOLD_NEWS = 'https://news.google.com/rss/search?q=gold%20OR%20XAUUSD%20when%3A7d&hl=en-US&gl=US&ceid=US%3Aen'
GOLD_TITLE = re.compile(r'\bgold\b|xau|bullion|precious metal|federal reserve|\bfed\b|inflation|central bank|treasury|dollar', re.I)
BYLINE = re.compile(r'[（(]\s*(?:来源[：:]\s*)?(新华社|央视新闻(?:客户端)?|CCTV国际时讯|环球网|新浪科技|人民日报(?:客户端)?|财联社|中新社|中新网)\s*[）)]\s*[。.]?$')
# key -> source, refresh seconds, source URL
SOURCES = {
    'em': ('东方财富财经快讯', 100, EAST), 'ws': ('华尔街见闻全球快讯', 20, WS),
    'sh': ('巨潮沪市公告', 100, CN), 'sz': ('巨潮深市公告', 100, CN),
    'bj': ('巨潮北市公告', 100, CN), 'gov': ('中国政府网最新政策', 900, GOV),
    'ndrc': ('国家发展改革委新闻发布', 900, NDRC),
    'fed': ('美联储新闻稿', 600, FED), 'cnbc': ('CNBC 国际财经', 300, CNBC),
    'sina': ('新浪财经7×24', 20, SINA),
    'cnbc_gold': ('CNBC 黄金与宏观筛选', 600, 'https://www.cnbc.com/id/10000664/device/rss/rss.html'),
    'google_gold': ('Google 新闻黄金专题', 900, GOLD_NEWS),
    'wgc': ('世界黄金协会 RSS', 3600, 'https://www.gold.org/rss.xml'),
    'traktoken': ('TrakToken 模型价格与份额事件', 900, 'https://www.traktoken.com/spend-index/feed.xml'),
}
# Keyword order from marketingdashboard (83d8bf9), copyright 2026 gavinsunquestor.
# MIT license reproduced in ../a-share-cockpit-v2/LICENSE.
WIRE_TAGS = (
    ('大模型', ('大模型', 'AI', '人工智能', 'GPT', 'Transformer', '多模态', '算力', 'GPU', 'Agent', '智能体', '训练', '推理')),
    ('具身智能', ('具身智能', '人形机器人', '减速器', '丝杠', '灵巧手', 'Optimus', 'Figure', '伺服', '传感器')),
    ('半导体', ('半导体', '芯片', '晶圆', '光刻', '存储', '封测', '中芯', '台积电', 'EDA', '先进封装', '碳化硅', '氮化镓')),
    ('新能源', ('新能源', '光伏', '风电', '锂电', '储能', '电池', '充电', '宁德', '比亚迪', '电动车', '逆变器', '氢能')),
    ('创新药', ('创新药', '医药', '药明', '恒瑞', 'ADC', 'GLP', '疫苗', '临床', 'License', 'CXO', '靶点', '双抗')),
    ('新型工业化', ('新型工业化', '工业互联网', '智能制造', '工业4.0', '工业软件', '自动化', '机器人', '数字孪生', '柔性制造')),
    ('数字政府', ('数字政府', '政务', '智慧城市', '信创', '数据要素', '网络安全', '一网通办', '城市大脑', '云')),
    ('智慧医疗', ('智慧医疗', '医疗信息化', 'AI医疗', '互联网医疗', '远程医疗', '健康管理', 'HIS', '影像', '基因')),
    ('宏观', ('央行', '美联储', '降息', '加息', '降准', 'GDP', 'CPI', 'PMI', '财政部', '国债', '专项债', '汇率', '人民币', '关税', '国常会')),
    ('政策', ('央行', '降准', '降息', 'MLF', 'LPR')),
)


def wire_tag(text):
    return next((label for label, terms in WIRE_TAGS if any(t in text for t in terms)), '')


MARKETS = {'sh': r'6\d{5}', 'sz': r'(?:00|30)\d{4}', 'bj': r'(?:92|8\d|4\d)\d{4}'}
MAJOR = re.compile(r'终止上市|重大资产重组|立案调查|业绩预告|业绩预增|业绩预亏|重大违法|停牌|复牌|债务违约|'
                   r'出口管制|反倾销|关税|制裁|降准|降息|加息|基准利率|金融稳定|货币政策|'
                   r'召回|重大合同|中标|紧急措施|rate decision|fomc statement|tariff|sanctions|rate cut', re.I)
THEMES = [
    (r'黄金|金价|\bgold\b|bullion|xauusd', '黄金', '核对金价、美元与实际利率的变动，再看黄金板块是否跟随。'),
    (r'油价|石油|原油|天然气|oil price|crude oil', '能源', '核对价格变动对上游售价、下游燃料成本的不同影响。'),
    (r'银行|货币政策|降准|降息|加息|利率|信贷|财政部|federal reserve|interest rate', '金融与宏观', '核对资金成本、贷款定价和适用机构，留意生效时间。'),
    (r'出口|关税|制裁|贸易|tariff|sanctions|export', '贸易', '核对涉及的商品、地区和生效范围，以及企业海外收入敞口。'),
    (r'半导体|芯片|算力|光模块|存储|chipmaker|semiconductor', '电子与算力', '核对产品型号、客户和供货关系，再判断收入影响。'),
    (r'医药|药品|临床|药监|医疗|drug approval', '医药', '核对批件、适应症、商业化时间及收入基数。'),
    (r'中标|订单|合同|采购|项目投产', '公司经营', '核对订单金额、履约期限和收入确认条件。'),
    (r'地产|住房|楼市', '房地产', '核对适用城市、销售或融资条款及落地时间。'),
    (r'终止上市|立案|违约|停牌|复牌|风险警示', '公司风险', '核对交易安排、风险范围和后续披露日期。'),
]


def clean(value):
    return ' '.join(unescape(re.sub(r'<[^>]{1,500}>', ' ', str(value or ''))).split())


def fetch(url, form=None):
    args = ['/usr/bin/curl', '--fail', '--silent', '--show-error',
            '--proto', '=https', '--proto-redir', '=https', '--max-redirs', '2',
            '--connect-timeout', '3', '--max-time', '6', '--max-filesize', '3000000',
            '--user-agent', 'Mozilla/5.0', '--compressed']
    if form:
        args += ['--data', urlencode(form)]
    proc = subprocess.run([*args, url], capture_output=True, timeout=8)
    if proc.returncode:
        raise ValueError(f'HTTPS 请求失败（curl {proc.returncode}）')
    return proc.stdout


def item(key, title, url, published, excerpt='', code='', ident=''):
    title, url = clean(title), str(url or '')
    if not title or urlsplit(url).scheme != 'https' or not urlsplit(url).hostname:
        return None
    uid = sha256((ident or url).encode()).hexdigest()[:24]
    return dict(id=uid, title=title[:220], url=url, published=published, excerpt=clean(excerpt)[:390],
                code=code, key=key)


def announcement_page(key, window, page):
    result = json.loads(fetch(CN, dict(pageNum=page, pageSize=30, tabName='fulltext',
                                      plate=key, seDate=window, isHLtitle='true')))
    rows = result['announcements']
    total = int(result['totalAnnouncement'])
    if result.get('error') or total < 0 or (rows is None and total) or (rows is not None and not isinstance(rows, list)):
        raise ValueError('公告响应字段异常')
    if not rows and total and page == 1:
        raise ValueError('清单有总数但首页为空')
    return total, rows or []


def announcements(key, now, old):
    window = f'{(now.date()-timedelta(days=1)).isoformat()}~{now.date().isoformat()}'
    total, head = announcement_page(key, window, 1)
    same_window = old.get('window') == window
    last_head = set(old.get('head_ids', [])) if same_window else set()
    head_ids = [str(row.get('announcementId') or '') for row in head]
    pages, rows, errors = [1], list(head), []
    last = (total + 29) // 30
    cursor = old.get('next_page', 2) if same_window else 2
    cursor = cursor if 2 <= cursor <= last else 2
    rotation_at = old.get('rotation_at', 0) if same_window else 0
    rotate = last >= 2 and now.timestamp() - rotation_at >= 300
    bridge = bool(last >= 2 and last_head and last_head.isdisjoint(head_ids))
    extras = sorted(({2} if bridge else set()) | ({cursor} if rotate else set()))
    next_page = cursor
    bridge_end = len(head)
    if extras:
        with ThreadPoolExecutor(max_workers=len(extras)) as pool:
            jobs = {p: pool.submit(announcement_page, key, window, p) for p in extras}
            for p, job in jobs.items():
                try:
                    second_total, extra = job.result()
                    pages.append(p)
                    rows.extend(extra)
                    if p == 2 and bridge:
                        bridge_end += len(extra)
                    if second_total != total or not extra:
                        errors.append(f'第{p}页总数变化或为空')
                    elif p == cursor and rotate:
                        next_page = cursor + 1 if cursor < last else 2
                except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
                    errors.append(f'第{p}页翻页失败（{type(exc).__name__}）')
    # Only the new leading block before an overlap with the last successful head
    # can raise date-only alerts. An unanchored/backfilled page is display-only.
    live_end = (next((i for i, row in enumerate(rows[:bridge_end])
                      if str(row.get('announcementId') or '') in last_head), 0)
                if last_head else (0 if old else len(head)))
    if bridge and not live_end:
        errors.append('前两页未与上次头页衔接，新增范围未知')
    output, skipped, ids = [], 0, set()
    for i, row in enumerate(rows):
        code = str(row.get('secCode', ''))
        aid = str(row.get('announcementId') or '')
        if aid:
            ids.add(aid)
        adj = str(row.get('adjunctUrl') or '')
        if not re.fullmatch(MARKETS[key], code) or not aid or not re.fullmatch(r'finalpage/[\w/.-]+\.pdf', adj, re.I):
            skipped += 1
            continue
        stamp = datetime.fromtimestamp(row['announcementTime'] / 1000, TZ)
        record = item(key, f"{row['secName']}（{code}）{clean(row['announcementTitle'])}",
                      'https://static.cninfo.com.cn/' + adj, stamp.date().isoformat(),
                      code=code, ident='cninfo/' + aid)
        if record:
            record['head'] = i < live_end
            output.append(record)
    visited = set(old.get('visited_pages', [])) if same_window else set()
    visited.update(pages)
    return output, dict(window=window, reported_total=total, pages=pages, retrieved=len(rows), unique_ids=len(ids),
                        screened_titles=len(output), skipped=skipped, sample_codes=sorted({r['code'] for r in output})[:4],
                        next_page=next_page, rotation_at=now.timestamp() if rotate else rotation_at,
                        head_ids=head_ids, visited_pages=sorted(visited), expected_pages=last,
                        detail='；'.join(errors) or '本轮页码与本日期窗口历次取过的页码分别记录；清单滚动，正文未逐份阅读。')


def wire(key, data):
    result = json.loads(data)
    if key == 'em':
        rows = result['data']['fastNewsList']
        items = [item(key, r['title'], f"https://finance.eastmoney.com/a/{r['code']}.html",
                      datetime.fromisoformat(r['showTime']).replace(tzinfo=TZ).isoformat(), r['summary'])
                 for r in rows]
        reported = result['data'].get('total')
    else:
        rows = result['data']['items']
        if not rows:
            raise ValueError('备用快讯窗口为空')
        items = []
        for r in rows:
            content = clean(r.get('content_text') or r.get('content'))
            record = item(key, r.get('title') or content[:72], r['uri'],
                          datetime.fromtimestamp(r['display_time'], TZ).isoformat(), content)
            if record:
                record['wire_tag'] = wire_tag((r.get('title') or '') + content)
            items.append(record)
        reported = None
    return items, dict(reported_total=reported, retrieved=len(rows), detail='最新电讯窗口；摘要可含媒体引述。')


def sina_wire(data):
    result = json.loads(data)['result']
    rows = result['data']['feed']['list']
    if result['status']['code'] != 0 or not isinstance(rows, list) or not rows:
        raise ValueError('新浪快讯响应异常或窗口为空')
    items, deleted = [], 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get('is_delete', 0)) != '0':
            deleted += 1
            continue
        raw = clean(row.get('rich_text'))
        if not raw or not str(row.get('id', '')).isdigit():
            continue
        try:
            stamp = datetime.strptime(row['create_time'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=TZ)
        except (KeyError, TypeError, ValueError):
            continue
        title = re.match(r'^【([^】]+)】(.*)', raw)
        link = str(row.get('docurl') or '')
        article = bool(re.fullmatch(r'https://finance\.sina\.(?:cn|com\.cn)/[^\s<>\\()]+', link))
        record = item('sina', (title[1].strip() if title else '') or raw[:72], link if article else SINA_COLUMN,
                      stamp.isoformat(), (title[2] or title[1]) if title else raw, ident='sina/7x24/'+str(row['id']))
        credit = BYLINE.search(raw)
        record.update(credit=credit[1] if credit else '', link_label='快讯原页' if article else '快讯栏目',
                      wire_tag=wire_tag(raw))
        items.append(record)
    if not items:
        raise ValueError('新浪窗口缺少有效快讯')
    return items, dict(retrieved=len(rows), skipped=len(rows)-len(items), deleted=deleted,
                       skipped_invalid=len(rows)-len(items)-deleted, detail='快讯滚动窗口；稿末可识别署名单列。')


def topic_rss(key, data):
    rows = ElementTree.fromstring(data).findall('./channel/item')
    if not rows:
        raise ValueError('专题 RSS 未返回条目')
    items, stamps, selected = [], [], 0
    for row in rows:
        title = clean(row.findtext('title'))
        try:
            stamp = parsedate_to_datetime(row.findtext('pubDate') or '')
            if not stamp.tzinfo:
                continue
        except (TypeError, ValueError):
            continue
        stamps.append(stamp.astimezone(TZ).isoformat())
        if key == 'cnbc_gold' and not GOLD_TITLE.search(title):
            continue
        if key == 'wgc' and not re.search(r'gold|central bank|reserve|investment|bullion', title, re.I):
            continue
        if key == 'traktoken':
            event = title.split('·')[2:3]
            if not event or not event[0].strip() or event[0].strip().startswith('TTSI'):
                continue
        selected += 1
        guid = row.findtext('guid') or title
        record = item(key, title, row.findtext('link'), stamps[-1], row.findtext('description'),
                      ident='traktoken/'+guid if key == 'traktoken' else '')
        if record:
            if key == 'google_gold':
                record.update(credit=clean(row.findtext('source')), link_label='聚合页')
            elif key == 'traktoken':
                record['link_label'] = '月度记录'
            items.append(record)
    if not stamps:
        raise ValueError('专题 RSS 缺少有效发布时间')
    if selected and not items:
        raise ValueError('专题 RSS 匹配条目缺少有效标题或链接')
    return items, dict(retrieved=len(rows), topic_version=2, skipped_invalid=len(rows)-len(stamps)+selected-len(items),
                       latest_feed_published=max(stamps),
                       detail='按来源发布时间登记；CNBC 按黄金及宏观标题筛选，TrakToken 仅保留带事件标注的日期。')


def get_source(key, now, old):
    if key in MARKETS:
        return announcements(key, now, old)
    url = SOURCES[key][2]
    data = fetch(url)
    if key == 'sina':
        return sina_wire(data)
    if key in ('cnbc_gold', 'google_gold', 'wgc', 'traktoken'):
        return topic_rss(key, data)
    if key in ('em', 'ws'):
        return wire(key, data)
    if key == 'gov':
        items = [item(key, r['TITLE'], r['URL'], r['DOCRELPUBTIME']) for r in json.loads(data)]
    elif key == 'ndrc':
        rows = re.findall(r'<li>\s*<a href="([^"]+)"[^>]*>(.*?)</a>\s*<span>([\d/]+)</span>', data.decode(), re.S)
        items = [item(key, title, urljoin(url, href), date.replace('/', '-')) for href, title, date in rows]
    else:
        rows = ElementTree.fromstring(data).findall('./channel/item')
        items = [item(key, r.findtext('title'), r.findtext('link'),
                      parsedate_to_datetime(r.findtext('pubDate')).isoformat(), r.findtext('description')) for r in rows]
    if not items:
        raise ValueError('未解析到清单条目')
    count = len(items)
    original_reads, original_error = 0, ''
    if key in ('gov', 'ndrc'):
        # Only direct article paths owned by the specified agency may be fetched.
        for row in items[:1]:
            if not row or row['published'] < (now.date()-timedelta(days=3)).isoformat():
                continue
            path = (r'https://www\.gov\.cn/zhengce/[\w/.-]+\.htm'
                    if key == 'gov' else r'https://www\.ndrc\.gov\.cn/xwdt/xwfb/\d+/t\d+_\d+\.html')
            if not re.fullmatch(path, row['url']):
                continue
            try:
                page = fetch(row['url']).decode()
                marker = 'id="UCAP-CONTENT"' if key == 'gov' else 'class=TRS_Editor'
                section = page.partition(marker)[2]
                paragraph = re.search(r'<(?:p|div)\b[^>]*>\s*([^<>]{15,})\s*</(?:p|div)>', section, re.I)
                if not paragraph:
                    raise ValueError('未找到可识别的正文段落')
                row['excerpt'] = clean(paragraph.group(1))[:260]
                row['original'] = True
                original_reads += 1
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                original_error = str(exc)[:80]
    if key == 'gov':
        # The government JSON includes several years of history.
        items = items[:60]
    return items, dict(reported_total=None, retrieved=count, bodies_read=original_reads,
                       original_error=original_error, detail='官方清单或媒体 RSS；正文计数仅含已提取原文段落。')


def refresh(key, now, last):
    name, ttl, url = SOURCES[key]
    elapsed = now.timestamp() - last.get('attempt', 0)
    retry = ttl if key in ('sina','ws','cnbc_gold', 'google_gold', 'wgc', 'traktoken') else 100
    old_topic = (key in ('wgc', 'traktoken') and last.get('success') and not last.get('error')
                 and last.get('receipt', {}).get('topic_version') != 2)
    if not old_topic and 0 <= elapsed < (retry if last.get('error') else ttl):
        return last, False
    try:
        rows, detail = get_source(key, now, last.get('receipt', {}))
        valid = list({r['id']: r for r in reversed(rows) if r}.values())[::-1]
        if rows and not valid:
            raise ValueError('清单缺少有效条目')
        detail.update(source=name, url=url, as_of=now.isoformat(), unique_items=len(valid),
                      latest_published=max((r['published'] for r in valid), default=None),
                      screened_titles=detail.get('screened_titles', len(valid)), bodies_read=detail.get('bodies_read', 0))
        return dict(attempt=now.timestamp(), success=now.timestamp(), error='', items=valid, receipt=detail), True
    except (ValueError, TypeError, KeyError, OSError, OverflowError, AttributeError, ElementTree.ParseError, subprocess.SubprocessError) as exc:
        msg = str(exc)[:90] if type(exc) is ValueError else type(exc).__name__
        return dict(last, attempt=now.timestamp(), error=msg), False


def rank(row, now, watched, first, new, rolling_wire=False):
    key, text = row['key'], row['title'] + ' ' + row['excerpt']
    published = row['published']
    day_only = len(published) == 10
    try:
        stamp = datetime.fromisoformat(published)
        if day_only:
            age = (now.date() - stamp.date()).days * 24
        elif stamp.tzinfo:
            age = (now - stamp).total_seconds() / 3600
        else:
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    if age < 0 or age > 72:
        return None
    match = sorted(watched.intersection(re.findall(r'(?<!\d)\d{6}(?!\d)', row['title'])))
    material = key == 'traktoken' or bool(MAJOR.search(row['title']))
    official = key in MARKETS or key in ('gov', 'ndrc', 'fed')
    urgent = new and (not day_only or age == 0) and age <= 1 and (rolling_wire or bool(match) or material)
    priority = (30 if match else 0) + (23 if material else 0) + (8 if official else 0) + max(0, 24 - age)
    label, check = next(((label, check) for words, label, check in THEMES if re.search(words, text, re.I)),
                        ('影响范围待核', '核对涉及主体、金额口径及兑现时间，观察相关板块是否有量价确认。'))
    relation = f"命中观察代码 {'、'.join(match)}。" if match else ''
    if key in MARKETS:
        fact = '巨潮披露标题为「' + row['title'] + '」。'
        verify = '须阅读所链公告 PDF，核对具体条款和风险。'
    elif official:
        fact = ('官方原文节选「' + row['excerpt'] + '」。' if row.get('original')
                else '官方摘要载明「' + row['excerpt'] + '」。' if row['excerpt'] and row['excerpt'] != row['title']
                else '官方清单载有「' + row['title'] + '」。')
        verify = '核对所链发布机构原文与适用范围。'
    elif key == 'google_gold':
        fact = f"Google 新闻收录标题「{row['title']}」。"
        verify = '聚合页链接可追溯发布媒体；须核对该媒体原稿和当事方声明。'
    else:
        fact = f"{SOURCES[key][0]}报道「{row['excerpt'] or row['title']}」。"
        verify = '电讯为发现入口，须追踪当事方或监管机构原文。'
    if key == 'traktoken':
        label, check = 'AI 模型定价', '核对模型、计价单位和供应商价目表，再判断对算力需求的影响。'
    credit = (f"\n稿件署名｜{row['credit']}" if row.get('credit') else
              '\n稿件署名｜未识别' if key in ('sina', 'google_gold') else '')
    body = (f"事实｜{fact}{credit}\n关联｜{relation}{label}。{check}\n待核｜{verify}\n"
            f"来源标示｜{published}{'（仅到日期，首次公开时刻未知）' if day_only else ''}；本机首见｜{first}")
    return priority, stamp.date().isoformat() if day_only else stamp.astimezone(TZ).isoformat(), dict(
        id=row['id'], title=row['title'], body=body, url=row['url'], published=published,
        first_seen=first, source=SOURCES[key][0], urgent=urgent, link_label=row.get('link_label', '原文'),
        rolling_wire=rolling_wire, wire_tag=row.get('wire_tag', '') if rolling_wire else '')


def read_cache(file):
    try:
        value = json.loads(file.read_text())
        return value if isinstance(value, dict) and value.get('version') == 1 else {}
    except (FileNotFoundError, UnicodeError, ValueError):
        return {}


def save_cache(file, state):
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=file.parent, delete=False) as fp:
        name = fp.name
        try:
            json.dump(state, fp, ensure_ascii=False, separators=(',', ':'))
            fp.flush()
            os.fsync(fp.fileno())
        except BaseException:
            os.unlink(name)
            raise
    try:
        os.replace(name, file)
    finally:
        Path(name).unlink(missing_ok=True)


def collect(now, watch_codes=(), cache_dir=None):
    """Return display items and an independent 20-minute replay list for the caller's idempotent outbox."""
    now = now.astimezone(TZ) if now.tzinfo else now.replace(tzinfo=TZ)
    file = Path(cache_dir or DEFAULT_CACHE) / 'public-feed-v1.json'
    prior = read_cache(file)
    old_sources = prior.get('sources', {})
    watched = {str(c).split('.')[0] for c in (watch_codes or ())}
    seen = {k: v for k, v in prior.get('seen', {}).items() if v >= (now-timedelta(days=5)).isoformat()}
    cutoff = (now - timedelta(minutes=20)).isoformat()
    pending = {k: v for k, v in prior.get('pending', {}).items() if cutoff < v['pending_since'] <= now.isoformat()}
    sources, receipts, ranked = {}, {}, []
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        jobs = {k: pool.submit(refresh, k, now, old_sources.get(k, {})) for k in SOURCES}
        results = {key: future.result() for key, future in jobs.items()}
    candidates = [key for key in ('sina', 'ws') if key in results and
                  not results[key][0].get('error') and results[key][0].get('items')]
    fresh_since = (now-timedelta(hours=1)).isoformat()
    checked_at = now.isoformat()
    active_wire = next((key for key in candidates if any(fresh_since <= r['published'] <= checked_at
                        for r in results[key][0]['items'])),
                       next(iter(candidates), None))
    for key, (current, updated) in results.items():
        sources[key] = current
        old = old_sources.get(key, {})
        previous_success = old.get('success', 0)
        continuous = 0 < now.timestamp() - previous_success < max(1800, SOURCES[key][1] * 3)
        detail = current.get('receipt', {})
        latest_date = (detail.get('latest_feed_published') or detail.get('latest_published') or '')[:10]
        old_listing = bool(latest_date and latest_date < (now.date()-timedelta(days=3)).isoformat())
        partial = key in MARKETS or old_listing or bool(detail.get('original_error') or detail.get('skipped_invalid'))
        status = '失败' if current.get('error') else ('部分' if partial else '成功')
        receipt = dict(current.get('receipt', {}), source=SOURCES[key][0], status=status,
                       checked=now.isoformat(), stale_listing=old_listing, fetched=updated, error=current.get('error', ''))
        receipts[key] = receipt
        for row in current.get('items', []):
            uid = row['id']
            # A wire can publish between the poll start and the HTTP response.
            # Keep that ID eligible until a successful poll reaches its timestamp.
            if key in ('sina', 'ws') and continuous and uid not in seen and (
                    row['published'] > checked_at or not updated):
                continue
            new = updated and continuous and uid not in seen and row.get('head', True)
            first = seen.setdefault(uid, current['receipt']['as_of'])
            rolling_wire = key == active_wire
            if rolling_wire and not prior.get('wire_initialized'):
                new = False
            entry = rank(row, now, watched, first, new, rolling_wire)
            if entry:
                ranked.append(entry)
    # Prefer urgent and material items; suppress exact syndicated headlines.
    ranked.sort(key=lambda x: (x[2]['urgent'], x[2]['urgent'] and x[2]['rolling_wire'], x[0], x[1], x[2]['id']), reverse=True)
    titles = set()
    pending_titles = {re.sub(r'\W+', '', r['title']).casefold(): r['source'] for r in pending.values()}
    for _, _, record in ranked:
        title = re.sub(r'\W+', '', record['title']).casefold()
        if (record['urgent'] and (record['rolling_wire'] or title not in titles)
                and pending_titles.get(title, record['source']) == record['source']):
            pending.setdefault(record['id'], dict(record, pending_since=now.isoformat()))
            pending_titles[title] = record['source']
        titles.add(title)
    # Digests retain the research ranking even when many ordinary wire items arrive.
    titles.clear()
    items = []
    for _, _, record in sorted(ranked, key=lambda x: (x[0], x[1], x[2]['urgent']), reverse=True):
        title = re.sub(r'\W+', '', record['title']).casefold()
        if title not in titles:
            titles.add(title)
            items.append(record)
            if len(items) == 30:
                break
    # Commit the seen set and replay payload together, including events beyond
    # the display limit. Redelivery after a caller crash uses the same ID.
    save_cache(file, dict(version=1, sources=sources, seen=seen, pending=pending,
                          wire_initialized=bool(active_wire or prior.get('wire_initialized'))))
    counts = {s:sum(r['status']==s for r in receipts.values()) for s in ('成功', '部分', '失败')}
    summary = (f"公开源 {counts['成功']} 成功、{counts['部分']} 部分、{counts['失败']} 失败。"
               "沪深北公告分列抽页，国内外财经、政策取栏目窗口；31行业未逐项核验。")
    coverage = dict(as_of=now.isoformat(), summary=summary, sources=receipts,
                    scope='仅限清单、快讯、公开摘要与抽取的政策原文段落；公告 PDF 提供原件链接，未逐份核验。',
                    gaps=['地方政策、海外交易所和公司 IR 未逐家查', '行业价格、机构全文及社媒未系统检索',
                          '申万一级 31 个行业均未逐项检索', '相同标题去重，未做事件级合并及盘口验证'])
    # Preserve the provider's whole window apart from not-yet-published rows.
    # The ranked research shortlist above is intentionally capped at 30.
    window = [dict(id=r['id'], title=r['title'], published=r['published'], url=r['url'],
                   link_label=r.get('link_label', '快讯原页'), wire_tag=r.get('wire_tag', ''))
              for r in sources[active_wire]['items'] if r['published'] <= checked_at] if active_wire else []
    return dict(items=items, pending_items=list(pending.values()), coverage=coverage,
                wire_source=active_wire, wire_window=window)
