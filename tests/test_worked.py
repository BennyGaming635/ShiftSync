from datetime import datetime, timezone
from unittest import TestCase
from zoneinfo import ZoneInfo

from worked import worked_entry, worked_roster, worked_time


class WorkedTests(TestCase):
    def test_actuals_change_only_the_pay_input(self):
        scheduled = dict(uid='a', begin='2026-12-29T03:30:00+00:00', end='2026-12-29T06:30:00+00:00')
        entry = worked_entry(scheduled, dict(begin='2026-12-29T14:00', end='2026-12-29T18:00',
                            entries=[dict(after=120, minutes=10, paid=True)]),
                             ZoneInfo('Australia/Adelaide'), datetime(2027, 1, 1, tzinfo=timezone.utc))
        actual, breaks = worked_roster([scheduled], {'a': entry}, {})
        self.assertEqual(scheduled['end'], '2026-12-29T06:30:00+00:00')
        self.assertEqual(actual[0]['end'], '2026-12-29T07:30:00+00:00')
        self.assertEqual(breaks['a'][0]['minutes'], 10)
        self.assertEqual(worked_roster([], {'a': entry}, {})[0], actual)

    def test_ambiguous_local_time_requires_review(self):
        with self.assertRaisesRegex(ValueError, 'daylight saving'):
            worked_time('2026-04-05T02:30', ZoneInfo('Australia/Adelaide'))
