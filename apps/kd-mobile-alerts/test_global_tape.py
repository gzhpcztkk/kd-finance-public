import unittest
from datetime import datetime
from unittest.mock import patch

import global_tape as tape


def tencent_quote(symbol, price, previous, clock):
    fields = [""] * 31
    fields[2:5] = [symbol, str(price), str(previous)]
    fields[30] = clock
    return "~".join(fields)


def snapshot(when, tencent=None, sina=None):
    data = {"腾讯": tencent or {}, "新浪": sina or {}}
    with patch.object(tape, "_batch", side_effect=data.get):
        result = tape.collect(datetime.fromisoformat(when))
    return {row["code"]: row for row in result["rows"]}, result["coverage"]


class TapeTest(unittest.TestCase):
    def test_weekend_distinguishes_new_york_friday_night(self):
        payload = {"us.INX": tencent_quote(".INX", 105, 100, "2026-11-20 15:55:00")}
        rows, _ = snapshot("2026-11-21T04:55:20+08:00", payload)
        self.assertEqual(rows["SPX"]["state"], "fresh")
        self.assertEqual(rows["SPX"]["change_pct"], 5)
        self.assertTrue(rows["SPX"]["stamp"].endswith("-05:00"))
        rows, coverage = snapshot("2026-11-21T20:00:00+08:00", payload)
        self.assertEqual(rows["SPX"]["state"], "last")
        self.assertEqual(set(coverage["phase"].values()), {"weekend"})

    def test_age_lunch_and_future_rejection(self):
        quote = tencent_quote("000001", 3300, 3000, "20261127112950")
        for clock, state in [("11:29:55", "fresh"), ("11:30:01", "last"),
                             ("13:01:00", "last"), ("11:29:49", "unverified")]:
            with self.subTest(clock=clock):
                rows, _ = snapshot("2026-11-27T" + clock, {"sh000001": quote})
                self.assertEqual(rows["000001.SH"]["state"], state)

    def test_thanksgiving_closed_and_black_friday_early_close(self):
        for day, hm in [("26", "10:10"), ("27", "13:38")]:
            when = f"2026-11-{day} {hm}:05"
            rows, _ = snapshot(when + "-05:00", {"us.INX": tencent_quote(".INX", 110, 100, when)})
            self.assertEqual(rows["SPX"]["state"], "last")

    def test_sina_us_uses_venue_clock_over_publication_timestamp(self):
        fields = [""] * 30
        fields[1], fields[3] = "103", "2026-11-18 06:00:20"
        fields[25], fields[26], fields[29] = "Nov 17 03:15PM EST", "100", "2026"
        rows, _ = snapshot("2026-11-18 06:00:40+08:00", sina={"gb_ixic": ",".join(fields)})
        self.assertEqual(rows["IXIC"]["stamp"], "2026-11-17T15:15:00-05:00")
        self.assertEqual(rows["IXIC"]["state"], "last")

    def test_verified_fallback_and_malformed_symbol_isolation(self):
        bad = tencent_quote("399006", 100, 99, "20261127103600")
        good = [""] * 32
        good[2], good[3], good[30], good[31] = "100", "102", "2026-11-27", "10:35:50"
        rows, coverage = snapshot("2026-11-27T10:36:00+08:00", {"sh000001": bad},
                                  {"sh000001": ",".join(good), "hf_GC": "NaN"})
        self.assertEqual(rows["000001.SH"]["source"], "新浪")
        self.assertEqual(coverage["sources"], {"腾讯": 0, "新浪": 1})
        self.assertEqual(coverage["unverified"], 10)
        self.assertIsNone(rows["GC.CFD"]["stamp"])

    def test_fx_and_cfd_reopen_and_break(self):
        fx = "06:02:30,7,7,7,0,6.98,7,7,7,离岸人民币,0.29,0.02,,,,,,2026-07-06"
        gc = "3200,,3190,3201,3250,3120,06:02:30,3100,3150,0,0,0,2026-07-06,黄金"
        rows, _ = snapshot("2026-07-06 06:03:00+08:00", sina={"fx_susdcnh": fx, "hf_GC": gc})
        self.assertEqual(rows["USDCNH"]["state"], "fresh")
        self.assertEqual(rows["USDCNH"]["change_pct"], 0.29)
        self.assertEqual(rows["GC.CFD"]["state"], "fresh")
        self.assertEqual(tape.phase("CFD", datetime.fromisoformat("2026-07-07 05:20:00+08:00")), "daily_break")

    def test_asian_exchange_holiday_and_half_day(self):
        cases = [("A", "2026-10-05 10:30", "holiday"), ("HK", "2026-12-25 10:30", "holiday"),
                 ("HK", "2026-12-24 12:05", "open_window"), ("HK", "2026-12-24 14:00", "outside_session")]
        for market, time, expected in cases:
            self.assertEqual(tape.phase(market, datetime.fromisoformat(time).replace(tzinfo=tape.CN)), expected)

    def test_no_data_returns_complete_coverage(self):
        rows, coverage = snapshot("2026-11-27T10:00:00")
        self.assertEqual(set(rows), set(coverage["missing"]))
        self.assertEqual(coverage["unverified"], 11)


if __name__ == "__main__":
    unittest.main()
