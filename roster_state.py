from collections import defaultdict
from datetime import datetime, timedelta
from public_holidays import holiday_windows
from stores import store_holiday_settings, store_zone


def ordered(items):
    return sorted(items, key=lambda item: item['begin'])


def item_day(item, tz):
    return datetime.fromisoformat(item['begin']).astimezone(tz).date()


def describe(item, tz):
    begin = datetime.fromisoformat(item['begin']).astimezone(tz)
    end = datetime.fromisoformat(item['end']).astimezone(tz)
    end_label = end.strftime('%H:%M' if begin.date() == end.date() else '%a %d %b %H:%M')
    return f"{begin.strftime('%a %d %b %H:%M')}–{end_label}"


def reconcile(previous, incoming, source, scope, cancelled, tz):
    old = {item['uid']: item for item in previous}
    aliases = {item['observed_uid']: uid for uid, item in old.items()
               if item.get('source') == source and item.get('observed_uid')}
    new = {}
    for item in incoming:
        observed = item['uid']
        uid = aliases.get(observed, observed)
        candidate = {**item, 'uid': uid, 'source': source}
        if uid != observed:
            candidate['observed_uid'] = observed
        if uid in new and candidate != new[uid]:
            raise ValueError('Two shifts share an ID. Review the roster before syncing.')
        new[uid] = candidate
    missing = {
        uid: item for uid, item in old.items()
        if uid not in new and (uid in cancelled or
                               (item.get('source') == source and scope(item)))
    }
    unmatched = {
        uid: item for uid, item in new.items() if uid not in old
    }

    # MyJob lacks event IDs. Only infer moves for unambiguous same-day matches.
    def group(items, key):
        groups = defaultdict(list)
        for item in items.values():
            groups[key(item)].append(item)
        return groups

    if source == 'myjob':
        def same_day(item):
            return item_day(item, tz), item['location'].casefold()

        def same_week(item):
            day = item_day(item, tz)
            return day - timedelta(days=day.weekday()), item['location'].casefold(), duration(item)

        for key_for in (same_day, same_week):
            before, after = group(missing, key_for), group(unmatched, key_for)
            for key in before.keys() & after.keys():
                if len(before[key]) != 1 or len(after[key]) != 1:
                    continue
                prior, replacement = before[key][0], after[key][0]
                if abs((item_day(prior, tz) - item_day(replacement, tz)).days) > 2:
                    continue
                missing.pop(prior['uid'])
                unmatched.pop(replacement['uid'])
                new.pop(replacement['uid'])
                new[prior['uid']] = {**replacement, 'uid': prior['uid'],
                                     'observed_uid': replacement['uid']}

    active = ordered([item for uid, item in old.items() if uid not in missing and uid not in new]
                     + list(new.values()))
    if any(a['end'] > b['begin'] for a, b in zip(active, active[1:])):
        raise ValueError('The refreshed roster overlaps existing shifts. Review the source before syncing.')

    changes = []
    for uid, item in new.items():
        prior = old.get(uid)
        if prior is None:
            changes.append(('Added', describe(item, tz)))
        elif any(prior.get(k) != item.get(k) for k in ('begin', 'end', 'title', 'location', 'unpaid',
                                                      'notes', 'rest_lengths', 'meal_lengths')):
            moved = prior['begin'] != item['begin'] or prior['end'] != item['end']
            before, after = describe(prior, tz), describe(item, tz)
            changes.append(('Moved' if moved else 'Updated', f'{before} → {after}' if moved else after))
    changes.extend(('Cancelled', describe(item, tz)) for item in missing.values())
    return active, ordered(missing.values()), changes


def duration(item):
    return int((datetime.fromisoformat(item['end']) - datetime.fromisoformat(item['begin'])).total_seconds() / 60)


def combo_pairs(items, tz):
    items = ordered(items)
    for first, second in zip(items, items[1:]):
        if item_day(first, tz) != item_day(second, tz) or (
            first['location'].strip().casefold() != second['location'].strip().casefold()
        ):
            continue
        end = datetime.fromisoformat(first['end']).astimezone(tz)
        begin = datetime.fromisoformat(second['begin']).astimezone(tz)
        gap = int((begin - end).total_seconds() / 60)
        if gap >= 1:
            yield first, second, end, begin, gap


def combo_notes(items, tz):
    notes = defaultdict(list)
    for first, second, end, begin, gap in combo_pairs(items, tz):
        label = f'Combo shift · {gap} min gap ({end:%H:%M}–{begin:%H:%M})'
        notes[first['uid']].append(label)
        notes[second['uid']].append(label)
    return {uid: ' / '.join(parts) for uid, parts in notes.items()}


