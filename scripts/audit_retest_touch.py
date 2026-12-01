"""Audit a single A-share plan against same-day, end-labelled five-minute bars."""
import argparse
import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path


def price(value):
    return Decimal(str(value)).quantize(Decimal('0.01'))


def audit(bars, code, frozen, cutoff, lower, upper):
    if frozen.date() != cutoff.date() or frozen >= cutoff or not 0 < lower <= upper:
        raise ValueError('Require one valid intraday plan and an ordered price zone')
    by_end = {}
    for bar in bars:
        end = datetime.fromisoformat(bar['time'])
        if bar['ts_code'] != code or not frozen < end <= cutoff:
            continue
        if end in by_end and by_end[end] != bar:
            raise ValueError(f'Conflicting bars at {end}')
        by_end[end] = bar
    touches, missing, partial = [], [], []
    for hour, minute in [(9, 30), (13, 0)]:
        start = frozen.replace(hour=hour, minute=minute, second=0, microsecond=0)
        for step in range(24):
            begin = start + timedelta(minutes=5 * step)
            end = begin + timedelta(minutes=5)
            if not frozen < end <= cutoff:
                continue
            if begin < frozen:
                partial.append(end.isoformat(' '))
                continue
            bar = by_end.get(end)
            if bar is None or float(bar.get('vol', 0)) <= 0:
                missing.append(end.isoformat(' '))
                continue
            lo, hi = price(bar['low']), price(bar['high'])
            if lo <= 0 or hi < lo:
                raise ValueError(f'Invalid prices at {end}')
            if lo <= upper and hi >= lower:
                touches.append(dict(end=str(end), low=str(lo), high=str(hi),
                                    close=str(price(bar['close'])), volume=bar['vol']))
    return dict(code=code, frozen=str(frozen), cutoff=str(cutoff), zone=[str(lower), str(upper)],
                matched_bars=touches, missing_bars=missing, straddling_bars=partial,
                interpretation='bar_range_only')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('file', 'code', 'frozen', 'cutoff', 'lower', 'upper'):
        parser.add_argument(name)
    args = parser.parse_args()
    result = audit(json.loads(Path(args.file).read_text()), args.code,
                   datetime.fromisoformat(args.frozen), datetime.fromisoformat(args.cutoff),
                   Decimal(args.lower), Decimal(args.upper))
    print(json.dumps(result, ensure_ascii=False, indent=2))
