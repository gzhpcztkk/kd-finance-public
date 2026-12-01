import unittest
from unittest.mock import patch

from data_sources.realtime_breadth_client import fetch_a_share_breadth_tencent
from data_sources.tencent_quote_client import TencentQuote


class RealtimeBreadthClientTest(unittest.TestCase):
    @patch("data_sources.realtime_breadth_client.fetch_quotes_batched")
    @patch("data_sources.realtime_breadth_client.query_via_curl")
    def test_summarizes_live_quotes_and_requires_complete_coverage(self, query, quotes):
        query.return_value = {
            "data": {"fields": ["ts_code"], "items": [["000001.SZ"], ["600001.SH"]]}
        }
        quotes.return_value = (
            {
                "000001.SZ": TencentQuote("000001.SZ", "甲", 11.0, 10.0),
                "600001.SH": TencentQuote("600001.SH", "乙", 9.0, 10.0),
            },
            [],
        )

        payload = fetch_a_share_breadth_tencent("20260724").to_dict()

        self.assertEqual(payload["covered"], 2)
        self.assertEqual(payload["up"], 1)
        self.assertEqual(payload["down"], 1)
        self.assertTrue(payload["coverage_complete"])


if __name__ == "__main__":
    unittest.main()
