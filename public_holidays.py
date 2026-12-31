import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

JURISDICTIONS = {
    'ACT': ('Australian Capital Territory', 'Australia/Sydney'),
    'NSW': ('New South Wales', 'Australia/Sydney'),
    'NT': ('Northern Territory', 'Australia/Darwin'),
    'QLD': ('Queensland', 'Australia/Brisbane'),
    'SA': ('South Australia', 'Australia/Adelaide'),
    'TAS': ('Tasmania', 'Australia/Hobart'),
    'VIC': ('Victoria', 'Australia/Melbourne'),
    'WA': ('Western Australia', 'Australia/Perth'),
    'JBT': ('Jervis Bay Territory', 'Australia/Sydney'),
    'NI': ('Norfolk Island', 'Pacific/Norfolk'),
    'CX': ('Christmas Island', 'Indian/Christmas'),
    'CC': ('Cocos (Keeling) Islands', 'Indian/Cocos'),
    'NZ': ('New Zealand', 'Pacific/Auckland'),
}

BUNDLED = json.loads(Path(__file__).with_name('australian_holidays.json').read_text('utf-8'))
BUNDLED += json.loads(Path(__file__).with_name('new_zealand_holidays.json').read_text('utf-8'))
CATALOG = []
YEARS = []
AREAS = {}
FAIR_WORK = frozenset(('ACT', 'NSW', 'NT', 'QLD', 'SA', 'TAS', 'VIC', 'WA'))
CUSTOM = re.compile(r'(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2})\s*[-–]\s*(\d{2}:\d{2}))?')


def use_official_updates(updates):
    def superseded(item):
        year, code = item['date'][:4], item['jurisdiction']
        if 'area' in item:
            return f'{code}-{year}' in updates
        return year in updates and code in FAIR_WORK | {'JBT'}

    merged = [item for item in BUNDLED if not superseded(item)]
    for rows in updates.values():
        merged.extend(rows)
        merged.extend({**item, 'jurisdiction': 'JBT'} for item in rows if item['jurisdiction'] == 'ACT')
    CATALOG[:] = merged
    YEARS[:] = sorted({item['date'][:4] for item in CATALOG if item['jurisdiction'] in FAIR_WORK
                       and 'area' not in item})
    AREAS.update({code: sorted({item['area'] for item in CATALOG
                                if item['jurisdiction'] == code and 'area' in item}, key=str.casefold)
                  for code in JURISDICTIONS})


use_official_updates({})


def local_minute(value):
    hours, minutes = map(int, value.split(':'))
    if minutes > 59 or hours > 24 or (hours == 24 and minutes):
        raise ValueError('Use a time from 00:00 to 24:00.')
    return hours * 60 + minutes


def custom_holidays(value):
    entries = []
    for label in re.split(r'[,\n]', value):
        label = label.strip()
        if not label:
            continue
        match = CUSTOM.fullmatch(label)
        if not match:
            raise ValueError('Use YYYY-MM-DD or YYYY-MM-DD HH:MM-HH:MM for extra holidays.')
        day, start, end = match.groups()
        date.fromisoformat(day)
        start, end = (local_minute(start), local_minute(end)) if start else (0, 1440)
        if start >= end:
            raise ValueError('A holiday must end after it starts. Enter a separate date after midnight.')
        entries.append(dict(date=day, name='Extra public holiday', start=start, end=end, area='Custom'))
    return entries


def active_holidays(settings):
    code = settings.get('jurisdiction', 'SA')
    selected = set(settings.get('holiday_areas', []))
    observation = settings.get('nz_observation', 'observed')
    statewide = [item for item in CATALOG if item['jurisdiction'] == code and 'area' not in item and
                 item.get('observation', observation) == observation]
    regional = [item for item in CATALOG if item['jurisdiction'] == code and item.get('area') in selected]
    replaced = {item['replaces'] for item in regional if 'replaces' in item}
    active = [item for item in statewide if item['date'] not in replaced] + regional
    official_days = {item['date'] for item in active}
    # Existing date-only additions should not widen a known official part-day.
    extras = [item for item in custom_holidays(settings.get('holiday', ''))
              if item['date'] not in official_days or (item['start'], item['end']) != (0, 1440)]
    return sorted(active + extras, key=lambda item: (item['date'], item['start'], item['name']))


def holiday_windows(settings):
    windows = defaultdict(list)
    for item in active_holidays(settings):
        windows[date.fromisoformat(item['date'])].append((item['start'], item['end']))
    return windows


def covered_years(code):
    return sorted({item['date'][:4] for item in CATALOG
                   if item['jurisdiction'] == code and 'area' not in item})
