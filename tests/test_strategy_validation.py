import json
import tempfile
import unittest
from pathlib import Path

from stock_selector.strategy_validation import load_active_status


class StrategyValidationTest(unittest.TestCase):
    def test_missing_validation_fails_closed(self):
        status = load_active_status(Path("/tmp/nonexistent-strategy-validation.json"))
        self.assertFalse(status["approved_for_auto_simulation"])

    def test_false_record_cannot_be_promoted_by_shape(self):
        with tempfile.TemporaryDirectory() as tempdir:
            path = Path(tempdir) / "active.json"
            path.write_text(json.dumps({"approved_for_auto_simulation": False}), encoding="utf-8")
            status = load_active_status(path)
            self.assertFalse(status["approved_for_auto_simulation"])


if __name__ == "__main__":
    unittest.main()
