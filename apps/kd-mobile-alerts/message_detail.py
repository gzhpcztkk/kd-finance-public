"""Render the actual evidence on each observation card in mobile-friendly paragraphs."""
from engine import clock

MODES = {
    '一进二观察': ('上一交易日十点前封住首板，盘中开板次数为零。', '看回试昨日封板价后能否承接，再核主动买盘。'),
    'N形回踩粗筛': ('首板后收盘突破前高，随后回落，筛选时仍守住首板低点。', '看首次回踩后，下一根五分钟线能否放量收过回踩线高点。'),
    'B级修复观察': ('此前出现涨幅至少 5% 的启动阳线，随后连续两日回落；最近一日缩量，收盘仍高于20日均线。', '等五分钟收盘重新站上当日成交均价，并且成交量高于上一根。'),
    '平台突破观察': ('近十个交易日高低价之比不超过1.15，最近收盘距平台顶部不足约3%。', '看五分钟收盘能否突破平台，成交量达到前五根均量的两倍。'),
}
SEEDS = {
    '1130-guangxun-v1': ('专利许可观察', '原预案记录了拟议专利许可，仍有股东会审批及有条件付款。', '观察回试后能否缩量站稳，再核同业表现、主动成交和上方压力。'),
    '1130-olaide-v1': ('订单兑现观察', '原预案记录了中标消息，仍需签约和验收。', '观察午后换手区的承接，并跟踪签约与验收披露。'),
}


def context(card):
    if card.get('mode')=='published_watch':
        return '研究观察更新',f"{clock(card['as_of']):%H:%M} 研究报告登记的回踩观察。",card['condition']
    if card.get('id') in SEEDS:
        return SEEDS[card['id']]
    source = card.get('source', '')
    if source in MODES:
        return source, *MODES[source]
    return '事前观察卡', '来自当日登记的交易计划。', '等待计划要求的盘中确认与有效盘口。'


def levels(card):
    defense = card['invalidate']
    if card.get('mode')=='published_watch':
        return f"观察区 {card['low']:.2f}–{card['high']:.2f} 元。复核条件：{card['condition']}"
    if card.get('volume_break'):
        failure = f'五分钟收破 {defense:.2f} 且成交量达到前五根均量的 1.5 倍'
    elif card.get('stop') == defense:
        failure = f'触及或跌破结构位 {defense:.2f}'
    else:
        failure = f'跌破 {defense:.2f}'
    if card.get('cancel_on_gap'):
        failure += f"；开盘达到 {card['cancel_on_gap']:.2f} 也撤卡"
    line = f"观察区 {card['low']:.2f}–{card['high']:.2f} 元。撤卡条件：{failure}。"
    if card.get('target'):
        line += f" 原卡第一压力 {card['target']:.2f} 元。"
    return line


def market_line(market):
    if any(market.get(k) is None for k in ('listed','fresh','up','down')):
        return '本次暂无可引用的市场广度。'
    return (f"沪深京广度：上涨 {market['up']} 家、下跌 {market['down']} 家；"
            f"三分钟内有效 {market['fresh']}/{market['listed']} 家。")


def plan_text(plan, t):
    cards = plan['cards']
    lines = [f"{t:%m月%d日 %H:%M} 盘前 · {len(cards)} 张观察卡"]
    if plan.get('previous'):
        coverage = plan.get('history_coverage') or {}
        lines.append(f"截至 {plan['previous']}，涨停池累计 {plan.get('pool_rows',0)} 条；"
                     f"首板子池请求 {coverage.get('requested',0)} 只日线，未返回 {len(coverage.get('missing',[]))} 只。")
    if plan.get('coverage_warning'):
        lines.append(plan['coverage_warning'])
    for card in cards:
        mode, why, trigger = context(card)
        lines.append(f"\n{card['name']} {card['code']}｜{mode}\n入选依据：{why}\n{levels(card)}\n开盘验证：{trigger}")
    return '\n'.join(lines)


def card_text(card, kind, reason, q, market, expiry=None, demoted=''):
    mode, why, trigger = context(card)
    stamp = clock(q['stamp'])
    lines = [f"{card['name']} {card['code']}｜{mode}｜{stamp:%m-%d %H:%M:%S} 北京",
             f"触发依据：{reason}", f"现价 {q['price']:.2f} 元。{levels(card)}"]
    if kind == 'invalid':
        lines.append('后续：本卡当天停止跟踪买点；如要重新观察，需建立新计划。')
    elif kind in ('watch','risk'):
        lines.append(f'入选依据：{why}\n下一步：{trigger}')
    elif kind in ('research','buy'):
        lines.append(demoted or ('核验：研究级信号，正式入场核验尚未全部通过。' if kind=='research'
                                  else '核验：本卡通过 A 级事前核验，已复核报价、成交量和净盈亏比。'))
        if expiry:
            lines.append(f'本次报价核验有效至 {expiry:%H:%M:%S}；之后需重新核价。')
    lines.append(market_line(market))
    return '\n'.join(lines)


def discovery_text(pick, market):
    return (f"{pick['name']} {pick['code']}｜新增接力观察\n"
            f"{clock(pick['stamp']):%m-%d %H:%M:%S} 北京，现价 {pick['price']:.2f} 元，较昨收 {pick['change']:+.2f}%。\n"
            f"入选依据：昨日首板，{pick.get('industry') or '所属行业'}内有连板，当前涨幅处于 3%–7% 观察区间。\n"
            f"{market_line(market)}\n下一步：等待回踩承接与主动买盘；此线索还没有核准的止损、第一压力和入场价。")


def push_content(body):
    """Only our explicit HTTPS source lines become clickable Markdown."""
    import html
    import re
    from urllib.parse import urlsplit

    labels = ('原文', '快讯原页', '快讯栏目', '聚合页', '月度记录')
    prefixes = tuple(label+' https://' for label in labels)
    if not any(line.startswith(prefixes) for line in body.splitlines()):
        return body, 'text'
    lines = []
    for line in body.splitlines():
        label, _, url = line.partition(' ')
        if label in labels:
            if re.fullmatch(r'https://[A-Za-z0-9.-]+/[^\s<>\\()]*',url) and urlsplit(url).hostname:
                lines.append(f'[查看{label} · {urlsplit(url).hostname}]({url})')
                continue
        lines.append(re.sub(r'([\\*_`\[\]()#!|])',r'\\\1',html.escape(line)))
    return '  \n'.join(lines),'markdown'
