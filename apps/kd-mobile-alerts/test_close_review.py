"""Close evidence must be dated, complete within its declared scope and reproducible."""
import json
import sqlite3
import unittest
from unittest.mock import patch

import close_review as cr
from engine import clock


class ClosingTests(unittest.TestCase):
    def setUp(self):
        self.day = '20261127'
        self.now = clock('2026-11-27 17:00')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""CREATE TABLE cache(key TEXT,value TEXT);
        CREATE TABLE events(day TEXT,card TEXT,kind TEXT,body TEXT);
        CREATE TABLE rounds(slot TEXT PRIMARY KEY,details TEXT);""")
        self.card = dict(day='2026-11-27', id='first', name='甲', code='600001.SH', low=10, high=11, invalidate=9)

    def receipt(self, suffix, data):
        self.db.execute('INSERT INTO rounds VALUES(?,?)', (self.day+suffix, json.dumps(data)))

    def test_preclose_rejected(self):
        with self.assertRaises(ValueError):
            cr.render(self.db,self.day,clock('2026-11-27 14:59'),{})

    def test_source_dates_and_pool_count_are_mandatory_even_when_empty(self):
        for data in ({'tc':0,'pool':[]}, {'qdate':20261126,'tc':0,'pool':[]},
                     {'qdate':20261127,'tc':8,'pool':[]}):
            with self.subTest(data=data), patch.object(cr, '_get', return_value={'rc':0,'data':data}):
                with self.assertRaises((KeyError,ValueError)):
                    cr._pool('DT',self.day)
        with patch.object(cr, '_get', return_value={'rc':0, 'data':{'qdate':20261127,'tc':0,'pool':[]}}):
            self.assertEqual(cr._pool('DT',self.day)['count'],0)
        with patch.object(cr,'_get',return_value={'data':{'code':'000001','market':1,
                'klines':['2026-11-26,1,2,3,4,5,6,7,8,9']}}):
            with self.assertRaises(ValueError):
                cr._index_daily('sh000001',self.day)

    def test_breadth_drops_auction_previous_day_and_missing_rows(self):
        codes = ['sh600001','sh600002','sh600003','sh600004']
        def quote(code, stamp):
            fields = ['']*31
            fields[2:7] = [code[2:],'11','10','10','100']
            fields[30] = stamp
            return 'v_'+code+'="'+'~'.join(fields)+'";'
        raw = ''.join(quote(c,s) for c,s in zip(codes,['20261127150000','20261127145759','20261126150000']))
        with patch.object(cr.public_market,'universe_quotes',return_value={'batches':[raw]}):
            result = cr._breadth(self.day, {'codes':codes,'source':'test'}, self.now)
        self.assertEqual((result['covered'],result['up'],result['missing']), (1,1,3))

    def test_industry_rejects_auction_or_stale_row(self):
        for stamp in ('2026-11-27T14:59:00+08:00', '2026-11-26T15:00:00+08:00'):
            with patch.object(cr,'fetch_industry',return_value=([{'行情时间':stamp}],{'total_rows':1})):
                with self.assertRaises(ValueError):
                    cr._sectors(self.day,self.now)

    def test_sampled_sector_flow_requires_matching_dated_buckets(self):
        match = {'Classify':'BK','Name':'半导体','MktNum':'90','Code':'BK1036'}
        lookup = {'QuotationCodeTable':{'Data':[match]}}
        for day, amount, valid in [('2026-11-27', 30, True), ('2026-11-26', 30, False),
                                   ('2026-11-27', 50, False)]:
            data = {'data':{'code':'BK1036','market':90,'name':'半导体',
                            'klines':[f'{day},{amount},0,0,10,20']}}
            with self.subTest(day=day,amount=amount), patch.object(cr,'_get',side_effect=[lookup,data]):
                if valid:
                    self.assertEqual(cr._sector_day('半导体',self.day)['net_yi'],30/1e8)
                else:
                    with self.assertRaises(ValueError):
                        cr._sector_day('半导体',self.day)

    def test_journal_accepts_card_auction_and_legacy_header_only_for_expected_session_and_code(self):
        from message_detail import card_text
        self.receipt('PRE', {'cards':[self.card]})
        modern = card_text(self.card, 'watch', '核验', {'stamp':'2026-11-27T10:03:04+08:00',
                                                     'price':10.5}, {})
        entries = [
            ('auction','甲 600001.SH｜09:25:03 北京\n报价源价格 10.50 元'),
            ('watch',modern),
            ('research','甲 600001.SH · 2026-11-27T10:05:13+08:00\n触发'),
            ('invalid',modern.replace('600001.SH','600002.SH')),
            ('invalid',modern.replace('11-27','11-26')),
            ('invalid','甲 600001.SH · 2025-11-27T10:06:00'),
            ('risk','甲 600001.SH｜事前观察卡\n核验至 11-27 10:07:00 北京'),
            ('auction','甲 600001.SH｜10:07:00 北京'),
        ]
        self.db.executemany('INSERT INTO events VALUES(?,?,?,?)',
                            [(self.day,'first',k,body) for k,body in entries])
        cards, _, _, errors = cr._journal(self.db,self.day)
        self.assertEqual([entry['as_of'] for entry in cards[0]['events']],
                         ['2026-11-27T09:25:03+08:00','2026-11-27T10:03:04+08:00','2026-11-27T10:05:13+08:00'])
        self.assertEqual(sum(errors.values()),5)

    def test_cards_follow_observed_version_and_events_no_assumed_fills(self):
        self.receipt('PRE',{'cards':[self.card]})
        self.receipt('0930',{'observations':{'600001.SH':{'stamp':'2026-11-27 09:30:01','price':10.2}}})
        self.receipt('1000',{'cards':[dict(self.card,id='second',low=11)],
                             'observations':{'600001.SH':{'stamp':'2026-11-27 10:00:02','price':11.2}}})
        self.receipt('1005',{'observations':{'600001.SH':{'stamp':'2026-11-26 10:05:05','price':999.0}}})
        self.db.executemany('INSERT INTO events VALUES(?,?,?,?)',[
            (self.day,'first','watch','甲 600001.SH · 2026-11-27T09:30:01'),
            (self.day,'first','invalid','甲 600001.SH · 2026-11-27T09:55:01'),
            (self.day,'market','auction','竞价记录'),(self.day,'anything','new_type','未知类型')])
        source_gap = {key:{'error':'offline','source':key} for key in [*cr.INDICES,*cr.POOLS,'breadth','sectors']}
        with patch.object(cr,'_collect',return_value=source_gap):
            body, details = cr.render(self.db,self.day,self.now,{'auction':1,'new_type':1})
        first, second = details['cards']
        self.assertEqual(first['last']['price'],10.2)
        self.assertEqual(second['last']['price'],11.2)
        self.assertIn('09:30 触及关注区 → 09:55 原卡失效',body)
        self.assertIn('收益及胜率不计',body)
        self.assertIn('采样 3/50 轮',body)
        self.assertEqual(details['counts']['new_type'],1)
        json.dumps(details, allow_nan=False)
