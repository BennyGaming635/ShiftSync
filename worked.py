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
