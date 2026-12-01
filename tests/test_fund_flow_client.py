from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import requests

from data_sources import fund_flow_client


class _Response:
    status_code = 200
    text = "<table><tr><th>行业</th><th>净额(亿)</th></tr><tr><td>电池</td><td>28.88</td></tr></table>"

    def raise_for_status(self) -> None:
        return None


class _Session:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.trust_env = True
        self.calls: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, *, headers: dict[str, str], timeout: int) -> _Response:
        self.calls.append((url, headers))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome  # type: ignore[return-value]


class FundFlowClientTest(unittest.TestCase):
    def test_industry_flow_uses_stable_code_sort_during_intraday_pagination(self):
        frame = pd.DataFrame([{"行业": "电池", "净额(亿)": 28.88}])
        metadata = {
            "source": "Tonghuashun",
            "fetched_at": "2026-08-31 09:40:00",
            "endpoint": "https://example.test",
        }
        with patch.object(
            fund_flow_client,
            "_fund_flow_table",
            return_value=(frame, metadata["endpoint"]),
        ) as fetch, patch.object(
            fund_flow_client,
            "_write_snapshot",
            return_value=metadata,
        ):
            fund_flow_client.industry_fund_flow(timeout=1)

        requested_path = fetch.call_args.args[0]
        self.assertIn("/field/code/order/asc/", requested_path)

    def test_uses_https_identity_encoding_and_persists_successful_snapshot(self):
        session = _Session([_Response()])
        with tempfile.TemporaryDirectory() as directory, patch.object(
            fund_flow_client.requests, "Session", return_value=session
        ), patch.object(fund_flow_client, "_hexin_v", return_value="signed"), patch.object(
            fund_flow_client, "FUND_FLOW_CACHE_DIR", Path(directory)
        ):
            frame = fund_flow_client.industry_fund_flow(timeout=1)

            cached = fund_flow_client.load_last_successful_industry_flow()

        self.assertEqual(frame.loc[0, "行业"], "电池")
        self.assertEqual(session.calls[0][0].split(":", 1)[0], "https")
        self.assertEqual(session.calls[0][1]["Accept-Encoding"], "identity")
        self.assertFalse(session.trust_env)
        self.assertEqual(cached.loc[0, "净额(亿)"], 28.88)

    def test_retries_http_compatibility_url_after_https_transport_failure(self):
        session = _Session([requests.ConnectionError("https down"), _Response()])
        with tempfile.TemporaryDirectory() as directory, patch.object(
            fund_flow_client.requests, "Session", return_value=session
        ), patch.object(fund_flow_client, "_hexin_v", return_value="signed"), patch.object(
            fund_flow_client, "FUND_FLOW_CACHE_DIR", Path(directory)
        ), patch.object(fund_flow_client.time, "sleep"):
            frame = fund_flow_client.industry_fund_flow(timeout=1)

        self.assertEqual(len(frame), 1)
        self.assertTrue(session.calls[0][0].startswith("https://"))
        self.assertTrue(session.calls[1][0].startswith("http://"))

    def test_stale_snapshot_requires_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            fund_flow_client, "FUND_FLOW_CACHE_DIR", Path(directory)
        ):
            fund_flow_client._write_snapshot(
                pd.DataFrame([{"行业": "电池", "净额(亿)": 28.88}]),
                endpoint="https://example.test",
            )
            with patch.object(
                fund_flow_client, "_fund_flow_table", side_effect=RuntimeError("network down")
            ):
                with self.assertRaises(RuntimeError):
                    fund_flow_client.industry_fund_flow(timeout=1)
                frame, metadata = fund_flow_client.industry_fund_flow_with_status(
                    timeout=1,
                    allow_stale=True,
                )

        self.assertEqual(frame.loc[0, "行业"], "电池")
        self.assertTrue(metadata["stale"])

    def test_empty_live_table_is_rejected_without_overwriting_snapshot(self):
        with patch.object(
            fund_flow_client,
            "_fund_flow_table",
            return_value=(pd.DataFrame(), "https://example.test"),
        ), patch.object(fund_flow_client, "_write_snapshot") as write_snapshot:
            with self.assertRaisesRegex(RuntimeError, "empty"):
                fund_flow_client.industry_fund_flow_with_status(timeout=1)

        write_snapshot.assert_not_called()


if __name__ == "__main__":
    unittest.main()
