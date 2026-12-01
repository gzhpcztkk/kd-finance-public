"""Exchange-time classification; wall-clock retrieval is never source time."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo('Asia/Shanghai')


def local_now():
    return datetime.now(SHANGHAI)


def apply_time_evidence(part, now, calendar):
    """Revalidate day precision without manufacturing a clock-time observation."""
    if part.get('dataMode') == 'cached_stale':
        return
    evidence=part.get('timeEvidence',{})
    if evidence.get('precision')!='trading_day':
        return
    day=part.get('asOf')
    mode,stale='snapshot_unverified',None
    try:
        valid=datetime.strptime(day,'%Y%m%d').date()<=now.date()
    except (ValueError,TypeError):
        valid=False
    if valid and evidence.get('value')==day and calendar.get('status')=='ok' and calendar.get('date')==now.strftime('%Y%m%d'):
        if evidence.get('basis')=='published_daily_dataset' and evidence.get('field')=='trade_date':
            current=(day==calendar.get('lastCompletedSession') and not (
                day<now.strftime('%Y%m%d') and calendar.get('isOpen') and now.time()>=time(9,15)))
            mode,stale=('daily_close',False) if current else ('historical_daily',True)
        elif evidence.get('basis')=='pool_date' and evidence.get('field')=='qdate':
            # This proves the topic's date, not the current membership or final close.
            mode,stale=('session_date_verified',None) if day==calendar.get('session') else ('historical_daily',True)
    part.update(dataMode=mode,stale=stale)
    for row in part.get('rows',[]):
        row.update(dataMode=mode,stale=stale)


def parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 14 and value.isdigit():
            result = datetime.strptime(value, '%Y%m%d%H%M%S').replace(tzinfo=SHANGHAI)
        elif len(value) >= 19:
            result = datetime.fromisoformat(value)
            if result.tzinfo is None:
                return None
            result = result.astimezone(SHANGHAI)
        else:
            return None
        return result
    except ValueError:
        return None


def calendar_from_rows(rows, now, *, exchange="SSE"):
    today = now.strftime('%Y%m%d')
    result = {'status':'unavailable',  'source':('SZSE official calendar' if exchange == 'SZSE' else 'Tushare trade_cal / SSE'),
              'checkedAt':now.isoformat(), 'fetchedAt':None, 'asOf':None, 'date':today, 'isOpen':None,
              'lastCompletedSession':None, 'previousCompletedSession':None, 'session':None,
              'note':'交易日历未验证；不根据工作日推断交易日。'}
    valid = {}
    for row in rows:
        day = str(row.get('cal_date', ''))
        if len(day) != 8 or not day.isascii() or not day.isdigit():
            continue
        try:
            datetime.strptime(day, '%Y%m%d')
        except ValueError:
            continue
        if row.get('exchange') == exchange and row.get('is_open') in (0, 1, '0', '1'):
            if day in valid:
                return result
            valid[day] = int(row['is_open'])
    if today not in valid:
        return result
    completed = sorted(day for day, opened in valid.items() if opened and
                       (day < today or (day == today and now.time() >= time(15))))
    if not completed:
        return result
    cursor = datetime.strptime(completed[-1], '%Y%m%d').date()
    while cursor <= now.date():
        if cursor.strftime('%Y%m%d') not in valid:
            return result
        cursor += timedelta(days=1)
    result.update(status='ok', fetchedAt=now.isoformat(), asOf=today, isOpen=bool(valid[today]), lastCompletedSession=completed[-1],
                  session=today if valid[today] else completed[-1], note=f'今日与最近已完成交易日均经 {exchange} 日历验证。')
    if len(completed) > 1:
        # A listed older open day is not necessarily the immediately preceding
        # session: every intervening calendar day must also be accounted for.
        cursor = datetime.strptime(completed[-2], '%Y%m%d').date()
        while cursor <= now.date() and cursor.strftime('%Y%m%d') in valid:
            cursor += timedelta(days=1)
        if cursor > now.date():
            result['previousCompletedSession'] = completed[-2]
    return result


def classify_time(value, now, calendar):
    """Return (mode, stale, source ISO); unproven timestamps never become live."""
    stamp = parse_time(value)
    if stamp is None or stamp > now:
        return 'snapshot_unverified', None, None
    iso = stamp.isoformat()
    day = stamp.strftime('%Y%m%d')
    today = now.strftime('%Y%m%d')
    if calendar.get('status') != 'ok' or calendar.get('date') != today:
        return 'snapshot_unverified', None, iso
    if day == calendar.get('lastCompletedSession') and stamp.time() >= time(15):
        if day < today and calendar.get('isOpen') and now.time() >= time(9,15):
            return 'historical', True, iso
        return 'latest_close', False, iso
    if day != today or not calendar.get('isOpen'):
        return 'historical', True, iso
    clock, source_clock = now.time(), stamp.time()
    if time(9, 15) <= source_clock < time(9, 30):
        return 'auction_snapshot', (now-stamp).total_seconds() > 120, iso
    continuous = time(9, 30) <= clock <= time(11, 30) or time(13) <= clock < time(14, 57)
    source_continuous = time(9, 30) <= source_clock <= time(11, 30) or time(13) <= source_clock < time(14, 57)
    if continuous and source_continuous and (now-stamp).total_seconds() <= 120:
        return 'live', False, iso
    if time(14, 57) <= source_clock < time(15):
        return 'auction_snapshot', (now-stamp).total_seconds() > 120, iso
    lunch = time(11, 30) < clock < time(13) and time(11, 29) <= source_clock <= time(11, 30)
    return 'intraday_snapshot', not lunch, iso
