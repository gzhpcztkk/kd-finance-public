from datetime import datetime
from unittest import TestCase
from unittest.mock import MagicMock, patch

from data_sources import dated_industry as source


class DatedIndustryTest(TestCase):
    def fetch(self, rows, total=None):
        session = MagicMock()
        session.get.return_value.json.return_value = {
            "rc": 0, "data": {"total": len(rows) if total is None else total, "diff": rows}}
        with patch.object(source, "datetime", wraps=datetime) as clock, patch.object(
            source.requests, "Session"
        ) as factory, patch.object(
            source, "szse_calendar_rows", side_effect=ValueError
        ):
            clock.now.return_value = datetime(2026, 11, 7, tzinfo=source.SHANGHAI)
            factory.return_value.__enter__.return_value = session
            return source.fetch_industry()

    def test_f124_survives_calendar_outage_without_implied_freshness(self):
        row = {"f12": "BK0420", "f14": "航空机场", "f3": -0.88, "f62": -200000000,
               "f66": -150000000, "f72": -50000000, "f124": 1793950770}
        rows, meta = self.fetch([row])
        self.assertEqual(rows[0]["净额(亿)"], -2)
        self.assertEqual(meta["as_of"], "2026-11-06T15:39:30+08:00")
        self.assertEqual(meta["data_mode"], "snapshot_unverified")
        for batch, total in (([row], 128), ([row, row], 2),
                             ([row, {**row, "f12": "BK0421", "f124": row["f124"]-86400}], 2),
                             ([{**row, "f62": 0}], 1)):
            with self.subTest(total=total), self.assertRaises(ValueError):
                self.fetch(batch, total)
