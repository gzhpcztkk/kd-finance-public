"""Eastmoney limit-up, limit-down, and failed-board pool client."""

from __future__ import annotations

from dataclasses import dataclass
import json
import subprocess
from typing import Any, Literal

import requests

PoolType = Literal["zt", "dt", "zb"]

BASE_URLS: dict[PoolType, str] = {
    "zt": "https://push2ex.eastmoney.com/getTopicZTPool",
    "dt": "https://push2ex.eastmoney.com/getTopicDTPool",
    "zb": "https://push2ex.eastmoney.com/getTopicZBPool",
}

DEFAULT_SORT: dict[PoolType, str] = {
    "zt": "fbt:asc",
    # Eastmoney returns an empty跌停明细 pool with fbt:asc on some dates.
    "dt": "zdp:asc",
    "zb": "fbt:asc",
}


@dataclass(frozen=True)
class LimitPool:
    pool_type: PoolType
    date: str
    total: int
    rows: list[dict[str, Any]]
    source: str

    @property
    def has_details(self) -> bool:
        return bool(self.rows)


def fetch_limit_pool(
    pool_type: PoolType,
    *,
    date: str,
    page_size: int = 300,
    sort: str | None = None,
    timeout: int = 15,
) -> LimitPool:
    """Fetch a limit pool from Eastmoney.

    pool_type:
    - zt: 涨停池
    - dt: 跌停池
    - zb: 炸板/曾涨停池
    """
    if pool_type not in BASE_URLS:
        raise ValueError(f"Unsupported pool_type: {pool_type}")

    params = {
        "ut": "7eea3edcaed734bea9cbfc24409ed989",
        "dpt": "wz.ztzt",
        "Pageindex": "0",
        "pagesize": str(page_size),
        "sort": sort or DEFAULT_SORT[pool_type],
        "date": date,
    }
    try:
        response = requests.get(BASE_URLS[pool_type], params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except Exception:
        payload = _fetch_json_with_curl(BASE_URLS[pool_type], params=params, timeout=timeout)
    if payload.get("rc") != 0 or "data" not in payload:
        raise RuntimeError(f"Eastmoney limit pool returned invalid payload: {payload!r}")

    data = payload["data"] or {}
    return LimitPool(
        pool_type=pool_type,
        date=str(data.get("qdate") or date),
        total=int(data.get("tc") or 0),
        rows=list(data.get("pool") or []),
        source=BASE_URLS[pool_type],
    )


def summarize_limit_pools(date: str) -> dict[str, Any]:
    """Return counts and rows needed by daily reviews."""
    zt = fetch_limit_pool("zt", date=date)
    dt = fetch_limit_pool("dt", date=date)
    zb = fetch_limit_pool("zb", date=date)
    return {
        "date": date,
        "limit_up_count": zt.total,
        "limit_down_count": dt.total,
        "failed_board_count": zb.total,
        "failed_board_rate": round(zb.total / (zt.total + zb.total) * 100, 2)
        if zt.total + zb.total
        else 0,
        "limit_up": zt.rows,
        "limit_down": dt.rows,
        "failed_board": zb.rows,
    }


def _fetch_json_with_curl(url: str, *, params: dict[str, str], timeout: int) -> dict[str, Any]:
    """Fetch JSON with curl, bypassing inherited proxy settings.

    The local Python/requests stack can inherit a desktop proxy that is blocked
    inside Codex. curl with --noproxy '*' has been the reliable fallback here.
    """
    from urllib.parse import urlencode

    full_url = f"{url}?{urlencode(params)}"
    result = subprocess.run(
        [
            "curl",
            "--noproxy",
            "*",
            "-sS",
            "--max-time",
            str(timeout),
            full_url,
        ],
        capture_output=True,
        check=True,
        text=True,
        timeout=timeout + 3,
    )
    return json.loads(result.stdout)


if __name__ == "__main__":
    import json

    print(json.dumps(summarize_limit_pools("20260612"), ensure_ascii=False, indent=2))
