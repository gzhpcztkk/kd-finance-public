"""Dated reference quotes. A poll reads two public HTTPS batches and never sends alerts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from math import isfinite
import re
import subprocess
from zoneinfo import ZoneInfo

CN = ZoneInfo("Asia/Shanghai")
HK = ZoneInfo("Asia/Hong_Kong")
NY = ZoneInfo("America/New_York")
CT = ZoneInfo("America/Chicago")
ZONES = {"A": CN, "HK": HK, "US": NY, "FX": NY, "CFD": CT}

# Public code, display name, venue, Tencent symbol, Sina symbol.
INSTRUMENTS = (
    ("000001.SH", "上证指数", "A", "sh000001", "sh000001"),
    ("399001.SZ", "深证成指", "A", "sz399001", "sz399001"),
    ("399006.SZ", "创业板指", "A", "sz399006", "sz399006"),
    ("HSI", "恒生指数", "HK", "r_hkHSI", "rt_hkHSI"),
    ("SPX", "标普500", "US", "us.INX", "gb_inx"),
    ("IXIC", "纳斯达克综合", "US", "us.IXIC", "gb_ixic"),
    ("DJI", "道琼斯工业", "US", "us.DJI", "gb_dji"),
    ("USDCNH", "美元兑离岸人民币", "FX", None, "fx_susdcnh"),
    ("GC.CFD", "纽约黄金CFD", "CFD", None, "hf_GC"),
    ("CL.CFD", "纽约原油CFD", "CFD", None, "hf_CL"),
    ("ES.CFD", "标普500期指CFD", "CFD", None, "hf_ES"),
)
# NYSE published holiday/abbreviated core sessions, https://www.nyse.com/trade/hours-calendars
US_HOLIDAYS = {
    2026: "0101 0119 0216 0403 0525 0619 0703 0907 1126 1225".split(),
    2027: "0101 0118 0215 0326 0531 0618 0705 0906 1125 1224".split(),
    2028: "0117 0221 0414 0529 0619 0704 0904 1123 1225".split(),
}
US_EARLY = {"20261127", "20261224", "20271126", "20280703", "20281124"}
# SSE annual closure notice and HKEX securities circulars CT/075/25 and CT/077/26.
ASIA_CLOSED = {
    ("A", 2026): "0101 0102 0216 0217 0218 0219 0220 0223 0406 0501 0504 0505 0619 0925 1001 1002 1005 1006 1007".split(),
    ("HK", 2026): "0101 0217 0218 0219 0403 0406 0407 0501 0525 0619 0701 1001 1019 1225".split(),
    ("HK", 2027): "0101 0208 0209 0326 0329 0405 0513 0609 0701 0916 1001 1008 1227".split(),
}
HK_EARLY = {"20260216", "20261224", "20261231", "20270205", "20271224", "20271231"}
FRESH_SECONDS = 120


def phase(market, when):
    """Scheduled weekly window; open_window alone is never proof of an open market."""
    local = when.astimezone(ZONES[market])
    day = local.weekday()
    hm = local.hour * 100 + local.minute
    if market in ("FX", "CFD"):
        reopen = 1700
        close = 1600 if market == "CFD" else 1700
        if day == 5 or (day == 4 and hm >= close) or (day == 6 and hm < reopen):
            return "weekend"
        if market == "CFD" and close <= hm < reopen:
            return "daily_break"
        return "open_window"
    if day >= 5:
        return "weekend"
    if market == "US":
        if local.year not in US_HOLIDAYS:
            return "calendar_unverified"
        if local.strftime("%m%d") in US_HOLIDAYS[local.year]:
            return "holiday"
        end = 1300 if local.strftime("%Y%m%d") in US_EARLY else 1600
        opened = 930 <= hm < end
    elif local.strftime("%m%d") in ASIA_CLOSED.get((market, local.year), ()):
        return "holiday"
    elif market == "HK" and local.strftime("%Y%m%d") in HK_EARLY:
        opened = 930 <= hm < 1210
    else:
        lunch = 1130 if market == "A" else 1200
        end = 1500 if market == "A" else 1610
        opened = 930 <= hm < lunch or 1300 <= hm < end
    return "open_window" if opened else "outside_session"


def _batch(source):
    index = 3 if source == "腾讯" else 4
    symbols = ",".join(item[index] for item in INSTRUMENTS if item[index])
    base = "https://qt.gtimg.cn/q=" if source == "腾讯" else "https://hq.sinajs.cn/list="
    command = ["curl", "--silent", "--show-error", "--fail", "--compressed",
               "--connect-timeout", "2", "--max-time", "4", "--max-filesize", "120000",
               "--referer", "https://finance.sina.com.cn/", base + symbols]
    try:
        raw = subprocess.run(command, capture_output=True, timeout=4.5, check=True).stdout
        body = raw.decode("gb18030")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}
    return dict(re.findall(r'(?:v_|var hq_str_)([\w.]+)="([^"\n]+)";', body))


def _number(value):
    result = float(value)
    if not isfinite(result):
        raise ValueError("invalid number")
    return result


def _quote(source, symbol, market, raw):
    if source == "腾讯":
        fields = raw.split("~")
        expected = symbol.removeprefix("r_hk") if market == "HK" else symbol[2:]
        if fields[2] != expected:
            raise ValueError("identity mismatch")
        fmt = {"A": "%Y%m%d%H%M%S", "HK": "%Y/%m/%d %H:%M:%S", "US": "%Y-%m-%d %H:%M:%S"}[market]
        stamp = datetime.strptime(fields[30], fmt).replace(tzinfo=ZONES[market])
        price, previous = fields[3], fields[4]
    else:
        fields = raw.split(",")
        if market == "A":
            price, previous = fields[3], fields[2]
            stamp = datetime.strptime(f"{fields[30]} {fields[31]}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN)
        elif market == "HK":
            if fields[0] != "HSI":
                raise ValueError("identity mismatch")
            price, previous = fields[6], fields[3]
            stamp = datetime.strptime(f"{fields[17]} {fields[18]}", "%Y/%m/%d %H:%M:%S").replace(tzinfo=HK)
        elif market == "US":
            price, previous = fields[1], fields[26]
            # The Beijing publication stamp (field 3) may advance after the quoted market time.
            clock, abbreviation = fields[25].rsplit(" ", 1)
            stamp = datetime.strptime(f"{fields[29]} {clock}", "%Y %b %d %I:%M%p").replace(tzinfo=NY)
            if stamp.tzname() != abbreviation:
                raise ValueError("unverified US offset")
        else:
            if market == "FX":
                price = _number(fields[8])
                if price <= 0:
                    raise ValueError("invalid price")
                stamp = datetime.strptime(f"{fields[17]} {fields[0]}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN)
                return stamp, price, _number(fields[10])
            else:
                price, previous, day, clock = fields[0], fields[7], fields[12], fields[6]
            stamp = datetime.strptime(f"{day} {clock}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN)
    price, previous = _number(price), _number(previous)
    if price <= 0 or previous <= 0:
        raise ValueError("invalid price")
    return stamp, price, round(_number(100 * (price / previous - 1)), 4)


def collect(now):
    """A naive caller clock uses Shanghai. An absent or future source clock never qualifies."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=CN)
    sources = ("腾讯", "新浪")
    with ThreadPoolExecutor(max_workers=2) as pool:
        batches = dict(zip(sources, pool.map(_batch, sources)))
    phases = {market: phase(market, now) for market in ZONES}
    valid = dict.fromkeys(sources, 0)
    rows = []
    for code, name, market, tencent, sina in INSTRUMENTS:
        row = dict(code=code, name=name, market=market, price=None, change_pct=None, stamp=None,
                   state="unverified", source=None, reason="no_valid_dated_quote")
        options = []
        for source, symbol in zip(sources, (tencent, sina)):
            if not symbol or symbol not in batches[source]:
                continue
            try:
                stamp, price, pct = _quote(source, symbol, market, batches[source][symbol])
            except (ValueError, IndexError, OverflowError):
                continue
            age = now.timestamp() - stamp.timestamp()
            if age < 0:
                continue
            valid[source] += 1
            fresh = phases[market] == phase(market, stamp) == "open_window" and age <= FRESH_SECONDS
            options.append((fresh, stamp.timestamp(), source, stamp, price, pct))
        if options:
            fresh, _, source, stamp, price, pct = max(options)
            reason = phases[market] if phases[market] != "open_window" else ("recent_quote" if fresh else "stale_or_outside_session")
            row.update(price=price, change_pct=pct, stamp=stamp.isoformat(), state="fresh" if fresh else "last",
                       source=source, reason=reason)
        rows.append(row)
    coverage = {state: sum(row["state"] == state for row in rows) for state in ("fresh", "last", "unverified")}
    coverage.update(total=len(rows), sources=valid, phase=phases, missing=[r["code"] for r in rows if r["state"] == "unverified"])
    return {"rows": rows, "coverage": coverage}
