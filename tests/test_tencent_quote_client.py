import unittest

from data_sources.tencent_quote_client import parse_quotes, to_tencent_symbol


class TencentQuoteClientTest(unittest.TestCase):
    def test_to_tencent_symbol(self):
        self.assertEqual(to_tencent_symbol("600031.SH"), "sh600031")
        self.assertEqual(to_tencent_symbol("000001.SZ"), "sz000001")

    def test_parse_quotes(self):
        quotes = parse_quotes('v_sh600031="51~三一重工~600031~20.50~20.00~0~0";\n')
        quote = quotes["600031.SH"]
        self.assertEqual(quote.name, "三一重工")
        self.assertEqual(quote.price, 20.50)
        self.assertEqual(quote.previous_close, 20.00)


if __name__ == "__main__":
    unittest.main()
