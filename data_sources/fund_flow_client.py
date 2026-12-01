"""Fund-flow data clients for KD's A-share review workflow."""

from __future__ import annotations

import json
import os
import re
from io import StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
import subprocess
import time
from typing import Any

import pandas as pd
import requests

# Use a stable server-side sort while paginating. Sorting by the live price
# change makes industries move between page 1 and page 2 during the fetch,
# which can create duplicates and omit boundary rows.
THS_INDUSTRY_FUND_FLOW_PATH = "funds/hyzjl/field/code/order/asc/ajax/1/free/1/"
THS_CONCEPT_FUND_FLOW_PATH = "funds/gnzjl/field/tradezdf/order/desc/ajax/1/free/1/"
THS_BASE_URLS = ("https://data.10jqka.com.cn/", "http://data.10jqka.com.cn/")
FUND_FLOW_CACHE_DIR = Path("data/cache/fund_flow")
INDUSTRY_SNAPSHOT_NAME = "industry_latest.json"
AKSHARE_THS_JS_CANDIDATES = [
    Path("/opt/homebrew/lib/python3.14/site-packages/akshare/data/ths.js"),
    Path("/opt/homebrew/lib/python3.14/site-packages/akshare/stock_feature/ths.js"),
]
NODE_BINARY = os.environ.get(
    "CODEX_NODE",
    "/Users/local-user/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node",
)


def industry_fund_flow(timeout: int = 15) -> pd.DataFrame:
    """Return Tonghuashun industry fund-flow rows.

    This bypasses the local akshare Python 3.14 py_mini_racer issue by using
    Node.js to evaluate akshare's bundled ths.js and generate the hexin-v
    header expected by Tonghuashun.
    """
    frame, _ = industry_fund_flow_with_status(timeout=timeout)
    return frame


