from datetime import datetime
import unittest
from unittest.mock import patch

import pandas as pd

from stock_selector.risk import calculate_position_size
from stock_selector import server
from stock_selector.server import build_scan_response


class ServerTest(unittest.TestCase):
    def test_fund_flow_response_uses_verified_local_source_and_sorts_net_inflow(self):
        self.assertTrue(hasattr(server, "build_fund_flow_response"))
        frame = pd.DataFrame(
            [
                {"行业": "半导体", "涨跌幅": "-1.61%", "净额(亿)": -150.08},
                {"行业": "工业金属", "涨跌幅": "1.14%", "净额(亿)": 14.77},
                {"行业": "农化制品", "涨跌幅": "2.90%", "净额(亿)": 11.80},
            ]
        )
        metadata = {
            "source": "Tonghuashun",
            "fetched_at": "2026-08-31 10:00:00",
            "endpoint": "https://example.test/pages-1-2",
            "stale": False,
        }

        with patch(
            "data_sources.fund_flow_client.industry_fund_flow_with_status",
            return_value=(frame, metadata),
        ):
            payload = server.build_fund_flow_response(
                now=datetime(2026, 8, 31, 10, 0),
                limit=2,
            )

        self.assertEqual(payload["data_mode"], "snapshot_unverified")
        self.assertEqual(payload["source"], "Tonghuashun")
        self.assertFalse(payload["stale"])
        self.assertEqual(payload["total_rows"], 3)
        self.assertEqual([item["行业"] for item in payload["items"]], ["工业金属", "农化制品"])

    def test_scan_response_shape(self):
        payload = build_scan_response(write_record=False)
        self.assertIn("generated_at", payload)
        self.assertIn("summary", payload)
        self.assertIn("candidates", payload)
        self.assertGreater(len(payload["candidates"]), 0)
        self.assertIn(payload["data_mode"], ["live", "delayed", "sample"])
        self.assertIn("watchlist_size", payload)
        self.assertIn("simulation", payload)

    def test_position_size_respects_single_stock_cap(self):
        result = calculate_position_size(
            capital=100_000,
            risk_percent=2,
            entry_price=20,
            stop_price=18,
        )
        self.assertEqual(result.shares, 500)
        self.assertEqual(result.position_value, 10_000)
        self.assertTrue(result.capped_by_single_stock_rule)


if __name__ == "__main__":
    unittest.main()
