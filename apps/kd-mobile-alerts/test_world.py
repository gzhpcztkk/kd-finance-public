import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import focus
import monitor as m
import world
from engine import clock
from message_detail import plan_text, push_content


class WorldTests(TestCase):
    def setUp(self):
        home=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(m,'HOME',home))
        self.db=m.connect()
        self.addCleanup(self.db.close)
        self.t=clock('2026-11-27 10:00')
        self.enterContext(patch.object(m,'now',return_value=self.t))

    def prices(self, price, minutes, state='fresh'):
        at=self.t+timedelta(minutes=minutes)
        row=dict(code='x',name='样例',source='test',price=price,stamp=at.isoformat(),state=state)
        world.market_events(self.db,{'rows':[row]},at)

    def test_rolling_window_survives_oldest_expiring(self):
        self.prices(100,0);self.prices(100.4,14);self.prices(101.1,16);self.prices(101.1,16)
        self.assertEqual(self.db.execute('select count(*) from events').fetchone()[0],1)

    def test_closed_market_not_pushed(self):
        self.prices(100,0);self.prices(110,1,'last')
        self.assertEqual(self.db.execute('select count(*) from events').fetchone()[0],0)

    def test_news_split_and_durable_idempotence(self):
        items=[dict(id=str(i),title='标题'+str(i),body='待核',source='样例',published='2026-11-27',pending_since=self.t.isoformat()) for i in range(6)]
        world.news_events(self.db,dict(items=items,pending_items=[],coverage={}),self.t)
        packet=dict(items=items,pending_items=items,coverage={})
        world.news_events(self.db,packet,self.t);world.news_events(self.db,packet,self.t)
        bodies=[r[0] for r in self.db.execute('select body from events')]
        self.assertEqual(len(bodies),2)
        self.assertTrue(all(any(i['title'] in b for b in bodies) for i in items))

    def test_uncertain_gateway_is_not_reposted(self):
        (m.HOME/'device.key').write_text('example')
        m.event(self.db,'day','card','watch','sample',self.t+timedelta(minutes=1))
        with patch.object(m,'send',side_effect=m.requests.ReadTimeout) as sender:
            with self.assertRaises(m.requests.ReadTimeout):m.dispatch(self.db)
            m.dispatch(self.db)
        self.assertEqual(sender.call_count,1)
        self.assertEqual(self.db.execute('select state from delivery_attempts').fetchone()[0],'unknown')

    def test_wire_batch_order_and_separate_subjects(self):
        items=[dict(id=str(i), title=f'稿件{i}', body='详情', source='测试', published=(self.t+timedelta(seconds=i)).isoformat(),
                    pending_since=self.t.isoformat(), rolling_wire=i>0,wire_tag='新能源' if i==2 else '') for i in range(3)]
        world.news_events(self.db,dict(items=items,pending_items=[],coverage={}),self.t)
        world.news_events(self.db,dict(items=items,pending_items=items,coverage={}),self.t)
        titles=dict(self.db.execute('select title,body from events'))
        self.assertIn('市场消息 · 稿件0',titles)
        body=titles['7×24 快讯 · 【新能源】稿件2']
        self.assertLess(body.index('稿件2'),body.index('稿件1'))

    def test_full_wire_window_catchup_and_retry(self):
        window=[dict(id=str(i),title=f'标题{i}',published=self.t.isoformat(),url=f'https://example.org/{i}',
                     wire_tag='',link_label='快讯原页') for i in range(60)]
        packet=dict(items=[],pending_items=[],wire_window=window,wire_source='sina',
                    coverage={'sources':{'sina':{'source':'新浪财经7×24'}}})
        world.news_events(self.db,packet,self.t)
        self.assertEqual(packet['wire_reconciliation']['added'],60)
        self.assertEqual(self.db.execute('select count(*) from events').fetchone()[0],3)
        world.news_events(self.db,packet,self.t+timedelta(seconds=20))
        self.assertEqual(packet['wire_reconciliation']['added'],0)
        ids=[r[0] for r in self.db.execute('select id from events order by rowid')]
        with self.db:
            self.db.execute('update events set delivered=? where id=?',(self.t.isoformat(),ids[0]))
            self.db.execute("insert into delivery_attempts values(?,?,'unknown')",(ids[1],self.t.isoformat()))
        world.news_events(self.db,packet,self.t+timedelta(hours=3))
        self.assertEqual(packet['wire_reconciliation']['added'],20)
        self.assertEqual(self.db.execute('select count(*) from events').fetchone()[0],3)

    def test_focus_sees_fallback_cards(self):
        at=clock('2026-11-30 09:19')
        with patch.object(m,'now',return_value=at),patch.object(m,'sessions',return_value=['20261130']),patch.object(m,'book',return_value=None):
            result=focus.run(self.db,at)
        self.assertEqual(result['requested'],2)
        self.assertEqual(result['phase'],'开盘竞价')

    def test_only_explicit_source_url_renders_as_link(self):
        content,mode=push_content('消息 <sample>\n原文 https://www.csrc.gov.cn/a/b.html')
        self.assertEqual(mode,'markdown')
        self.assertIn('查看原文',content)
        self.assertIn('&lt;sample&gt;',content)

    def test_plan_preserves_volume_based_invalidation(self):
        cards=json.loads((m.HERE/'seed.json').read_text())
        body=plan_text({'cards':cards},self.t)
        self.assertIn('1.5 倍',body)
        self.assertIn('89.00',body)
        self.assertIn('签约',body)