def industry_fund_flow_with_status(
    timeout: int = 15,
    *,
    allow_stale: bool = False,
    prefer_dated: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Return industry flow plus data provenance.

    A cached snapshot is never silently returned as live data. Callers must
    explicitly opt in through ``allow_stale`` and then surface ``stale=True``.
    """
    if prefer_dated:
        from data_sources.dated_industry import fetch_industry

        try:
            rows, metadata = fetch_industry(timeout=min(timeout, 3))
            return pd.DataFrame(rows), metadata
        except (requests.RequestException, ValueError, KeyError, TypeError, OverflowError, OSError):
            frame, metadata = industry_fund_flow_with_status(timeout, allow_stale=allow_stale)
            return frame, {**metadata, "as_of": None, "data_mode": "snapshot_unverified",
                           "classification": "Tonghuashun industry", "warnings": ["Eastmoney dated flow unavailable"]}
    try:
        frame, endpoint = _fund_flow_table(THS_INDUSTRY_FUND_FLOW_PATH, "hyzjl", timeout=timeout)
        if frame.empty:
            raise RuntimeError("Tonghuashun industry fund-flow returned an empty table.")
        metadata = _write_snapshot(frame, endpoint=endpoint)
        metadata["stale"] = False
        return frame, metadata
    except RuntimeError:
        if not allow_stale:
            raise
        cached = _read_snapshot(INDUSTRY_SNAPSHOT_NAME)
        if cached is None:
            raise
        frame, metadata = cached
        metadata["stale"] = True
        return frame, metadata


def concept_fund_flow(timeout: int = 15) -> pd.DataFrame:
    """Return Tonghuashun concept fund-flow rows."""
    frame, _ = _fund_flow_table(THS_CONCEPT_FUND_FLOW_PATH, "gnzjl", timeout=timeout)
    return frame


def _fund_flow_table(path: str, referer_path: str, timeout: int) -> tuple[pd.DataFrame, str]:
    """Fetch the complete fund-flow table through HTTPS first, then HTTP.

    ``identity`` avoids intermittent gzip decompression/thread failures seen in
    the desktop runtime. ``trust_env=False`` prevents unreachable local proxy
    settings from contaminating an otherwise public request. Tonghuashun
    returns 50 rows per page, so reading only the initial response silently
    drops sectors from an all-market review.
    """
    session = requests.Session()
    # Codex desktop can inherit a local proxy (for example 127.0.0.1:7897)
    # that is not reachable from the sandbox. Do not let public data fetches
    # silently route through that proxy before timing out.
    session.trust_env = False
    last_error: Exception | None = None
    endpoints = [base + path for base in THS_BASE_URLS]
    for attempt, url in enumerate(endpoints, start=1):
        try:
            headers = _ths_headers(referer_path)
            response = session.get(url, headers=headers, timeout=timeout)
            response.raise_for_status()
            page_count = _page_count(response.text)
            if page_count == 1:
                tables = pd.read_html(StringIO(response.text))
                if not tables:
                    raise RuntimeError("Tonghuashun fund-flow response contained no table.")
                return tables[0], url

            page_url = _paged_url(url)
            frames: list[pd.DataFrame] = []
            for page in range(1, page_count + 1):
                page_response = session.get(
                    page_url.format(page), headers=headers, timeout=timeout
                )
                page_response.raise_for_status()
                tables = pd.read_html(StringIO(page_response.text))
                if not tables:
                    raise RuntimeError(f"Tonghuashun fund-flow page {page} contained no table.")
                frames.append(tables[0])
            return pd.concat(frames, ignore_index=True), f"{url} (pages 1-{page_count})"
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last_error = exc
            if attempt < len(endpoints):
                time.sleep(0.8 * attempt)
    raise RuntimeError("Tonghuashun fund-flow failed through HTTPS and HTTP compatibility endpoints.") from last_error


def _page_count(html: str) -> int:
    """Extract the server-reported table page count, defaulting to one."""
    match = re.search(r'class=["\']page_info["\'][^>]*>\s*\d+\s*/\s*(\d+)', html)
    return int(match.group(1)) if match else 1


def _paged_url(url: str) -> str:
    """Turn the initial THS URL into its paginated equivalent."""
    marker = "/ajax/1/free/1/"
    if marker not in url:
        raise RuntimeError("Tonghuashun fund-flow URL does not support pagination.")
    return url.replace(marker, "/page/{}/ajax/1/free/1/")


def _ths_headers(referer_path: str) -> dict[str, str]:
    return {
        "Accept": "text/html, */*; q=0.01",
        "Accept-Encoding": "identity",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "hexin-v": _hexin_v(),
        "Host": "data.10jqka.com.cn",
        "Pragma": "no-cache",
        "Referer": f"https://data.10jqka.com.cn/funds/{referer_path}/",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
        ),
        "X-Requested-With": "XMLHttpRequest",
    }


def _hexin_v() -> str:
    js_path = _find_ths_js()
    result = subprocess.run(
        [
            NODE_BINARY,
            "-e",
            (
                "const fs=require('fs'); "
                f"eval(fs.readFileSync({str(js_path)!r}, 'utf8')); "
                "console.log(v());"
            ),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result.stdout.strip()


def _find_ths_js() -> Path:
    for path in AKSHARE_THS_JS_CANDIDATES:
        if path.exists():
            return path
    raise RuntimeError("Cannot find akshare ths.js required for Tonghuashun fund-flow.")


def top_industry_net_flow(limit: int = 10) -> list[dict[str, Any]]:
    """Return top industries sorted by net fund inflow."""
    df = industry_fund_flow()
    net_col = "净额(亿)" if "净额(亿)" in df.columns else "净额"
    result = df.copy()
    result[net_col] = pd.to_numeric(result[net_col], errors="coerce")
    result = result.sort_values(net_col, ascending=False).head(limit)
    return result.to_dict(orient="records")


def load_last_successful_industry_flow() -> pd.DataFrame:
    """Return the last persisted industry snapshot for diagnostics only."""
    cached = _read_snapshot(INDUSTRY_SNAPSHOT_NAME)
    if cached is None:
        return pd.DataFrame()
    return cached[0]


def industry_fund_flow_health_line(timeout: int = 15) -> str:
    """Return a machine-readable freshness line for the review health check."""
    frame, metadata = industry_fund_flow_with_status(timeout=timeout, prefer_dated=True)
    return (
        f"行业资金流 rows={len(frame)} source={metadata['source']} "
        f"as_of={metadata.get('as_of')} mode={metadata.get('data_mode')} "
        f"fetched_at={metadata['fetched_at']} stale={metadata.get('stale') if metadata.get('as_of') else None}"
    )


def _write_snapshot(frame: pd.DataFrame, *, endpoint: str) -> dict[str, Any]:
    FUND_FLOW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = time.strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "generated_at": generated_at,
        "endpoint": endpoint,
        "rows": frame.to_dict(orient="records"),
    }
    path = FUND_FLOW_CACHE_DIR / INDUSTRY_SNAPSHOT_NAME
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                            delete=False, suffix=".tmp") as handle:
        temporary = Path(handle.name)
        try:
            json.dump(payload, handle, ensure_ascii=False)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return {"source": "Tonghuashun", "fetched_at": generated_at, "endpoint": endpoint}


def _read_snapshot(name: str) -> tuple[pd.DataFrame, dict[str, Any]] | None:
    path = FUND_FLOW_CACHE_DIR / name
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        frame = pd.DataFrame(payload.get("rows") or [])
        if frame.empty:
            return None
        return frame, {
            "source": "Tonghuashun cached snapshot",
            "fetched_at": str(payload.get("generated_at") or "unknown"),
            "endpoint": str(payload.get("endpoint") or "unknown"),
        }
    except (OSError, json.JSONDecodeError, ValueError):
        return None


if __name__ == "__main__":
    print(industry_fund_flow().head(15).to_string(index=False))
