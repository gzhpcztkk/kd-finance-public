import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import monitor
from engine import clock,evaluate
from watch_updates import active_cards,sync_latest


class WatchUpdatesTest(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(monitor,'HOME',self.root))
        self.db=monitor.connect()
        self.addCleanup(self.db.close)
        self.pre=self.root/'docs/trading-plans'
        self.live=self.root/'docs/daily-reviews'
        self.pre.mkdir(parents=True)
        self.live.mkdir()
        self.at=clock('2026-11-30 09:12:00')
        self.card={'code':'603236.SH','name':'移远通信','low':90.92,'high':91.02,'review_below':90.41,'condition':'放量跌破后不能收复则取消'}

    def report(self, folder, name, stamp, cards):
        p=folder/name
        p.write_text('# 研究更新')
        p.with_suffix('.watch.json').write_text(json.dumps(dict(source=str(p.relative_to(self.root)),as_of=stamp,cards=cards)))
        return p

    def test_morning_revision_intraday_snapshot_and_no_hindsight(self):
        self.report(self.pre,'2026-11-30-premarket-news-v2.md','2026-11-29 22:38',[self.card])
        sync_latest(self.db,self.at,self.root)
        first=active_cards(self.db,self.at,[])[0]
        self.assertEqual(clock(first['from']),self.at)
        sync_latest(self.db,self.at,self.root)
        self.assertEqual(self.db.execute('select count(*) from events').fetchone()[0],1)
        doc=self.report(self.live,'2026-11-30-0925-market-targets-v1.md','2026-11-30 09:25',
                        [dict(self.card,low=91,high=92)])
        at=self.at+timedelta(minutes=14)
        sync_latest(self.db,at,self.root)
        second=active_cards(self.db,at,[])[0]
        self.assertNotEqual(first['id'],second['id'])
        monitor.event(self.db,'20261130',first['id'],'buy','旧版本',at+timedelta(minutes=2))
        self.assertFalse(self.db.execute("select 1 from events where kind='buy'").fetchone())
        q=dict(price=91.2,stamp='2026-11-30 09:45:01')
        self.assertEqual(evaluate(second,q,[],clock(q['stamp']),True)[0],'watch')
        self.assertIsNone(evaluate(dict(second,**{'from':'2026-11-30 09:45:02'}),q,[],clock('2026-11-30 09:45:03'),True))
        self.report(self.live,doc.name.replace('0925','0930'),'2026-11-30 09:30',[])
        at=clock('2026-11-30 09:31')
        sync_latest(self.db,at,self.root)
        self.assertEqual(active_cards(self.db,at,[first]),[])

    def test_invalid_card_releases_seat_before_limit(self):
        base=[dict(id=str(i),code=str(i)) for i in range(6)]
        monitor.event(self.db,'20261130','0','invalid','失效',self.at+timedelta(minutes=2))
        self.assertEqual([c['id'] for c in active_cards(self.db,self.at,base)],list('12345'))

    def test_text_only_pauses_until_new_sidecar(self):
        self.report(self.pre,'2026-11-30-premarket-news-v2.md','2026-11-30 09:09',[self.card])
        sync_latest(self.db,self.at,self.root)
        self.assertEqual(len(active_cards(self.db,self.at,[])),1)
        p=self.live/'2026-11-30-0925-market-targets-v2.md'
        p.write_text('# 最新观察')
        at=clock('2026-11-30 09:25:05')
        sync_latest(self.db,at,self.root)
        self.assertFalse(active_cards(self.db,at,[]))
        self.report(self.live,p.name,'2026-11-30 09:25',[self.card])
        sync_latest(self.db,at,self.root)
        self.assertEqual(len(active_cards(self.db,at,[])),1)
