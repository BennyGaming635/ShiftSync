from datetime import datetime
from unittest import TestCase
from zoneinfo import ZoneInfo
from punches import read_week, match_punches

def clock(day, value, zone):
    return datetime.combine(day, datetime.strptime(value, '%I:%M%p').time(), zone)
def shift(begin, end, location):
    return dict(uid=begin.isoformat(), begin=begin.isoformat(), end=end.isoformat(), location=location)
def zone(name):
    return ZoneInfo('Australia/Adelaide')

class PunchTests(TestCase):
    def test_week_crosses_year_and_preserves_extra_minute(self):
        rows = [(day, '', 'No Punches') for day in ('Mon 28th Dec', 'Tue 29th Dec', 'Wed 30th Dec', 'Thu 31st Dec',
                                                    'Fri 1st Jan', 'Sat 2nd Jan', 'Sun 3rd Jan')]
        rows[3] = (rows[3][0], '', 'Example Store\n5:00PM - 9:01PM\n4h01m Br0m')
        week, punches, skipped = read_week('28/12/2026', rows, shift, clock, zone)
        scheduled = dict(punches[0]['shift'], uid='shift-id')
        matched, review = match_punches({week:punches}, [scheduled], zone)
        self.assertEqual(matched['shift-id']['shift']['end'][11:16], '21:01')
        self.assertEqual(matched['shift-id']['breaks'], [])
        self.assertEqual((skipped, review), (0, []))
