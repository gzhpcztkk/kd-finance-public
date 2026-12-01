import json
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import news_feed as news
from message_detail import push_content
from world import news_block


class NewsFeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = datetime(2026, 11, 28, 10, 0, tzinfo=news.TZ)

    def test_baseline_incremental_and_recovery(self):
        keys = {'em': news.SOURCES['em']}
        def source(key, now, old):
            number = now.minute
            row = news.item(key, f'出口管制新规 {number}', f'https://finance.eastmoney.com/a/{number}.html',
                            now.isoformat(), '媒体引述一份出口管制通知。')
            return [row], {'retrieved': 1}
        with patch.object(news, 'SOURCES', keys), patch.object(news, 'get_source', side_effect=source):
            call = lambda t: news.collect(t, {'002281.SZ'}, cache_dir=self.tmp.name)
            initial = call(self.now)
            self.assertFalse(initial['items'][0]['urgent'])
            self.assertEqual(initial['pending_items'], [])
            self.assertIn('待核', initial['items'][0]['body'])
            cached = call(self.now+timedelta(seconds=8))
            self.assertFalse(cached['coverage']['sources']['em']['fetched'])
            self.assertEqual(initial['items'][0]['first_seen'], cached['items'][0]['first_seen'])
            second = call(self.now+timedelta(minutes=2))
            self.assertTrue(second['items'][0]['urgent'])
            self.assertFalse(call(self.now+timedelta(hours=2))['items'][0]['urgent'])

    def test_sina_attribution_time_links_and_stable_ids(self):
        row = dict(id=1, rich_text='【政策消息】'+'细节'*230+'（央视新闻）', create_time='2026-11-28 09:58:02',
                   docurl='https://finance.sina.cn/7x24/story.html')
        rows = [row, dict(row, id=2, rich_text='库存变化（同比）', docurl=''),
                dict(row, id=3, is_delete=1), dict(row, id=4, create_time='')]
        def parse(rows):
            return news.sina_wire(json.dumps({'result': {'status': {'code':0}, 'data':{'feed':{'list':rows}}}}))
        items, receipt = parse(rows)
        self.assertEqual((receipt['retrieved'], receipt['skipped']), (4, 2))
        self.assertEqual((receipt['deleted'],receipt['skipped_invalid']), (1,1))
        a, b = items
        self.assertEqual(a['published'], '2026-11-28T09:58:02+08:00')
        self.assertEqual(a['credit'], '央视新闻')
        self.assertEqual(b['credit'], '')
        self.assertEqual(a['id'], parse([dict(row,docurl='')])[0][0]['id'])
        for entry, label in ((a,'快讯原页'), (b,'快讯栏目')):
            ranked = news.rank(entry, self.now, set(), self.now.isoformat(), False)[2]
            message, kind = push_content(news_block(ranked))
            self.assertIn('查看'+label, message)
            self.assertEqual(kind, 'markdown')
            self.assertIn(entry['credit'] or '未识别', message)
        with self.assertRaises(ValueError):
            parse([])

    def test_rolling_wire_primary_standby_and_recovery(self):
        def source(key, now, old):
            tick = round((now-self.now).total_seconds()/20)
            if key == 'sina' and tick == 2:
                raise ValueError('新浪断线')
            stale = key == 'sina' and tick == 3
            at = now-timedelta(days=1) if stale else now
            title = ('独家停牌' if key == 'ws' and tick == 1 else '普通电讯')+key+str(tick)
            row = news.item(key,title,'https://example.org/'+key+str(tick),at.isoformat())
            return [row], {}
        keys = {key: news.SOURCES[key] for key in ('ws','sina')}
        with patch.object(news, 'SOURCES', keys), patch.object(news,'get_source',side_effect=source):
            for tick, expected in enumerate(('sina','sina','ws','ws','sina')):
                at = self.now+timedelta(seconds=tick*20)
                packet = news.collect(at, (), self.tmp.name)
                self.assertEqual(packet['wire_source'],expected)
                new = [r for r in packet['pending_items'] if r['pending_since']==at.isoformat()]
                self.assertEqual([r['source'] for r in new if r['rolling_wire']],
                                 [keys[expected][0]] if tick else [])
                if tick == 1:
                    self.assertTrue(any('独家停牌' in r['title'] and not r['rolling_wire'] for r in new))
                repeat = news.collect(at+timedelta(seconds=1), (), self.tmp.name)
                self.assertEqual(repeat['pending_items'],packet['pending_items'])

    def test_dashboard_tag_priority_and_untagged_wire(self):
        self.assertEqual(news.wire_tag('央行讨论芯片与人工智能'), '大模型')
        self.assertEqual(news.wire_tag('央行调整利率'), '宏观')
        self.assertEqual(news.wire_tag('LPR公布'), '政策')
        self.assertEqual(news.wire_tag('海峡发生事故'), '')

    def test_wire_published_during_fetch_can_alert_next_poll(self):
        def source(key, now, old):
            rows = [news.item(key,'开场','https://example.org/open',self.now.isoformat())]
            if now>self.now:
                at=self.now+timedelta(seconds=21)
                rows.append(news.item(key,'最新消息','https://example.org/new',at.isoformat()))
            return rows, {}
        with patch.object(news,'SOURCES',{'sina':news.SOURCES['sina']}), patch.object(news,'get_source',side_effect=source):
            call=lambda seconds: news.collect(self.now+timedelta(seconds=seconds), (), self.tmp.name)['pending_items']
            for sec in (0,20,22):
                self.assertEqual(call(sec),[])
            self.assertEqual([i['title'] for i in call(40)], ['最新消息'])

    def test_topic_feeds_separate_index_updates_events_and_attribution(self):
        def rss(title, ident):
            return (f'<item><title>{title}</title><guid>{ident}</guid><link>https://example.org/month</link>'
                    '<pubDate>Sat, 28 Nov 2026 01:00:00 GMT</pubDate><source>报社</source></item>')
        data = '<rss><channel>'+rss('11-26 · TTSI $1','d1')+rss('11-27 · TTSI $1 · 模型降价','d2')+rss('11-28 · TTSI $1 · 份额变化','d3')+'</channel></rss>'
        items, info = news.topic_rss('traktoken', data)
        self.assertEqual((len({i['id'] for i in items}),info['retrieved']), (2,3))
        self.assertEqual(items[0]['link_label'], '月度记录')
        self.assertTrue(news.rank(items[0], self.now, set(), self.now.isoformat(), True)[2]['urgent'])
        self.assertFalse(news.rank(items[0], self.now, set(), self.now.isoformat(), False)[2]['urgent'])
        self.assertFalse(news.topic_rss('cnbc_gold',data)[0])
        xml = '<rss><channel>'+rss('Gold price','g1')+'</channel></rss>'
        items, _ = news.topic_rss('google_gold',xml)
        self.assertEqual((items[0]['credit'],items[0]['link_label']), ('报社','聚合页'))
        body = news.rank(items[0], self.now, set(), self.now.isoformat(), False)[2]['body']
        self.assertIn('Google 新闻收录标题', body)
        self.assertEqual(len(news.topic_rss('cnbc_gold',xml)[0]),1)
        xml = '<rss><channel>'+rss('Thank you','w0')+rss('Central bank reserves','w1')+'</channel></rss>'
        self.assertEqual([r['title'] for r in news.topic_rss('wgc', xml)[0]], ['Central bank reserves'])

    def test_source_failure_isolated_and_late_source_baselined(self):
        keys = {key: news.SOURCES[key] for key in ('em', 'ws')}
        def fetch(key, now, old):
            if key == 'ws' and now == self.now:
                raise ValueError('测试断线')
            data = news.item(key, key+'降息', 'https://news.example/'+key, now.isoformat())
            return [data], {'retrieved': 1}
        with patch.object(news, 'SOURCES', keys), patch.object(news, 'get_source', side_effect=fetch):
            initial = news.collect(self.now, set(), self.tmp.name)
            self.assertEqual(initial['coverage']['sources']['ws']['status'], '失败')
            second = news.collect(self.now+timedelta(minutes=2), set(), self.tmp.name)
            self.assertFalse(any(r['urgent'] for r in second['items']))
            self.assertEqual(initial['items'][0]['first_seen'], next(r['first_seen'] for r in second['items'] if r['source']==keys['em'][0]))

    def test_same_headline_syndicated_in_later_poll_has_one_pending_alert(self):
        keys = {key: news.SOURCES[key] for key in ('em', 'ws')}
        def fetch(key, now, old):
            active = (now-self.now).total_seconds() >= (120 if key=='em' else 240)
            title = '央行宣布降息' if active else '开场 '+key
            return [news.item(key, title, 'https://example.org/'+key+str(active), now.isoformat())], {}
        with patch.object(news,'SOURCES',keys), patch.object(news,'get_source',side_effect=fetch):
            call = lambda minute: news.collect(self.now+timedelta(minutes=minute),set(),self.tmp.name)
            self.assertFalse(call(0)['pending_items'])
            first = call(2)['pending_items']
            self.assertEqual(len(first),1)
            self.assertEqual(call(4)['pending_items'],first)

    def test_cninfo_page_rotation_duplicate_id_and_market_filter(self):
        def row(i, code):
            return dict(secCode=code, secName='公司', announcementId=str(i), announcementTime=int(self.now.timestamp()*1000),
                        announcementTitle='重大合同', adjunctUrl=f'finalpage/2026-11-28/{i}.PDF')
        samples = [(81, [row(1, '600000'), row(1, '600000'), row(8, '002281')]), (81, [row(2, '688111')])]
        with patch.object(news, 'announcement_page', side_effect=samples):
            current, fresh = news.refresh('sh', self.now, {})
        got = current['receipt']
        self.assertTrue(fresh)
        self.assertEqual((got['reported_total'],got['retrieved'],got['unique_ids'],got['unique_items'],got['skipped']), (81,4,3,2,1))
        self.assertEqual(got['next_page'],3)
        a, b = current['items']
        self.assertTrue(a['head'])
        self.assertFalse(b['head'])
        self.assertEqual(a['published'],'2026-11-28')
        self.assertTrue(a['url'].endswith('1.PDF'))
        with patch.object(news, 'announcement_page', side_effect=[samples[0], ValueError('timeout')]):
            values, detail = news.announcements('sh', self.now + timedelta(minutes=6), got)
            self.assertIn('翻页失败', detail['detail'])
            self.assertEqual(detail['pages'], [1])
            self.assertEqual(detail['next_page'], 3)
            self.assertTrue(values)

    def test_pending_replays_entire_burst_even_after_source_rotates_or_fails(self):
        def source(key, now, old):
            minute = (now-self.now).total_seconds()/60
            if minute >= 4:
                raise ValueError('断线')
            ids = [0] if minute == 0 else range(1, 36)
            rows = [news.item(key, f'重大合同 {n}', f'https://news.example/{n}', now.isoformat()) for n in ids]
            return rows, {'retrieved': len(rows)}
        with patch.object(news, 'SOURCES', {'em': news.SOURCES['em']}), patch.object(news,'get_source',side_effect=source):
            call = lambda minutes: news.collect(self.now + timedelta(minutes=minutes), set(), self.tmp.name)
            self.assertEqual(call(0)['pending_items'], [])
            new = call(2)
            self.assertEqual(len(new['items']), 30)
            self.assertEqual(len(new['pending_items']), 35)
            pending_ids = {r['id'] for r in new['pending_items']}
            self.assertEqual({r['pending_since'] for r in new['pending_items']}, {(self.now+timedelta(minutes=2)).isoformat()})
            self.assertEqual({r['id'] for r in call(4)['pending_items']}, pending_ids)
            self.assertEqual({r['id'] for r in call(21)['pending_items']}, pending_ids)
            self.assertEqual(call(22)['pending_items'], [])

    def test_bridge_only_rows_preceding_known_head_can_alert(self):
        def record(n):
            return dict(secCode='600001', secName='公司', announcementId=str(n),
                        announcementTime=int(self.now.timestamp()*1000), announcementTitle=f'重大合同 {n}',
                        adjunctUrl=f'finalpage/2026-11-28/{n}.PDF')
        previous = dict(window='2026-11-27~2026-11-28', head_ids=['3','2','1'],
                        rotation_at=self.now.timestamp(), next_page=3, visited_pages=[1,3])
        # The head rolls by more than a page, so fetch page 2 even between background scans.
        with patch.object(news, 'announcement_page', side_effect=[(120,[record(6),record(5)]),
                                                                   (120,[record(4),record(3),record(1)])]):
            rows, detail = news.announcements('sh', self.now+timedelta(minutes=2), previous)
        self.assertEqual([r['head'] for r in rows], [True,True,True,False,False])
        self.assertEqual(detail['pages'],[1,2])
        self.assertEqual(detail['visited_pages'],[1,2,3])
        self.assertEqual(detail['next_page'],3)
        with patch.object(news, 'announcement_page', side_effect=[(120,[record(9)]),(120,[record(8)])]):
            rows, detail = news.announcements('sh', self.now+timedelta(minutes=2), previous)
        self.assertFalse(any(r['head'] for r in rows))
        self.assertIn('新增范围未知',detail['detail'])

    def test_avoids_stale_or_future_and_accepts_watch_suffix(self):
        def scan(key, now, old):
            stock = news.item(key, '公司（002281）披露公告','https://static.cninfo.com.cn/t.PDF','2026-11-28')
            return [stock], {'retrieved':1}
        with patch.object(news,'SOURCES', {'sz':news.SOURCES['sz']}), patch.object(news,'get_source',side_effect=scan):
            result = news.collect(self.now, {'002281.SZ'}, Path(self.tmp.name))
            self.assertIn('命中观察代码 002281',result['items'][0]['body'])
            self.assertIn('仅到日期',result['items'][0]['body'])
        row = news.item('sz','公司公告','https://static.cninfo.com.cn/t.PDF','2026-11-29')
        self.assertIsNone(news.rank(row,self.now,set(),'2026-11-28',False))
        row['published'] = '2026-10-01'
        self.assertIsNone(news.rank(row,self.now,set(),'2026-11-28',False))

    def test_policy_excerpt_is_sourced_from_agency_path(self):
        rows = [{'TITLE':'正式通知','URL':'https://www.gov.cn/zhengce/202611/content_123.htm','DOCRELPUBTIME':'2026-11-28'}]
        body = '<div id="UCAP-CONTENT"><p>官方内容指出，新规定将于下一年度施行，具体日期见附件。</p></div>'
        with patch.object(news, 'fetch', side_effect=[json.dumps(rows).encode(),body.encode()]):
            items, detail = news.get_source('gov',self.now,{})
            self.assertEqual(detail['bodies_read'], 1)
            self.assertTrue(items[0]['original'])
            self.assertIn('官方原文节选',news.rank(items[0],self.now,set(),self.now.isoformat(),False)[2]['body'])


if __name__ == '__main__':
    unittest.main()
