import unittest

from stock_selector.scheduler import AutoScanner


class SchedulerTest(unittest.TestCase):
    def test_run_once_records_status(self):
        calls = []

        def scan():
            calls.append("scan")
            return {"summary": {"total": 1}}

        scanner = AutoScanner(scan, interval_seconds=300)
        payload = scanner.run_once()

        self.assertEqual(payload["summary"]["total"], 1)
        self.assertEqual(scanner.status()["run_count"], 1)
        self.assertIn("last_scan_at", scanner.status())
        self.assertIn("next_scan_at", scanner.status())


if __name__ == "__main__":
    unittest.main()
