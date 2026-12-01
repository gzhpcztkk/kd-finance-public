import json
import subprocess
import unittest
from datetime import datetime
from unittest.mock import patch
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from data_sources import stock_research_client as research
from scripts import official_announcement_verify as announcements


class AnnouncementRepairTest(unittest.TestCase):
    def response(self, payload):
        return subprocess.CompletedProcess([], 0, json.dumps(payload), "")

    def row(self, ident="a"):
        return {"secCode": "300687", "announcementId": ident,
                "announcementTime": 1792425600000,
                "announcementTitle": "合同", "adjunctUrl": "finalpage/2026-10-20/a.PDF"}

    def test_resolves_org_id_and_fetches_all_pages(self):
        calls = []
        def request(command, **kwargs):
            calls.append(command)
            if "https://www.cninfo.com.cn/new/data/szse_stock.json" in command:
                return self.response({"stockList": [{"code": "300687", "orgId": "org1"}]})
            flag = "--data" if "--data" in command else "-d"
            form = parse_qs(command[command.index(flag) + 1])
            # Bare code is the real regression: a valid but false empty result.
            if form.get("stock") != ["300687,org1"]:
                return self.response({"totalAnnouncement": 0, "announcements": []})
            page = int(form["pageNum"][0])
            rows = [self.row(str(i)) for i in range(30)] if page == 1 else [self.row("30")]
            return self.response({"totalAnnouncement": 31, "announcements": rows,
                                  "hasMore": page == 1, "totalpages": 2})
        with patch.object(announcements.subprocess, "run", side_effect=request):
            result = announcements.request_announcements("300687", "2026-10-19", "2026-10-21")
        self.assertEqual(result["announcement_count"], 31)
        self.assertTrue(result["coverage_complete"])

    def test_error_json_is_not_no_announcements(self):
        with patch.object(announcements.subprocess, "run",
                          return_value=self.response({"error": "blocked"})):
            result = announcements.request_announcements("300687", "2026-10-19", "2026-10-21")
        self.assertEqual(result["status"], "source_failed")

    def test_malformed_entries_fail_without_echoing_response(self):
        directory = {"stockList": [{"code": "300687", "orgId": "org1"}]}
        for payloads in [
            [{"stockList": [None]}],
            [directory, {"totalAnnouncement": 1, "announcements": [None]}],
            [directory, {"totalAnnouncement": 1, "announcements":
                         [{**self.row(), "announcementTime": "PRIVATE_RESPONSE_SENTINEL"}]}],
        ]:
            with self.subTest(payloads=payloads), \
                 patch.object(announcements, "_request_json", side_effect=payloads):
                result = announcements.request_announcements("300687", "2026-10-19", "2026-10-21")
            self.assertEqual(result["status"], "source_failed")
            self.assertNotIn("PRIVATE_RESPONSE_SENTINEL", json.dumps(result))

    def test_repeated_pages_are_incomplete(self):
        def request(command, **kwargs):
            if "https://www.cninfo.com.cn/new/data/szse_stock.json" in command:
                return self.response({"stockList": [{"code": "300687", "orgId": "org1"}]})
            return self.response({"totalAnnouncement": 31, "announcements":
                                  [self.row(str(i)) for i in range(30)],
                                  "hasMore": True, "totalpages": 2})
        with patch.object(announcements.subprocess, "run", side_effect=request):
            result = announcements.request_announcements("300687", "2026-10-19", "2026-10-21")
        self.assertFalse(result.get("coverage_complete", True))
        self.assertNotEqual(result["status"], "verified_no_new_announcement")


class DailyFlowRepairTest(unittest.TestCase):
    def query(self, api, params=None, fields=""):
        rows = {
            "trade_cal": [
                {"cal_date": "20261020", "is_open": 1},
                {"cal_date": "20261021", "is_open": 1}],
            "moneyflow_dc": [{"ts_code": "603236.SH", "trade_date": "20261020",
                             "name": "移远通信", "close": 76.11,
                             "net_amount": 34726.58, "net_amount_rate": 15.85,
                             "buy_elg_amount": 28783.34, "buy_lg_amount": 5943.23}],
            "daily": [{"ts_code": "603236.SH", "trade_date": "20261020",
                       "close": 76.11, "amount": 2191521.554}],
        }[api]
        return {"code": 0, "data": {"fields": list(rows[0]),
                                  "items": [list(r.values()) for r in rows]}}

    def fetch(self, hour=2, query=None):
        with patch.object(research, "_get_json", side_effect=research.requests.ConnectionError), \
             patch("data_sources.tushare_client.query_via_curl", side_effect=query or self.query):
            return research.fetch_fund_flow(
                "603236.SH", now=datetime(2026, 10, 21, hour, tzinfo=ZoneInfo("Asia/Shanghai")))

    def test_direct_outage_recovers_dated_close_and_converts_units(self):
        got = self.fetch()
        self.assertAlmostEqual(got["main_net_yuan"], 347265800)
        self.assertAlmostEqual(got["turnover_yuan"], 2191521554)
        self.assertEqual(got["as_of"], "2026-10-20")
        self.assertEqual(got["data_mode"], "latest_close")
        self.assertTrue(got["latest_session_verified"])
        self.assertFalse(got["stale"])

    def test_previous_day_close_is_not_current_intraday_flow(self):
        got = self.fetch(hour=10)
        self.assertEqual(got["data_mode"], "historical")
        self.assertTrue(got["stale"])
        self.assertFalse(got["latest_session_verified"])

    def test_wrong_symbol_or_date_or_bad_math_rejected(self):
        for field, value in [("ts_code", "000001.SZ"), ("trade_date", "20261019"),
                             ("net_amount", 2), ("net_amount_rate", 50)]:
            def query(api, params=None, fields="", field=field, value=value):
                payload = self.query(api, params, fields)
                if api == "moneyflow_dc":
                    payload["data"]["items"][0][payload["data"]["fields"].index(field)] = value
                return payload
            with self.subTest(field=field), self.assertRaises(research.ResearchDataUnavailable):
                self.fetch(query=query)


if __name__ == "__main__":
    unittest.main()
