"""Reliable all-A-share intraday breadth from Eastmoney's paginated quote list."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
import subprocess
import time
from typing import Any
from urllib.parse import urlencode

import requests


BASE_URL = "https://push2.eastmoney.com/api/qt/clist/get"
MARKETS = "m:0 t:6 f:!2,m:0 t:80 f:!2,m:1 t:2 f:!2,m:1 t:23 f:!2,m:0 t:81 s:262144 f:!2"
PAGE_SIZE = 100
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}


@dataclass(frozen=True)
class MarketBreadth:
    total: int
    covered: int
    up: int
    down: int
    flat: int
    coverage_complete: bool
    failed_pages: list[int]
    source: str = "Eastmoney all-A quote list"
    excluded_unlisted: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["up_pct"] = round(self.up / self.covered * 100, 2) if self.covered else 0.0
        payload["down_pct"] = round(self.down / self.covered * 100, 2) if self.covered else 0.0
        return payload


def fetch_a_share_breadth(*, timeout: int = 10, retries: int = 3) -> MarketBreadth:
    """Fetch all Shanghai, Shenzhen, and Beijing equities with low-concurrency retries.

    Eastmoney caps each response at 100 rows.  A sequential fetch is deliberate:
    it is slower than blasting pages in parallel but avoids the connection resets
    that previously made daily reviews silently lose all-market breadth.
    """
    first = _fetch_page(1, timeout=timeout, retries=retries)
    total = int(first.get("data", {}).get("total") or 0)
    if total <= 0:
        raise RuntimeError("Eastmoney breadth returned no total")

    pages = math.ceil(total / PAGE_SIZE)
    rows = list(first.get("data", {}).get("diff") or [])
    failed_pages: list[int] = []
    for page in range(2, pages + 1):
        try:
            payload = _fetch_page(page, timeout=timeout, retries=retries)
            rows.extend(payload.get("data", {}).get("diff") or [])
        except RuntimeError:
            failed_pages.append(page)
        # The desktop proxy resets concurrent bursts. Small sequential pacing
        # is faster than silently losing coverage and re-running the review.
        time.sleep(0.06)

    return summarize_rows(rows, total=total, failed_pages=failed_pages)


def summarize_rows(
    rows: list[dict[str, Any]], *, total: int, failed_pages: list[int] | None = None
) -> MarketBreadth:
    """Deduplicate quote rows and return only valid listed-equity breadth."""
    failed_pages = failed_pages or []
    by_code = {str(row.get("f12")): row for row in rows if row.get("f12")}
    excluded = {code for code, row in by_code.items()
                if row.get("f26") in (0, "-") and row.get("f5") in (0, "-")
                and row.get("f2") in (0, "-")}
    equities = [
        row
        for code, row in by_code.items()
        if code not in excluded
        and ("f5" not in row or (isinstance(row["f5"], (int, float)) and row["f5"] > 0))
        and len(code) == 6
        and code[:1] in {"0", "3", "4", "6", "8", "9"}
        and isinstance(row.get("f2"), (int, float))
        and isinstance(row.get("f3"), (int, float))
        and float(row["f2"]) > 0
    ]
    up = sum(float(row["f3"]) > 0 for row in equities)
    down = sum(float(row["f3"]) < 0 for row in equities)
    return MarketBreadth(
        total=total - len(excluded),
        excluded_unlisted=len(excluded),
        covered=len(equities),
        up=up,
        down=down,
        flat=len(equities) - up - down,
        coverage_complete=not failed_pages and len(by_code) == total,
        failed_pages=failed_pages,
    )


def _fetch_page(page: int, *, timeout: int, retries: int) -> dict[str, Any]:
    params = {
        "pn": page,
        "pz": PAGE_SIZE,
        "po": 1,
        "np": 1,
        "fltt": 2,
        "invt": 2,
        "fid": "f12",
        "fs": MARKETS,
        "fields": "f12,f13,f14,f2,f3,f5,f26",
    }
    url = f"{BASE_URL}?{urlencode(params)}"
    last_error = "no response"
    for attempt in range(retries + 1):
        # On this desktop, the inherited proxy is currently more reliable for
        # Eastmoney quote pages; retain the no-proxy curl route as fallback.
        try:
            response = requests.get(url, headers=REQUEST_HEADERS, timeout=timeout)
            payload = response.json()
            if payload.get("rc") == 0 and isinstance(payload.get("data", {}).get("diff"), list):
                return payload
            last_error = f"requests invalid payload: {payload.get('rc')}"
        except Exception as exc:
            last_error = f"requests error: {type(exc).__name__}"
        result = subprocess.run(
            [
                "curl",
                "--noproxy",
                "*",
                "--compressed",
                "-A",
                "Mozilla/5.0",
                "-sS",
                "--max-time",
                str(timeout),
                url,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout + 3,
        )
        try:
            payload = json.loads(result.stdout)
            if payload.get("rc") == 0 and isinstance(payload.get("data", {}).get("diff"), list):
                return payload
            last_error = f"invalid payload: {payload.get('rc')}"
        except json.JSONDecodeError:
            last_error = result.stderr.strip() or "invalid JSON"
        if attempt < retries:
            time.sleep(0.25 * (attempt + 1))
    raise RuntimeError(f"Eastmoney breadth page {page} failed: {last_error}")
