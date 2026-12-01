import subprocess
import unittest

from stock_selector.data_health import (
    DataSourceCheck,
    build_daily_review_data_health,
    summarize_checks,
)


def completed(stdout: str = "", stderr: str = "", returncode: int = 0):
    return subprocess.CompletedProcess(
        args=["mock"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


class DataHealthTest(unittest.TestCase):
    def test_summarize_checks_marks_partial_when_required_source_missing(self):
        payload = summarize_checks(
            [
                DataSourceCheck("指数", "指数复盘", "ok", "mock", "ok", "fallback"),
                DataSourceCheck("行业资金", "板块资金", "missing", "mock", "fail", "fallback"),
            ]
        )

        self.assertEqual(payload["overall"], "partial")
        self.assertEqual(payload["missing_required_for"], ["板块资金"])

    def test_daily_review_health_uses_runner_results(self):
        responses = iter(
            [
                completed("v_sh000001=\"...\""),
                completed("涨停池 count=89 details=89"),
                completed("跌停池 count=15 details=15"),
                completed("炸板池 count=62 details=62"),
                completed("", stderr="ProxyError", returncode=1),
                completed("{'coverage_complete': True}"),
            ]
        )

        def runner(*args, **kwargs):
            return next(responses)

        payload = build_daily_review_data_health(runner=runner)

        self.assertEqual(payload["overall"], "partial")
        checks = payload["checks"]
        self.assertEqual(checks[0]["status"], "ok")
        self.assertEqual(checks[4]["name"], "行业资金流")
        self.assertEqual(checks[4]["status"], "missing")
        self.assertEqual(checks[5]["name"], "全A市场广度")
        self.assertEqual(checks[5]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
