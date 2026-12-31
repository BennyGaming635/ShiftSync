from unittest import TestCase
from stores import store_holiday_settings, store_zone, validate_store


class StoreTests(TestCase):
    def test_local_area_and_time_zone_can_differ_from_defaults(self):
        profile = validate_store('Brighton', dict(address='42 Example Ave', jurisdiction='NSW',
                                 holiday_areas=['Walcha']))
        fallback = dict(zone='Australia/Adelaide', jurisdiction='SA', holiday='2027-02-01',
                        stores={'brighton': profile})
        self.assertEqual(store_zone(fallback, ' BRIGHTON ').key, 'Australia/Sydney')
        self.assertEqual(store_holiday_settings(fallback, 'Brighton')['holiday_areas'], ['Walcha'])
        self.assertEqual(store_holiday_settings(fallback, 'Other')['holiday'], '2027-02-01')
