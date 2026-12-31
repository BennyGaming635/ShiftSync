from unittest import TestCase
from payslips import compare_payslip, parse_cents, validate_payslip


class PayslipTests(TestCase):
    def test_money_understands_zero_and_rejects_precision_loss(self):
        self.assertIsNone(parse_cents('', 'Tax'))
        self.assertEqual(parse_cents('0.00', 'Tax'), 0)
        with self.assertRaises(ValueError):
            parse_cents('1.001', 'Tax')

    def test_variance_accounts_for_deductions_and_unexplained_difference(self):
        estimate = dict(categories={'Ordinary': 10000}, wages=15000, allowances=1000, deductions=2000, net=14000)
        actual = validate_payslip('2026-12-28', dict(ordinary='100', penalties='60', allowances='12',
                                  deductions='24', net='148.02'))
        result = compare_payslip(estimate, actual)
        self.assertEqual(result['comparisons'][-1]['difference'], 802)
        self.assertEqual(result['residual'], 2)
        self.assertIsNone(compare_payslip(None, actual)['residual'])
