#!/usr/bin/env python3
"""Verify recent A-share announcements through CNINFO's public endpoint.

This is the fallback when a commercial news API is unavailable. It verifies
company disclosures only; an empty result means no announcement was returned
for the requested period, not that a market rumour is true or false.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo


CNINFO_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
# Despite its name, this official directory contains Shanghai and Shenzhen A shares.
STOCK_LIST_URL = "https://www.cninfo.com.cn/new/data/szse_stock.json"


def _request_json(url: str, form: dict[str, Any] | None = None) -> dict[str, Any]:
    command = ["curl", "--noproxy", "*", "--fail", "-sS", "--max-time", "15",
               "-A", "Mozilla/5.0", "-H", "Content-Type: application/x-www-form-urlencoded"]
    if form is not None:
        command.extend(["--data", urlencode(form)])
    command.append(url)
    result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=18)
    if result.returncode:
        raise ValueError("CNINFO transport failed")
    response = json.loads(result.stdout)
    if not isinstance(response, dict) or response.get("error"):
        raise ValueError("Invalid CNINFO response")
    return response


def request_announcements(code: str, start: str, end: str) -> dict[str, Any]:
    """Resolve the issuer, page fully, and reject silent or partial coverage."""
    result = {"code": code, "status": "source_failed", "coverage_complete": False,
              "announcement_count": 0, "announcements": [], "pages_fetched": 0}
    try:
        if not re.fullmatch(r"\d{6}", code):
            raise ValueError("Invalid security code")
        begin, finish = date.fromisoformat(start), date.fromisoformat(end)
        if begin > finish:
            raise ValueError("Invalid date range")
        directory = _request_json(STOCK_LIST_URL)
        stocks = directory.get("stockList")
        if not isinstance(stocks, list) or any(not isinstance(row, dict) for row in stocks):
            raise ValueError("Missing issuer directory")
        matches = [r for r in stocks if r.get("code") == code and r.get("orgId")]
        if len(matches) != 1:
            raise ValueError("Issuer not uniquely resolved")
        issuer = matches[0]["orgId"]
        column = "sse" if code.startswith("6") else "szse"
        form = {"pageNum": 1, "pageSize": 30, "tabName": "fulltext", "column": column,
                "stock": f"{code},{issuer}", "searchkey": "", "secid": "", "plate": "",
                "category": "", "trade": "", "seDate": f"{start}~{end}",
                "sortName": "time", "sortType": "desc", "isHLtitle": "true"}
        seen = set()
        total = None
        retrieved = 0
        for page in range(1, 101):
            response = _request_json(CNINFO_URL, {**form, "pageNum": page})
            count = response.get("totalAnnouncement")
            rows = response.get("announcements")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("Invalid announcement count")
            if rows is None and count == 0:
                rows = []
            if not isinstance(rows, list) or (count and not rows):
                raise ValueError("Missing announcement rows")
            if total is not None and count != total:
                raise ValueError("Announcement count changed during pagination")
            total = count
            result["reported_total"] = total
            result["pages_fetched"] = page
            new_rows = 0
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Invalid announcement record")
                if row.get("secCode") != code:
                    raise ValueError("Wrong issuer in announcement page")
                ident = row.get("announcementId")
                stamp = row.get("announcementTime")
                published = datetime.fromtimestamp(float(stamp) / 1000, ZoneInfo("Asia/Shanghai")).date()
                if not begin <= published <= finish:
                    raise ValueError("Announcement outside requested date range")
                path = row.get("adjunctUrl")
                if not ident or not isinstance(path, str) or not path.startswith("finalpage/"):
                    raise ValueError("Missing announcement identity or document")
                if ident in seen:
                    continue
                seen.add(ident)
                new_rows += 1
                result["announcements"].append({"id": ident, "code": code,
                    "published_at": stamp, "title": row.get("announcementTitle"),
                    "url": f"https://static.cninfo.com.cn/{path}"})
            retrieved += len(rows)
            result["announcement_count"] = len(seen)
            if rows and not new_rows:
                raise ValueError("Repeated announcement page")
            if retrieved > total:
                raise ValueError("Retrieved rows exceed reported total")
            if retrieved == total:
                if response.get("hasMore") is True:
                    raise ValueError("Pagination metadata disagrees")
                result.update(status="official_announcements_found" if seen else "verified_no_new_announcement",
                              coverage_complete=True, duplicate_records_removed=retrieved - len(seen))
                return result
            if response.get("hasMore") is False:
                raise ValueError("Premature end of announcement pages")
        raise ValueError("Announcement page limit exceeded")
    except (ValueError, TypeError, KeyError, OverflowError, OSError, subprocess.SubprocessError) as exc:
        result["status"] = "partial" if result["announcements"] else "source_failed"
        result["announcement_count"] = len(result["announcements"])
        # Fixed diagnostics only: never echo response bodies, stderr, or credentials.
        result["error"] = type(exc).__name__
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify A-share disclosures via CNINFO")
    parser.add_argument("--codes", required=True, help="Comma-separated six-digit A-share codes")
    parser.add_argument("--start", required=True, help="Start date, YYYY-MM-DD")
    parser.add_argument("--end", default=date.today().isoformat(), help="End date, YYYY-MM-DD")
    parser.add_argument("--output", help="Optional JSON output path")
    args = parser.parse_args()

    codes = [code.strip().split(".")[0] for code in args.codes.split(",") if code.strip()]
    if not codes or any(not code.isdigit() or len(code) != 6 for code in codes):
        raise SystemExit("--codes must contain one or more six-digit A-share codes")

    report = {
        "generated_on": date.today().isoformat(),
        "source": "CNINFO public disclosure endpoint",
        "coverage": "official company announcements only",
        "start": args.start,
        "end": args.end,
        "results": [request_announcements(code, args.start, args.end) for code in codes],
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