def upcoming_combo_reminders(items, tz, now, lead_minutes, seen):
    continuations = set()
    reminders = []
    for first, second, _, returning, _ in combo_pairs(items, tz):
        uid = first['uid']
        starts = datetime.fromisoformat(first['begin'])
        if uid not in continuations and uid not in seen and now < starts <= now + timedelta(minutes=lead_minutes):
            reminders.append(dict(id=uid, starts=starts.astimezone(tz).strftime('%H:%M'),
                                  returning=returning.strftime('%H:%M')))
        continuations.add(second['uid'])
    return reminders


def shift_breaks(item, settings, overrides):
    if item['uid'] in overrides:
        return overrides[item['uid']], 'Shift override'
    total = duration(item)
    roster_meals = item.get('meal_lengths')
    if roster_meals is None and item.get('unpaid') is not None:
        roster_meals = [item['unpaid']] if item['unpaid'] else []
    meal_count = int(total >= 300)
    rest_count = int(total >= 240)
    country = store_holiday_settings(settings, item['location']).get('jurisdiction')
    if country == 'NZ':
        meal_count = int(total > 240) + int(total > 720)
        rest_count = sum(total >= threshold for threshold in (120, 361, 600, 841))
    elif total >= 540:
        two_meals = (len(roster_meals) >= 2 if roster_meals is not None
                     else settings['long_shift'] == 'two_meals')
        meal_count, rest_count = (2, 1) if two_meals else (1, 2)
    meals = roster_meals if roster_meals is not None else [settings['meal_minutes']] * meal_count
    rests = item.get('rest_lengths')
    if rests is None:
        rests = [10] * rest_count
    if len(meals) >= 2 and len(rests) == 1:
        blocks = [(meals[0], False), (rests[0], True)] + [(length, False) for length in meals[1:]]
    else:
        blocks = ([(rests[0], True)] if rests else []) + [(length, False) for length in meals]
        blocks += [(length, True) for length in rests[1:]]
    free = max(0, total - sum(length for length, _ in blocks))
    elapsed = 0
    entries = []
    for index, (length, paid) in enumerate(blocks, 1):
        if length:
            entries.append(dict(after=elapsed + free * index // (len(blocks) + 1), minutes=length, paid=paid))
        elapsed += length
    label = 'Roster and break table' if roster_meals is not None or 'rest_lengths' in item else 'Break table'
    return entries, label


def pay_breakdown(items, settings, overrides, tz, empty_weeks):
    base_zone = tz
    windows_by_store = {}
    weeks = defaultdict(lambda: {'inputs': [0] * 11, 'unpaid': 0, 'paid_break': 0})
    for week in empty_weeks:
        weeks[week]
    for item in items:
        location = item['location']
        tz = store_zone(settings, location, base_zone)
        if location not in windows_by_store:
            windows_by_store[location] = holiday_windows(store_holiday_settings(settings, location))
        holidays = windows_by_store[location]
        begin = datetime.fromisoformat(item['begin'])
        day = begin.astimezone(tz).date()
        total = duration(item)
        breaks, _ = shift_breaks(item, settings, overrides)
        if breaks is None:
            raise ValueError('Set a default break rule or enter breaks for each shift to preview pay.')
        if any(entry['after'] < 0 or entry['after'] + entry['minutes'] > total for entry in breaks):
            raise ValueError(f'Review break timing for the shift on {day}.')
        if sum(entry['minutes'] for entry in breaks if not entry['paid']) >= total:
            raise ValueError(f'Unpaid breaks must leave some paid time in the shift on {day}.')
        weeks[(day - timedelta(days=day.weekday())).isoformat()]['inputs'][10] += 1
        break_minutes = {minute: entry['paid'] for entry in breaks
                         for minute in range(entry['after'], entry['after'] + entry['minutes'])}
        for minute in range(total):
            local = (begin + timedelta(minutes=minute)).astimezone(tz)
            day, weekday = local.date(), local.weekday()
            week = weeks[(day - timedelta(days=weekday)).isoformat()]
            if break_minutes.get(minute) is False:
                week['unpaid'] += 1
                continue
            if break_minutes.get(minute) is True:
                week['paid_break'] += 1
            local_minute = local.hour * 60 + local.minute
            holiday = any(start <= local_minute < end for start, end in holidays.get(day, ()))
            category = (3 if holiday else 2 if weekday == 6 else 1 if weekday == 5
                        else 4 if local.hour >= 22 else 5 if local.hour < 6 else 0)
            week['inputs'][category] += 1
    return dict(sorted(weeks.items()))
