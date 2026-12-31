from datetime import date
from decimal import Decimal, InvalidOperation

FIELDS = ('ordinary', 'penalties', 'allowances', 'deductions', 'net')


def parse_cents(value, label):
    if value is None or value == '':
        return None
    try:
        money = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f'{label} must be a dollar amount.') from None
    if not money.is_finite() or not 0 <= money <= 1000000 or money * 100 != (money * 100).to_integral_value():
        raise ValueError(f'{label} must be between $0 and $1,000,000 with up to two decimal places.')
    return int(money * 100)


def validate_payslip(week, payload):
    if not isinstance(week, str) or date.fromisoformat(week).weekday() != 0:
        raise ValueError('Choose the pay week beginning on a Monday.')
    if not isinstance(payload, dict):
        raise ValueError('Enter payslip amounts for the selected week.')
    amounts = {key: parse_cents(payload.get(key), key.capitalize()) for key in FIELDS}
    if amounts['net'] is None:
        raise ValueError('Enter the net amount you were paid.')
    paid_on = payload.get('paid_on') or ''
    if paid_on:
        date.fromisoformat(paid_on)
    return {**amounts, 'paid_on': paid_on}


def compare_payslip(estimate, actual):
    if not estimate or 'missing' in estimate:
        return {'actual': actual, 'comparisons': [], 'residual': None}
    ordinary = estimate['categories']['Ordinary']
    expected = dict(ordinary=ordinary, penalties=estimate['wages']-ordinary,
                    allowances=estimate['allowances'], deductions=estimate['deductions'], net=estimate['net'])
    rows = []
    for key, value in expected.items():
        actual_value = actual[key]
        rows.append(dict(key=key, estimate=value, actual=actual_value,
                         difference=None if actual_value is None else actual_value-value))
    residual = None
    if all(row['difference'] is not None for row in rows):
        differences = {row['key']: row['difference'] for row in rows}
        residual = differences['net'] - (differences['ordinary'] + differences['penalties'] +
                                         differences['allowances'] - differences['deductions'])
    return {'actual': actual, 'comparisons': rows, 'residual': residual}
