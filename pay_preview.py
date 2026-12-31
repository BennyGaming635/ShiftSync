from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import PurePosixPath
import posixpath
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

MAIN = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
CATEGORIES = ('Ordinary', 'Saturday', 'Sunday', 'Public holiday', '10 pm–midnight', 'Midnight–6 am')
CENT = Decimal('0.01')


def sheet_paths(book):
    manifest = ElementTree.fromstring(book.read('xl/workbook.xml'))
    links = ElementTree.fromstring(book.read('xl/_rels/workbook.xml.rels'))
    paths = {link.attrib['Id']: link.attrib['Target'] for link in links if link.get('TargetMode') != 'External'}
    names = {}
    for sheet in manifest.findall(f'.//{MAIN}sheet'):
        target = paths.get(sheet.get(REL + 'id'))
        if target:
            names[sheet.get('name')] = posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'xl/' + target)
    properties = manifest.find(MAIN + 'workbookPr')
    date1904 = properties is not None and properties.get('date1904') in ('true', '1')
    return names, datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)


def numeric_rows(book, name):
    path = PurePosixPath(name)
    if path.parts[:2] != ('xl', 'worksheets'):
        raise ValueError('Unsupported pay workbook layout.')
    if book.getinfo(name).file_size > 12 * 1024 * 1024:
        raise ValueError('Pay workbook sheet is too large to preview.')
    root = ElementTree.fromstring(book.read(name))
    for row in root.findall(f'.//{MAIN}row'):
        values = {}
        for cell in row.findall(MAIN + 'c'):
            value = cell.findtext(MAIN + 'v')
            if value is None or cell.get('t') not in (None, 'n'):
                continue
            number = Decimal(value)
            if number.is_finite():
                values[cell.get('r', '').rstrip('0123456789')] = number
        if values:
            yield values


@lru_cache(maxsize=4)
def _read_book(path, revision):
    with ZipFile(path) as book:
        sheets, epoch = sheet_paths(book)
        def rows(name):
            for row in numeric_rows(book, sheets[name]):
                yield row
        def dated(rows, column):
            return {(epoch + timedelta(days=int(row[column]))).date().isoformat(): row
                    for row in rows if 2 <= row.get(column, 0) <= 100000}
        return dated(rows('Rates'), 'B'), dated(rows('Weekly pay'), 'C')


def read_book(path):
    stat = path.stat()
    return _read_book(path, (stat.st_mtime_ns, stat.st_size))


def cents(value):
    return int(value.quantize(CENT, rounding=ROUND_HALF_UP) * 100)


def dollars(amount):
    return f'{Decimal(amount) / 100:.2f}'


def rate_amount(minutes, rate):
    return cents(Decimal(minutes) * rate / 60)


def estimate_week(week, data, rates, workbook):
    effective = max((day for day in rates if day <= week), default=None)
    if effective is None:
        return {'missing': 'No effective workbook rates for this week.'}
    date_rates = rates[effective]
    inputs = data['inputs']
    categories = {}
    for category, column, minutes in zip(CATEGORIES, 'EFGHIJ', inputs):
        rate = date_rates.get(column)
        if minutes and (rate is None or rate < 0):
            return {'missing': f'Enter the {category.lower()} rate in the Rates sheet.'}
        categories[category] = rate_amount(minutes, rate or Decimal(0))
    allowances = cents(date_rates.get('O', Decimal(0)) * inputs[10]) + cents(workbook.get('R', Decimal(0)))
    deductions = cents(workbook.get('P', Decimal(0))) + cents(workbook.get('Q', Decimal(0)))
    wages = sum(categories.values())
    return dict(categories=categories, wages=wages, allowances=allowances,
                deductions=deductions, gross=wages + allowances, net=wages + allowances - deductions,
                rate_week=effective)


def preview(path, weeks):
    if not weeks:
        return {}
    try:
        rates, workbook = read_book(path)
        return {week: estimate_week(week, detail, rates, workbook.get(week, {}))
                for week, detail in weeks.items()}
    except (OSError, BadZipFile, KeyError, ValueError, ArithmeticError, ElementTree.ParseError):
        return {week: {'missing': 'Save a compatible pay workbook with Rates and Weekly pay sheets.'}
                for week in weeks}
