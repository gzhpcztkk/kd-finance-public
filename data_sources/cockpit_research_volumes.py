"""Pure Tencent volume-unit verification against same-stock daily hand counts."""
import math


def normalize_tencent_volumes(bars, reference_rows):
    """Require one common 1x/100x scale and at least two positive sessions.

    Integer raw displays allow .5 raw unit (+1e-9 float boundary); decimal raw
    displays allow .011 raw unit. Never expand tolerance with the volume size.
    Evidence: one bounded 2026-10-26 same-date 600519 pair returned 180 integer
    Tencent values versus 177 fractional daily hand values; every difference
    was within .49 hand, consistent with integer display rounding. No board or
    stock identity is used to decide the scale.
    Paired zeros remain zero but do not establish a unit conversion.
    """
    reference = {row['date']: row['vol'] for row in reference_rows}
    candidates = {1, 100}
    positive_sessions = 0
    for bar in bars:
        if bar['date'] not in reference or isinstance(reference[bar['date']], bool):
            raise ValueError('VOLUME_UNIT_UNVERIFIED')
        try:
            hands = float(reference[bar['date']])
        except (ValueError, TypeError, OverflowError):
            raise ValueError('VOLUME_UNIT_UNVERIFIED') from None
        raw = bar['volumeHands']  # Candidate raw value; not published until verified.
        if not math.isfinite(hands) or hands < 0 or not math.isfinite(raw) or raw < 0:
            raise ValueError('VOLUME_UNIT_UNVERIFIED')
        if raw == hands == 0:
            continue
        if raw <= 0 or hands <= 0:
            raise ValueError('VOLUME_UNIT_UNVERIFIED')
        positive_sessions += 1
        tolerance = .5 + 1e-9 if float(raw).is_integer() else .011
        candidates &= {scale for scale in (1, 100) if
                       math.isfinite(hands * scale) and
                       abs(raw - hands * scale) <= tolerance}
    if positive_sessions < 2 or len(candidates) != 1:
        raise ValueError('VOLUME_UNIT_UNVERIFIED')
    multiplier = candidates.pop()
    return ([dict(bar, volumeHands=bar['volumeHands'] / multiplier) for bar in bars],
            multiplier, positive_sessions)
