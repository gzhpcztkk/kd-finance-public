import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stock_selector.market_discovery import (
    DiscoveredStock,
    filter_discovered_stocks,
    normalize_a_share_code,
    parse_limit_up_csv,
)
from stock_selector.watchlist import merge_watchlist_candidates


class WatchlistDiscoveryTest(unittest.TestCase):
    def test_normalize_a_share_code(self):
        self.assertEqual(normalize_a_share_code("002575"), "002575.SZ")
        self.assertEqual(normalize_a_share_code("600198"), "600198.SH")

    def test_filter_discovered_stocks_keeps_tradeable_candidates(self):
        result = filter_discovered_stocks(
            [
                DiscoveredStock("002575.SZ", "群兴玩具", "文娱用品", 6.17, 330_000_000, 9.5),
                DiscoveredStock("688207.SH", "格灵深瞳", "IT服务", 20.93, 790_000_000, 16, board="star"),
                DiscoveredStock("002636.SZ", "金安国纪", "元件", 70.38, 940_000_000, 1.8),
            ]
        )
        self.assertEqual(result, [{"code": "002575.SZ", "name": "群兴玩具", "sector": "文娱用品"}])

    def test_parse_limit_up_csv(self):
        output = """# 涨停股池
代码,名称,涨跌幅,最新价,成交额,换手率,封板资金,首次封板时间,最后封板时间,炸板次数,涨停统计,连板数,所属行业
002575,群兴玩具,9.98,6.17,336359184,9.55,186538844,095945,095945,0,1/1,1,文娱用品
688207,格灵深瞳,20.01,20.93,795126864,16.01,160666633,102942,103018,1,2/2,2,IT服务Ⅱ
"""
        stocks = parse_limit_up_csv(output)
        self.assertEqual(stocks[0].code, "002575.SZ")
        self.assertEqual(stocks[0].name, "群兴玩具")
        self.assertEqual(stocks[1].board, "star")

    def test_merge_watchlist_candidates_appends_unique_items(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchlist.json"
            with patch("stock_selector.watchlist.WATCHLIST_PATH", path):
                merge_watchlist_candidates(
                    [
                        {"code": "002575.SZ", "name": "群兴玩具", "sector": "文娱用品"},
                        {"code": "002575.SZ", "name": "群兴玩具", "sector": "文娱用品"},
                    ]
                )
                updated = merge_watchlist_candidates(
                    [{"code": "600198.SH", "name": "大唐电信", "sector": "通信设备"}]
                )
        self.assertEqual(
            updated,
            [
                ("002575.SZ", "群兴玩具", "文娱用品"),
                ("600198.SH", "大唐电信", "通信设备"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
