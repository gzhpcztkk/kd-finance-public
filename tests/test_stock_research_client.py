"""Regression cases from the 2026-09-07 Shengyang research incident."""

import importlib.util
import sys
import time
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo


class ResearchClientTest(unittest.TestCase):
    def client(self):
        self.assertIsNotNone(importlib.util.find_spec("data_sources.stock_research_client"),
                             "Missing verified single-stock research entry")
        from data_sources import stock_research_client
        return stock_research_client

    def row(self):
        return {"f12": "002580", "f14": "圣阳股份", "f2": 23.09,
                "f6": 1125792642.45, "f62": -40025153.0,
                "f66": -16844931.0, "f72": -23180222.0,
                "f78": -4088576.0, "f84": 44113728.0,
                "f124": 1788751512, "f184": -3.56}

    def now(self):
        return datetime(2026, 9, 7, 11, 25, 15, tzinfo=ZoneInfo("Asia/Shanghai"))

    def test_list_flow_uses_yuan_and_source_timestamp(self):
        got = self.client().parse_fund_flow(self.row(), "002580.SZ", now=self.now())
        self.assertEqual(got["main_net_yuan"], -40025153)
        self.assertEqual(got["as_of"], "2026-09-07T11:25:12+08:00")
        self.assertEqual(got["data_mode"], "live")

    def test_quote_endpoint_field_map_is_not_accepted_as_list_schema(self):
        with self.assertRaises(ValueError):
            self.client().parse_fund_flow(
                {"f57": "002580", "f62": 2, "f124": 0, "f184": 18.1797},
                "002580.SZ", now=self.now())

    def test_invalid_flow_fields_are_rejected(self):
        client = self.client()
        for key, value in [("f62", 2), ("f124", 0), ("f184", 18.18),
                           ("f66", float("nan")), ("f12", "000001"),
                           ("f6", 0), ("f124", 1788755112)]:
            row = self.row(); row[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                client.parse_fund_flow(row, "002580.SZ", now=self.now())

    def test_old_flow_is_not_live(self):
        row = self.row(); row["f124"] -= 3 * 86400
        got = self.client().parse_fund_flow(row, "002580.SZ", now=self.now())
        self.assertEqual(got["data_mode"], "historical")
        self.assertTrue(got["stale"])

    def test_legitimate_zero_flow_is_not_missing(self):
        row = self.row()
        for key in ("f62", "f66", "f72", "f78", "f84", "f184"):
            row[key] = 0
        self.assertEqual(self.client().parse_fund_flow(
            row, "002580.SZ", now=self.now())["main_net_yuan"], 0)

    def test_historical_flow_is_retained_but_never_promoted_to_current(self):
        c = self.client()
        row = self.row()
        row["f124"] -= 3 * 86400
        with patch.object(c, "_get_json", return_value={"rc": 0, "data": {"diff": [row]}}):
            got = c.fetch_fund_flow("002580.SZ", now=self.now())
        self.assertEqual(got["data_mode"], "historical")
        self.assertTrue(got["stale"])
        self.assertIn("latest trading session not verified", got["warnings"][-1])

    def test_weekend_holiday_and_preopen_keep_unverified_history(self):
        c = self.client()
        for now in [datetime(2026, 9, 12, 9), datetime(2026, 9, 14, 8), datetime(2026, 10, 1, 10)]:
            with self.subTest(now=now), patch.object(c, "_get_json", return_value={
                    "rc": 0, "data": {"diff": [self.row()]}}):
                got = c.fetch_fund_flow("002580.SZ", now=now)
            self.assertEqual(got["data_mode"], "historical")
            self.assertFalse(got["latest_session_verified"])

    def test_fund_fetch_uses_list_endpoint_and_fallback(self):
        c = self.client()
        with patch.object(c, "_get_json", side_effect=[ValueError("bad source"),
             {"rc": 0, "data": {"diff": [self.row()]}}]) as get:
            got = c.fetch_fund_flow("002580.SZ", now=self.now())
        self.assertEqual(got["main_net_yuan"], -40025153)
        self.assertIn("ulist.np/get", get.call_args.args[0])
        self.assertEqual(len(got["warnings"]), 1)

    def test_quote_failover_requires_original_symbol_and_market_time(self):
        c = self.client()
        fields = [""] * 38
        for index, value in {2: "002580", 3: "23", 4: "22", 5: "22.2", 30: "20260904150100",
                             33: "24", 34: "21", 36: "300", 37: "69"}.items():
            fields[index] = value
        with patch("data_sources.tushare_client.fetch_realtime_quote", side_effect=RuntimeError), \
             patch.object(c.requests, "Session") as session, patch.object(c, "_now", return_value=self.now()):
            response = session.return_value.__enter__.return_value.get.return_value
            for symbol in ("002580", "002581"):
                fields[2] = symbol
                response.content = ('v_sz002580="' + "~".join(fields) + '";').encode()
                if symbol == "002581":
                    with self.assertRaises(ValueError):
                        c.fetch_quote("002580.SZ")
                    continue
                quote = c.fetch_quote("002580.SZ")
                self.assertEqual(quote["data_mode"], "historical")
                self.assertEqual(quote["amount"], 690000)
                self.assertEqual(quote["as_of"], "2026-09-04T15:01:00+08:00")

    def test_daily_qfq_excludes_unfinished_today(self):
        c = self.client()
        payload = {"data": {"sz002580": {"qfqday": [
            ["2026-09-04", "22.18", "22.66", "24.08", "21.82", "1150412"],
            ["2026-09-07", "22.32", "23.15", "23.28", "22.01", "490000"]]}}}
        with patch.object(c, "_get_json", return_value=payload):
            got = c.fetch_daily_prices("002580.SZ", now=self.now())
        self.assertEqual(len(got["rows"]), 1)
        self.assertEqual(got["as_of"], "2026-09-04")
        self.assertEqual(got["adjustment"], "qfq")
        self.assertEqual(got["rows"][0]["volume_hands"], 1150412)

    def test_daily_does_not_silently_use_unadjusted_data(self):
        c = self.client()
        with patch.object(c, "_get_json", return_value={"data": {"sz002580": {"day": []}}}):
            with self.assertRaises(ValueError):
                c.fetch_daily_prices("002580.SZ", now=self.now())

    def test_bad_daily_ohlc_is_rejected(self):
        c = self.client()
        payload = {"data": {"sz002580": {"qfqday": [
            ["2026-09-04", "22.18", "32.66", "24.08", "21.82", "1150412"]]}}}
        with patch.object(c, "_get_json", return_value=payload):
            with self.assertRaises(ValueError):
                c.fetch_daily_prices("002580.SZ", now=self.now())

    def test_industry_fetch_time_is_not_market_timestamp(self):
        c = self.client()
        import pandas as pd
        frame = pd.DataFrame([{"行业": "电池", "净额(亿)": 18.31}])
        meta = {"fetched_at": "2026-09-07 11:19:28", "source": "Tonghuashun", "stale": False}
        with patch("data_sources.fund_flow_client.industry_fund_flow_with_status", return_value=(frame, meta)):
            got = c.fetch_industry_snapshot()
        self.assertIsNone(got["as_of"])
        self.assertEqual(got["data_mode"], "snapshot_unverified")
        self.assertEqual(got["classification"], "Tonghuashun industry")

    def test_process_timeout_really_returns_and_reaps_child(self):
        c = self.client(); start = time.monotonic()
        got = c.run_bounded([sys.executable, "-c", "import time; time.sleep(30)"], timeout=.1)
        self.assertEqual(got["status"], "timeout")
        self.assertLess(time.monotonic() - start, 3)

    def test_worker_errors_do_not_expose_output(self):
        c = self.client()
        got = c.run_bounded([sys.executable, "-c", "import sys; print('private-token'); sys.exit(1)"], timeout=2)
        self.assertEqual(got["status"], "unavailable")
        self.assertNotIn("private-token", str(got))

    def test_safe_failure_reason_survives_worker_boundary(self):
        c = self.client()
        program = "import sys,json; print(json.dumps({'error_type':'ValueError','attempts':['push2.eastmoney.com: ConnectionError'],'secret':'private-token'})); sys.exit(1)"
        got = c.run_bounded([sys.executable, "-c", program], timeout=2)
        self.assertEqual(got["error_type"], "ValueError")
        self.assertEqual(got["attempts"], ["push2.eastmoney.com: ConnectionError"])
        self.assertNotIn("private-token", str(got))

    def test_snapshot_components_run_independently(self):
        c = self.client(); start = time.monotonic()
        def fake(*args, **kwargs):
            time.sleep(.1)
            return {"status": "ok"}
        with patch.object(c, "run_bounded", side_effect=fake):
            got = c.fetch_snapshot("002580.SZ", timeout=2)
        self.assertEqual(set(got["components"]), {"quote", "prices", "fund_flow", "industry"})
        self.assertLess(time.monotonic() - start, .35)

    def test_symbol_validation(self):
        c = self.client()
        for value in ["../../file", "002580", "002580.SH;echo", "not-a-stock"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                c.fetch_snapshot(value)


if __name__ == "__main__":
    unittest.main()
