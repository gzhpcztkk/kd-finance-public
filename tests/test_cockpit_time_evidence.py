import unittest
from copy import deepcopy
from tests.test_cockpit_breadth import NOW,CAL

class EvidenceTests(unittest.TestCase):
    def test_pool_date_is_verified_but_never_invented_close_time(self):
        from a_share_cockpit.market_time import apply_time_evidence
        part={'asOf':'20261023','dataMode':'snapshot_unverified','timeEvidence':{'precision':'trading_day','field':'qdate','value':'20261023','basis':'pool_date'},'rows':[]}
        apply_time_evidence(part,NOW,CAL)
        self.assertEqual(part['dataMode'],'session_date_verified')
        self.assertEqual(part['asOf'],'20261023')
        self.assertIsNone(part['stale'])

    def test_daily_field_and_calendar_required_and_rechecked(self):
        from a_share_cockpit.market_time import apply_time_evidence
        base={'asOf':'20261023','dataMode':'daily_close','rows':[], 'timeEvidence':{'precision':'trading_day','field':'trade_date','value':'20261023','basis':'published_daily_dataset'}}
        good=deepcopy(base);apply_time_evidence(good,NOW,CAL)
        self.assertEqual(good['dataMode'],'daily_close')
        for cal in ({},{**CAL,'date':'20261024'}):
            part=deepcopy(base);apply_time_evidence(part,NOW,cal)
            self.assertEqual(part['dataMode'],'snapshot_unverified')
        old=deepcopy(base);old['asOf']='20261022';old['timeEvidence']['value']='20261022'
        apply_time_evidence(old,NOW,CAL)
        self.assertEqual(old['dataMode'],'historical_daily')
        bad=deepcopy(base);bad['timeEvidence']['value']='20261024'
        apply_time_evidence(bad,NOW,CAL)
        self.assertEqual(bad['dataMode'],'snapshot_unverified')

    def test_cached_failure_is_never_promoted_by_time_evidence(self):
        from a_share_cockpit.market_time import apply_time_evidence
        part={'dataMode':'cached_stale','stale':True,'asOf':'20261023','timeEvidence':{'precision':'trading_day','field':'qdate','value':'20261023','basis':'pool_date'}}
        apply_time_evidence(part,NOW,CAL)
        self.assertEqual(part['dataMode'],'cached_stale')
