import unittest
from unittest.mock import patch

from data_sources.tushare_client import (
    fetch_realtime_index_snapshot,
    fetch_realtime_minutes,
    fetch_realtime_quote,
    fetch_stock_minutes,
)


def payload(fields, items):
    return {"code": 0, "data": {"fields": fields, "items": items}}


class TushareRealtimeGuardTest(unittest.TestCase):
    @patch("data_sources.tushare_client.query_via_curl")
    def test_realtime_quote_marks_snapshot_source(self, query):
        query.return_value = payload(
            ["ts_code", "close"], [["002881.SZ", 35.67]]
        )

        quote = fetch_realtime_quote("002881.SZ")

        self.assertEqual(quote["close"], 35.67)
        self.assertEqual(quote["source"], "Tushare rt_k realtime snapshot")
        self.assertIn("fetched_at", quote)

    @patch("data_sources.tushare_client.query_via_curl")
    def test_minutes_rejects_previous_day_cache(self, query):
        query.return_value = payload(
            ["ts_code", "trade_time", "close"],
            [["002881.SZ", "2026-07-14 15:00:00", 35.78]],
        )

        with self.assertRaisesRegex(RuntimeError, "Do not use it as live minutes"):
            fetch_stock_minutes(
                "002881.SZ",
                start_date="2026-07-15 09:00:00",
                end_date="2026-07-15 11:30:00",
            )

    @patch("data_sources.tushare_client.query_via_curl")
    def test_minutes_accepts_same_day_rows(self, query):
        query.return_value = payload(
            ["ts_code", "trade_time", "close"],
            [
                ["002881.SZ", "2026-07-15 09:30:00", 35.7],
                ["002881.SZ", "2026-07-14 15:00:00", 35.78],
            ],
        )

        rows = fetch_stock_minutes(
            "002881.SZ",
            start_date="2026-07-15 09:00:00",
            end_date="2026-07-15 11:30:00",
        )

        self.assertEqual(rows, [{"ts_code": "002881.SZ", "trade_time": "2026-07-15 09:30:00", "close": 35.7}])

    @patch("data_sources.tushare_client.query_via_curl")
    def test_realtime_minutes_accepts_current_session(self, query):
        query.return_value = payload(
            ["ts_code", "time", "close"],
            [["002881.SZ", "2026-07-15 09:31:00", 35.72]],
        )

        rows = fetch_realtime_minutes("002881.SZ", trade_date="2026-07-15")

        self.assertEqual(rows[0]["time"], "2026-07-15 09:31:00")
        query.assert_called_once_with(
            "rt_min", {"ts_code": "002881.SZ", "freq": "1MIN"}
        )

    @patch("data_sources.tushare_client.query_via_curl")
    def test_realtime_minutes_rejects_stale_session(self, query):
        query.return_value = payload(
            ["ts_code", "time", "close"],
            [["002881.SZ", "2026-07-14 15:00:00", 35.78]],
        )

        with self.assertRaisesRegex(RuntimeError, "Do not use it as live minutes"):
            fetch_realtime_minutes("002881.SZ", trade_date="2026-07-15")

    @patch("data_sources.tushare_client.query_via_curl")
    def test_index_snapshot_uses_current_minute_bars_not_rt_k(self, query):
        query.return_value = payload(
            ["ts_code", "time", "open", "high", "low", "close"],
            [
                ["000001.SH", "2026-07-15 09:31:00", 3500, 3502, 3498, 3501],
                ["000001.SH", "2026-07-15 09:30:00", 3499, 3501, 3497, 3500],
            ],
        )

        snapshot = fetch_realtime_index_snapshot(
            "000001.SH", trade_date="2026-07-15"
        )

        self.assertEqual(snapshot["open"], 3499.0)
        self.assertEqual(snapshot["high"], 3502.0)
        self.assertEqual(snapshot["low"], 3497.0)
        self.assertEqual(snapshot["close"], 3501.0)
        self.assertEqual(snapshot["bar_time"], "2026-07-15 09:31:00")
        query.assert_called_once_with(
            "rt_min", {"ts_code": "000001.SH", "freq": "1MIN"}
        )


if __name__ == "__main__":
    unittest.main()
