import re
from datetime import datetime, timedelta

from stores import store_key

RANGE = re.compile(r'(\d{1,2}:\d{2}(?:\s*[AP]M)?)\s*[-–—]\s*(\d{1,2}:\d{2}(?:\s*[AP]M)?)', re.I)
TOTAL = re.compile(r'(\d+)\s*h\s*(\d{1,2})\s*m\s+Br\s*(\d+)\s*m', re.I)


def read_week(value, rows, make_shift, parse_time, zone_for):
    week = datetime.strptime(value, '%d/%m/%Y').date()
    if week.weekday() != 0:
        raise ValueError('My Time Punches did not show a Monday week start.')
    found, incomplete = [], 0
    day_index = 0
    for heading, scheduled, actual in rows:
        if heading.strip().casefold() == 'total hours':
            continue
        if day_index >= 7:
            raise ValueError('My Time Punches showed more than seven day rows.')
        day = week + timedelta(days=day_index)
        day_index += 1
        label = re.sub(r'(\d)(?:st|nd|rd|th)\b', r'\1', ' '.join(heading.split()), flags=re.I)
        if label.casefold() != f'{day:%a} {day.day} {day:%b}'.casefold():
            raise ValueError('The displayed time punch dates do not match the selected week.')
        actual = ' '.join(actual.split())
        if actual.casefold() in ('', 'no punches'):
            continue
        matches = list(RANGE.finditer(actual))
        for index, match in enumerate(matches):
            stop = matches[index + 1].start() if index + 1 < len(matches) else len(actual)
            total = TOTAL.search(actual, match.end(), stop)
            previous = found[-1] if found and found[-1]['day'] == day.isoformat() else None
            prior_total = TOTAL.search(actual, matches[index - 1].end(), match.start()) if index else None
            location = actual[prior_total.end() if prior_total else 0:match.start()].strip()
            if not location and previous:
                location = previous['shift']['location']
            if not total or not location:
                incomplete += 1
                continue
            tz = zone_for(location)
            begin, end = (parse_time(day, clock, tz) for clock in match.groups())
            if end <= begin:
                end += timedelta(days=1)
            item = make_shift(begin, end, location=location)
            minutes = int((datetime.fromisoformat(item['end']) - datetime.fromisoformat(item['begin'])).total_seconds() / 60)
            break_minutes = int(total[3])
            reported = int(total[1]) * 60 + int(total[2])
            if not 0 <= break_minutes < minutes or reported not in (minutes, minutes - break_minutes):
                incomplete += 1
                continue
            breaks = [dict(after=(minutes-break_minutes)//2, minutes=break_minutes, paid=False)] if break_minutes else []
            found.append(dict(day=day.isoformat(), shift=item, breaks=breaks))
        if not matches:
            incomplete += 1
    if day_index != 7:
        raise ValueError('My Time Punches did not include all seven day rows.')
    return week.isoformat(), found, incomplete


def match_punches(weeks, shifts, zone_for):
    claimed, review, ambiguous = {}, [], set()
    for entries in weeks.values():
        for entry in entries:
            punch = entry['shift']
            start = datetime.fromisoformat(punch['begin'])
            tz = zone_for(punch['location'])
            candidates = []
            for shift in shifts:
                if store_key(shift['location']) != store_key(punch['location']):
                    continue
                scheduled = datetime.fromisoformat(shift['begin'])
                if scheduled.astimezone(tz).date().isoformat() != entry['day']:
                    continue
                distance = abs((start - scheduled).total_seconds())
                if distance <= 10800:
                    candidates.append((distance, shift['uid']))
            candidates.sort()
            uid = candidates[0][1] if candidates and (len(candidates) == 1 or
                       candidates[0][0] < candidates[1][0]) else None
            if uid is None or uid in ambiguous:
                review.append(entry)
            elif uid in claimed:
                review.extend((claimed.pop(uid), entry))
                ambiguous.add(uid)
            else:
                claimed[uid] = entry
    return {uid: {**entry, 'shift': {**entry['shift'], 'uid': uid}}
            for uid, entry in claimed.items()}, review
