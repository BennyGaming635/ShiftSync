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
