import unittest

from data_sources.eastmoney_breadth_client import summarize_rows


class EastmoneyBreadthClientTest(unittest.TestCase):
    def test_zero_volume_and_prelisting_are_separate_from_flat(self):
        rows = [{"f12": code, "f2": price, "f3": 0, "f5": volume, "f26": listing}
                for code, price, volume, listing in [
                    ("600001", 10, 100, 20200101), ("600002", 10, 0, 20200101),
                    ("600003", "-", "-", "-")]]
        result = summarize_rows(rows, total=3)
        self.assertEqual((result.total, result.covered, result.flat, result.excluded_unlisted),
                         (2, 1, 1, 1))

    def test_summarize_rows_filters_invalid_and_deduplicates_codes(self):
        rows = [
            {"f12": "600001", "f2": 10.0, "f3": 1.2},
            {"f12": "000001", "f2": 8.0, "f3": -2.1},
            {"f12": "300001", "f2": 5.0, "f3": 0.0},
            {"f12": "600001", "f2": 11.0, "f3": 3.0},
            {"f12": "INVALID", "f2": 9.0, "f3": 5.0},
            {"f12": "830001", "f2": 0.0, "f3": 8.0},
        ]

        breadth = summarize_rows(rows, total=5)

        self.assertEqual(breadth.covered, 3)
        self.assertEqual(breadth.up, 1)
        self.assertEqual(breadth.down, 1)
        self.assertEqual(breadth.flat, 1)
        # 覆盖完整看分页原始代码是否齐全；可交易A股会再过滤无效报价。
        self.assertTrue(breadth.coverage_complete)


if __name__ == "__main__":
    unittest.main()
