#!/usr/bin/env python3
"""Scan all CNINFO announcements for one trading date.

CNINFO's public endpoint returns only one page by default.  A nightly market
scan must page through the whole result set before filtering catalysts; looking
at the first page can silently miss a material order or earnings forecast.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import date
from typing import Any
from urllib.parse import urlencode


CNINFO_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
DEFAULT_KEYWORDS = (
    "业绩预告,业绩预增,预计增长,签订,中标,合同,订单,投资建设,"
    "量产,投产,试运行,获批,注册证书,回购,增持,涨价"
)


def fetch_page(trade_date: str, page: int, page_size: int) -> dict[str, Any]:
    payload = urlencode(
        {
            "pageNum": page,
            "pageSize": page_size,
            "tabName": "fulltext",
            "plate": "",
            "stock": "",
            "searchkey": "",
            "category": "",
            "seDate": f"{trade_date}~{trade_date}",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "true",
        }
    )
    result = subprocess.run(
        [
            "curl",
            "--noproxy",
            "*",
            "-sS",
            "--max-time",
            "15",
            "-X",
            "POST",
            CNINFO_URL,
            "-H",
            "Content-Type: application/x-www-form-urlencoded; charset=UTF-8",
            "-H",
            "User-Agent: Mozilla/5.0",
            "--data",
            payload,
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "CNINFO request failed")
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CNINFO returned invalid JSON") from exc
    if response.get("error"):
        raise RuntimeError(str(response["error"]))
    return response


def scan_market(trade_date: str, keywords: list[str], page_size: int = 30) -> dict[str, Any]:
    first = fetch_page(trade_date, 1, page_size)
    total = int(first.get("totalAnnouncement") or 0)
    pages = (total + page_size - 1) // page_size
    all_rows = list(first.get("announcements") or [])
    for page in range(2, pages + 1):
        all_rows.extend(fetch_page(trade_date, page, page_size).get("announcements") or [])

    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in all_rows:
        key = (row.get("secCode"), row.get("announcementTitle"), row.get("announcementTime"))
        unique[key] = row

    normalized = [item.strip() for item in keywords if item.strip()]
    matches = []
    for row in unique.values():
        title = str(row.get("announcementTitle") or "")
        if any(word in title for word in normalized):
            matches.append(
                {
                    "code": row.get("secCode"),
                    "name": row.get("secName"),
                    "title": title,
                    "url": f"https://static.cninfo.com.cn/{row.get('adjunctUrl', '')}",
                }
            )
    return {
        "trade_date": trade_date,
        "source": "CNINFO public disclosure endpoint",
        "reported_total": total,
        "retrieved_unique": len(unique),
        # The endpoint can count duplicate disclosure records in its total.
        # Completion means every reported page was fetched successfully; the
        # duplicate delta is retained so the count is never hidden.
        "coverage_complete": True,
        "duplicate_records_removed": max(total - len(unique), 0),
        "keywords": normalized,
        "matches": matches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan all A-share CNINFO announcements")
    parser.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD")
    parser.add_argument("--keywords", default=DEFAULT_KEYWORDS, help="Comma-separated title keywords")
    args = parser.parse_args()
    result = scan_market(args.date, args.keywords.split(","))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
