"""Tushare Pro initialization for KD's A-share tools.

Do not hard-code tokens in this repository. Set TUSHARE_TOKEN in the shell or
put it in an ignored .env.local file before importing this module.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import time
from typing import Any

import tushare as ts

from data_sources.cockpit_research_transport import bounded_curl as _bounded_curl

TUSHARE_HTTP_URL = "https://api.tushare.pro"
TUSHARE_TOKEN_ENV = "TUSHARE_TOKEN"
TUSHARE_API_URL_ENV = "TUSHARE_API_URL"
LOCAL_ENV_PATH = Path(".env.local")


def get_pro_api() -> Any:
    """Return a Tushare Pro client configured for KD's Tushare endpoint."""
    token = os.environ.get(TUSHARE_TOKEN_ENV) or _load_local_token()
    if not token:
        raise RuntimeError(
            f"Missing {TUSHARE_TOKEN_ENV}. Set it before initializing Tushare."
        )

    pro = ts.pro_api(token)
    pro._DataApi__http_url = get_http_url()
    return pro


def get_http_url() -> str:
    """Return KD's configured Tushare HTTP endpoint."""
    return (
        os.environ.get(TUSHARE_API_URL_ENV)
        or _load_local_value(TUSHARE_API_URL_ENV)
        or TUSHARE_HTTP_URL
    )


def _load_local_token() -> str | None:
    return _load_local_value(TUSHARE_TOKEN_ENV)


def _load_local_value(name: str) -> str | None:
    if not LOCAL_ENV_PATH.exists():
        return None
    for line in LOCAL_ENV_PATH.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or "=" not in clean:
            continue
        key, value = clean.split("=", 1)
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return None


def pro_bar(**kwargs: Any) -> Any:
    """Call ts.pro_bar with the configured Pro API injected."""
    pro = get_pro_api()
    return ts.pro_bar(api=pro, **kwargs)


def query_via_curl(
    api_name: str, params: dict[str, Any] | None = None, fields: str = "",
    *, attempts: int = 3, timeout: float = 15, max_response_bytes: int | None = None,
) -> dict[str, Any]:
    """Call KD's Tushare HTTP endpoint through curl.

    The Codex sandbox can block Python requests while allowing the approved
    curl path. This helper avoids printing the token by passing JSON on stdin.
    Optional bounds support detached read-only channels; legacy defaults remain.
    """
    if type(attempts) is not int or attempts < 1:
        raise ValueError("attempts must be a positive integer")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    if max_response_bytes is not None and (type(max_response_bytes) is not int or max_response_bytes <= 0):
        raise ValueError("max_response_bytes must be a positive integer")
    token = os.environ.get(TUSHARE_TOKEN_ENV) or _load_local_token()
    if not token:
        raise RuntimeError(
            f"Missing {TUSHARE_TOKEN_ENV}. Set it before querying Tushare."
        )

    # KD's endpoint multiplexes APIs at its root URL. The API name belongs in
    # the JSON payload; appending `/daily` or `/rt_k` can return an unrelated
    # successful response or a misleading validation error.
    url = get_http_url().rstrip("/") + "/"
    # The provider's curl example shows flat parameters, but the active proxy
    # actually follows the Tushare SDK protocol: root endpoint plus nested
    # ``params``. This is validated against `rt_k`; use the live protocol over
    # the stale example.
    payload = {
        "api_name": api_name,
        "token": token,
        "params": params or {},
    }
    if fields:
        payload["fields"] = fields
    if max_response_bytes is not None:
        # Cockpit-only opt-in path: -q must be the first curl option, so a
        # user's curlrc cannot inject output files, redirects or extra URLs.
        command = ["curl", "-q", "-s", "--noproxy", "*", "--http1.1", "--compressed",
                   "--connect-timeout", str(min(8, timeout)), "-X", "POST", url,
                   "-H", "Content-Type: application/json", "-H", "Accept-Encoding: gzip",
                   "--data-binary", "@-"]
        stdout = _bounded_curl(command, json.dumps(payload, ensure_ascii=False),
                               timeout=timeout, max_response_bytes=max_response_bytes)
        try:
            return json.loads(stdout)
        except (json.JSONDecodeError, UnicodeError):
            raise RuntimeError("SOURCE_UNAVAILABLE") from None
    result = None
    last_error: subprocess.CalledProcessError | subprocess.TimeoutExpired | None = None
    for attempt in range(attempts):
        try:
            result = subprocess.run(
                [
                    "curl",
                    "-s",
                    "--noproxy",
                    "*",
                    "--http1.1",
                    "--compressed",
                    "--connect-timeout",
                    str(min(8, timeout)),
                    "-X",
                    "POST",
                    url,
                    "-H",
                    "Content-Type: application/json",
                    "-H",
                    "Accept-Encoding: gzip",
                    "--data-binary",
                    "@-",
                ],
                input=json.dumps(payload, ensure_ascii=False),
                capture_output=True,
                check=True,
                text=True,
                timeout=timeout,
            )
            break
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(0.8 * (attempt + 1))

    if result is None:
        if isinstance(last_error, subprocess.CalledProcessError):
            stderr = (last_error.stderr or "").replace(token, "[REDACTED]")
            raise RuntimeError(
                f"Tushare curl request failed after retries: exit={last_error.returncode}, url={url}, stderr={stderr!r}"
            ) from last_error
        raise RuntimeError(f"Tushare curl request timed out after retries: url={url}") from last_error
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        preview = result.stdout[:200].replace(token, "[REDACTED]")
        raise RuntimeError(f"Tushare returned non-JSON response: {preview!r}") from exc
    code = payload.get("code")
    if code not in (None, 0):
        raise RuntimeError(f"Tushare {api_name} failed: code={code}, msg={payload.get('msg')}")
    return payload


