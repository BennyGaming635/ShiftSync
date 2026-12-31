from decimal import Decimal
from unittest import TestCase
from pay_preview import estimate_week, rate_amount


class PayPreviewTests(TestCase):
    def test_amounts_follow_the_effective_rate_week(self):
        rates = {'2026-01-01': {'E': Decimal('20')}, '2026-10-01': {
            'E': Decimal('30'), 'H': Decimal('60'), 'O': Decimal('1.25')}}
        week = {'inputs': [60, 0, 0, 90, 0, 0, 0, 0, 0, 0, 1]}
        estimate = estimate_week('2026-12-28', week, rates, {'P': Decimal('5'), 'R': Decimal('2')})
        self.assertEqual(estimate['categories']['Public holiday'], 9000)
        self.assertEqual(estimate['gross'], 12325)
        self.assertEqual(estimate['net'], 11825)

    def test_used_rate_can_be_missing_and_rounding_matches_excel(self):
        week = {'inputs': [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]}
        self.assertIn('missing', estimate_week('2026-01-05', week, {'2026-01-01': {}}, {}))
        self.assertEqual(rate_amount(1, Decimal('0.30')), 1)
