"""Timestamped Eastmoney industry flows and the official SZSE session calendar."""
from calendar import monthrange
from datetime import date, datetime, timedelta
import math
import re

import requests

from a_share_cockpit.market_time import SHANGHAI, calendar_from_rows, classify_time

ENDPOINT = "https://push2.eastmoney.com/api/qt/clist/get"
CALENDAR = "https://www.szse.cn/api/report/exchange/onepersistenthour/monthList"


def szse_calendar_rows(session, now, timeout):
    """Read two complete source months, including the prior month at a boundary."""
    first = now.date().replace(day=1)
    rows = []
    for month in ((first - timedelta(days=1)).replace(day=1), first):
        response = session.get(CALENDAR, params={"month": month.strftime("%Y-%m")}, timeout=timeout)
        response.raise_for_status()
        days = {}
        for item in response.json()["data"]:
            day = date.fromisoformat(item["jyrq"])
            if day.replace(day=1) != month or day in days or item["jybz"] not in ("0", "1"):
                raise ValueError("Invalid SZSE calendar day")
            days[day] = int(item["jybz"])
        if len(days) != monthrange(month.year, month.month)[1]:
            raise ValueError("Incomplete SZSE calendar month")
        rows.extend({"exchange": "SZSE", "cal_date": day.strftime("%Y%m%d"), "is_open": opened}
                    for day, opened in days.items())
    return rows


def fetch_industry(timeout=3):
    now = datetime.now(SHANGHAI)
    params = {"fs": "m:90 s:4", "fields": "f12,f14,f3,f62,f124,f66,f72", "fltt": 2,
              "fid": "f12", "po": 0, "pz": 100, "np": 1}
    rows, stamps, seen = [], [], set()
    total = None
    with requests.Session() as session:
        session.trust_env = False
        for page in range(1, 11):
            reply = session.get(ENDPOINT, params={**params, "pn": page}, timeout=timeout)
            reply.raise_for_status()
            payload = reply.json()
            data = payload["data"]
            if payload["rc"] != 0 or not isinstance(data, dict):
                raise ValueError("Invalid Eastmoney response")
            if total is None:
                total = data["total"]
            if type(total) is not int or not 0 < total <= 1000 or data["total"] != total:
                raise ValueError("Invalid industry total")
            batch = data["diff"]
            if not isinstance(batch, list) or len(batch) != min(100, total - len(rows)):
                raise ValueError("Incomplete industry page")
            for item in batch:
                code, name = item["f12"], item["f14"]
                if not re.fullmatch(r"BK\d{4,6}", code) or code in seen or not isinstance(name, str) or not name.strip():
                    raise ValueError("Invalid industry identity")
                seen.add(code)
                net, extra, large, change = (float(item[k]) for k in ("f62", "f66", "f72", "f3"))
                if not all(map(math.isfinite, (net, extra, large, change))) or abs(net-extra-large) > max(2, abs(net)*1e-6):
                    raise ValueError("Invalid industry flow buckets")
                stamp = datetime.fromtimestamp(item["f124"], SHANGHAI)
                if stamp.timestamp() <= 0 or stamp > datetime.now(SHANGHAI):
                    raise ValueError("Invalid industry timestamp")
                stamps.append(stamp)
                rows.append({"代码": code, "行业": name, "涨跌幅": change, "净额(亿)": net / 1e8,
                             "行情时间": stamp.isoformat()})
            if len(rows) == total:
                break
        if len({stamp.date() for stamp in stamps}) != 1:
            raise ValueError("Mixed industry sessions")
        try:
            calendar = calendar_from_rows(szse_calendar_rows(session, now, timeout), now, exchange="SZSE")
        except (requests.RequestException, TypeError, ValueError, KeyError):
            calendar = {}
    fetched = datetime.now(SHANGHAI)
    states = {classify_time(stamp.isoformat(), fetched, calendar)[:2] for stamp in set(stamps)}
    mode, stale = states.pop() if len(states) == 1 else ("snapshot_unverified", None)
    return rows, {"source": "Eastmoney clist", "classification": "Eastmoney industry",
                  "endpoint": ENDPOINT, "as_of": min(stamps).isoformat(), "data_mode": mode,
                  "fetched_at": fetched.isoformat(), "stale": stale, "unit": "亿元",
                  "calendar_source": calendar.get("source"), "total_rows": total}