def rows_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert a Tushare REST payload into named row dictionaries."""
    data = payload.get("data") or {}
    fields = data.get("fields") or []
    return [dict(zip(fields, item)) for item in data.get("items") or []]


def _same_trade_day(value: Any, expected_day: str) -> bool:
    """Compare provider timestamps with either supported date representation."""
    actual = str(value or "")[:10].replace("-", "")
    expected = str(expected_day or "")[:10].replace("-", "")
    return bool(actual and expected and actual == expected)


def fetch_realtime_quote(ts_code: str, *, attempts: int = 3, timeout: float = 15) -> dict[str, Any]:
    """Fetch one current A-share quote through Tushare ``rt_k``.

    ``rt_k`` is a current-session quote snapshot, despite its historical name.
    It has no exchange timestamp in this provider's response, so callers must
    display ``fetched_at`` rather than pretend it is a timestamped minute bar.
    """
    rows = rows_from_payload(query_via_curl("rt_k", {"ts_code": ts_code}, attempts=attempts, timeout=timeout))
    if len(rows) != 1:
        raise RuntimeError(f"Tushare rt_k returned {len(rows)} rows for {ts_code}")
    quote = rows[0]
    if str(quote.get("ts_code")) != ts_code:
        raise RuntimeError(
            f"Tushare rt_k returned an unexpected code for {ts_code}: {quote.get('ts_code')}"
        )
    quote["source"] = "Tushare rt_k realtime snapshot"
    quote["fetched_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return quote


def fetch_stock_minutes(
    ts_code: str,
    *,
    freq: str = "1min",
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    """Fetch stock minute bars and reject stale rows returned for another day.

    Some proxy responses can ignore a current-date minute query and return the
    previous trading day's bars. Returning those rows during a live review is
    worse than returning no data, so this helper treats that as a hard error.
    """
    rows = rows_from_payload(
        query_via_curl(
            "stk_mins",
            {
                "ts_code": ts_code,
                "freq": freq,
                "start_date": start_date,
                "end_date": end_date,
            },
        )
    )
    expected_day = start_date[:10]
    current_rows = [
        row
        for row in rows
        if _same_trade_day(row.get("trade_time"), expected_day)
    ]
    if not current_rows:
        returned_days = sorted(
            {
                str(row.get("trade_time") or "")[:10]
                for row in rows
                if row.get("trade_time")
            }
        )
        detail = ", ".join(returned_days[-3:]) or "no rows"
        raise RuntimeError(
            f"Tushare stk_mins has no {expected_day} bars for {ts_code}; "
            f"provider returned {detail}. Do not use it as live minutes."
        )
    return current_rows


def fetch_realtime_minutes(
    ts_code: str,
    *,
    freq: str = "1MIN",
    trade_date: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch current-session A-share minute bars through Tushare ``rt_min``.

    The endpoint is distinct from ``stk_mins``: ``rt_min`` returns the current
    session while ``stk_mins`` is the historical archive exposed by KD's proxy.
    All rows are checked against the requested/current calendar date before
    callers can use them for intraday decisions.
    """
    expected_day = trade_date or time.strftime("%Y-%m-%d")
    rows = rows_from_payload(
        query_via_curl("rt_min", {"ts_code": ts_code, "freq": freq.upper()})
    )
    current_rows = [
        row
        for row in rows
        if _same_trade_day(row.get("time"), expected_day)
    ]
    if not current_rows:
        returned_days = sorted(
            {
                str(row.get("time") or "")[:10]
                for row in rows
                if row.get("time")
            }
        )
        detail = ", ".join(returned_days[-3:]) or "no rows"
        raise RuntimeError(
            f"Tushare rt_min has no {expected_day} bars for {ts_code}; "
            f"provider returned {detail}. Do not use it as live minutes."
        )
    return sorted(current_rows, key=lambda row: str(row.get("time") or ""))


def fetch_realtime_index_snapshot(
    ts_code: str,
    *,
    freq: str = "1MIN",
    trade_date: str | None = None,
) -> dict[str, Any]:
    """Build a current index snapshot from Tushare's ``rt_min`` bars.

    ``rt_k`` is a stock quote interface on KD's provider and returns an empty
    set for index symbols.  The index minute endpoint is exposed through the
    same ``rt_min`` API, so this helper deliberately uses it for index
    snapshots instead of silently falling back to an old daily close.
    """
    rows = fetch_realtime_minutes(
        ts_code,
        freq=freq,
        trade_date=trade_date,
    )
    first = rows[0]
    last = rows[-1]

    def number(row: dict[str, Any], key: str) -> float:
        value = row.get(key)
        if value is None:
            raise RuntimeError(f"Tushare rt_min has no {key} for {ts_code}")
        return float(value)

    return {
        "ts_code": ts_code,
        "open": number(first, "open"),
        "high": max(number(row, "high") for row in rows),
        "low": min(number(row, "low") for row in rows),
        "close": number(last, "close"),
        "bar_time": last.get("time"),
        "bar_count": len(rows),
        "source": "Tushare rt_min realtime index snapshot",
        "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
if __name__ == "__main__":
    pro = get_pro_api()
    print(pro.index_basic(limit=5))
    print(pro_bar(ts_code="000001.SZ", limit=3))
