from datetime import datetime, timezone
from unittest import TestCase
from zoneinfo import ZoneInfo

from worked import worked_entry


class ActualBreakTests(TestCase):
    def test_clock_breaks_cross_midnight_and_preserve_paid_type(self):
        item = {'uid':'fixture','begin':'2026-01-01T11:30:00+00:00'}
        worked = {'begin':'2026-01-01T22:00','end':'2026-01-02T03:00','clock_breaks':[
            {'begin':'2026-01-01T23:00','end':'2026-01-01T23:10','paid':True},
            {'begin':'2026-01-02T00:15','end':'2026-01-02T00:45','paid':False},
        ]}
        entry = worked_entry(item,worked,ZoneInfo('Australia/Adelaide'),datetime(2026,1,3,tzinfo=timezone.utc))
        self.assertEqual(entry['breaks'],[
            {'after':60,'minutes':10,'paid':True},{'after':135,'minutes':30,'paid':False}])
        worked['clock_breaks'][1]['end']='2026-01-02T03:10'
        with self.assertRaisesRegex(ValueError,'fit within the shift'):
            worked_entry(item,worked,ZoneInfo('Australia/Adelaide'),datetime(2026,1,3,tzinfo=timezone.utc))
