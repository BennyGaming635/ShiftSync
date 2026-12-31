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
