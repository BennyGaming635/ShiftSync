from datetime import datetime, timedelta, timezone


def worked_time(value, zone):
    try:
        wall = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError('Enter a date and time for the worked shift.') from None
    if wall.tzinfo or wall.second or wall.microsecond:
        raise ValueError('Enter the local time to the nearest minute.')
    candidates = {wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc) for fold in (0, 1)}
    valid = [item for item in candidates if item.astimezone(zone).replace(tzinfo=None) == wall]
    if len(valid) != 1:
        raise ValueError('This time is ambiguous or missing because of daylight saving. Choose another minute.')
    return valid[0]


def validate_breaks(entries, duration):
    if not isinstance(entries, list) or len(entries) > 12:
        raise ValueError('Enter up to twelve breaks for this shift.')
    if any(not isinstance(entry, dict) or type(entry.get('after')) is not int or
           type(entry.get('minutes')) is not int or type(entry.get('paid')) is not bool for entry in entries):
        raise ValueError('Break timing must be entered in whole minutes.')
    ordered = sorted(entries, key=lambda entry: entry['after'])
    end = 0
    for entry in ordered:
        after, minutes = entry['after'], entry['minutes']
        if after < end or minutes <= 0 or after + minutes > duration:
            raise ValueError('Breaks must fit within the shift and cannot overlap.')
        end = after + minutes
    if sum(entry['minutes'] for entry in ordered if not entry['paid']) >= duration:
        raise ValueError('Unpaid breaks must leave some paid time in the shift.')
    return [{key: entry[key] for key in ('after', 'minutes', 'paid')} for entry in ordered]


def clock_breaks(entries, begin, zone):
    if not isinstance(entries, list) or len(entries) > 12:
        raise ValueError('Enter up to twelve breaks for this shift.')
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('Enter a start, finish and type for each break.')
        start = worked_time(entry.get('begin'), zone)
        end = worked_time(entry.get('end'), zone)
        result.append({'after': (start - begin) // timedelta(minutes=1),
                       'minutes': (end - start) // timedelta(minutes=1),
                       'paid': entry.get('paid')})
    return result


def worked_entry(item, payload, zone, now=None):
    now = now or datetime.now(timezone.utc)
    begin = worked_time(payload.get('begin'), zone)
    end = worked_time(payload.get('end'), zone)
    if datetime.fromisoformat(item['begin']) > now or end > now:
        raise ValueError('Worked hours can only be recorded for shifts that have already happened.')
    duration = (end - begin) // timedelta(minutes=1)
    if not 0 < duration <= 1440:
        raise ValueError('A worked shift must last between 1 minute and 24 hours.')
    if abs((begin - datetime.fromisoformat(item['begin'])).total_seconds()) > 86400:
        raise ValueError('The worked start must be within 24 hours of the scheduled start.')
    breaks = (clock_breaks(payload['clock_breaks'], begin, zone)
              if 'clock_breaks' in payload else payload.get('entries'))
    return {'shift': {**item, 'begin': begin.isoformat(), 'end': end.isoformat()},
            'breaks': validate_breaks(breaks, duration)}


def worked_roster(shifts, entries, overrides):
    actuals = {uid: entry['shift'] for uid, entry in entries.items()}
    effective = {item['uid']: item for item in shifts} | actuals
    ordered = sorted(effective.values(), key=lambda item: item['begin'])
    if any(first['end'] > second['begin'] for first, second in zip(ordered, ordered[1:])):
        raise ValueError('Worked and rostered shifts overlap. Review the times before exporting pay.')
    return ordered, overrides | {uid: entry['breaks'] for uid, entry in entries.items()}
