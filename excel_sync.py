from datetime import datetime, timedelta
import shutil


def write_weekly_pay(path, weeks, *, preview=False, expected=None):
    from win32com.client.dynamic import DumbDispatch

    if not path.is_file():
        raise ValueError('The Downloads workbook was not found.')
    excel = DumbDispatch('Excel.Application')
    book = None
    try:
        excel.DisplayAlerts = False
        excel.AutomationSecurity = 3
        book = excel.Workbooks.Open(str(path), 0, preview)
        if book.ReadOnly and not preview:
            raise ValueError('Close the tracker in Excel and try again. It opened read-only.')
        sheet = book.Worksheets.Item('Weekly pay')
        headers = {'C7': 'Week starting', 'E7': 'Ordinary hrs', 'O7': 'Shifts',
                   'S7': 'Actual net pay', 'V7': 'Notes'}
        if any(sheet.Range(cell).Value2 != label for cell, label in headers.items()):
            raise ValueError('The Weekly pay layout has changed.')
        last = sheet.UsedRange.Row + sheet.UsedRange.Rows.Count - 1
        dates = sheet.Range(f'C8:C{last}').Value2
        epoch = datetime(1904, 1, 1) if book.Date1904 else datetime(1899, 12, 30)
        row_for_week = {(epoch + timedelta(days=serial)).date().isoformat(): row
                        for row, (serial,) in enumerate(dates, 8) if isinstance(serial, (int, float))}
        prefix = 'Shift Sync minutes: '
        skipped = []
        writes, plan = [], []
        for week, minutes in weeks.items():
            row = row_for_week.get(week)
            if not row:
                skipped.append(week)
                plan.append({'action': 'Skip', 'item': week, 'detail': 'No row for this week'})
                continue
            notes = sheet.Range(f'V{row}')
            current_notes = notes.Value2
            actual = sheet.Range(f'S{row}').Value2
            inputs = sheet.Range(f'E{row}:O{row}')
            current = inputs.Value2[0]
            has_formula = inputs.HasFormula is not False
            occupied = current_notes is not None or any(value is not None for value in current) or has_formula
            owned = False
            if not has_formula and not notes.HasFormula and all(isinstance(v, (float, int)) for v in current):
                values = [v * 1440 for v in current[:10]] + [current[10]]
                if all(abs(v - round(v)) < 0.000001 for v in values):
                    owned = current_notes == prefix + ','.join(str(round(v)) for v in values)
            if actual is not None or (occupied and not owned):
                skipped.append(week)
                plan.append({'action': 'Skip', 'item': week, 'detail': 'Already paid or manually maintained'})
                continue
            if not owned and not any(minutes):
                continue
            marker = prefix + ','.join(map(str, minutes))
            if current_notes == marker:
                continue
            writes.append((row, minutes, marker))
            plan.append({'action': 'Update', 'item': week, 'detail': f'Weekly pay row {row}', 'values': minutes})
        if preview:
            return plan
        if expected is not None and plan != expected:
            raise ValueError('The workbook or worked hours changed. Preview the update again.')
        for row, minutes, marker in writes:
            sheet.Range(f'E{row}:O{row}').Value2 = (tuple(value / 1440 for value in minutes[:10]) + (minutes[10],),)
            sheet.Range(f'V{row}').Value2 = marker
        if writes:
            backup = path.with_suffix('.before-shift-sync.bak')
            if not backup.exists():
                shutil.copy2(path, backup)
            excel._FlagAsMethod('Calculate')
            book._FlagAsMethod('Save')
            excel.Calculate()
            book.Save()
        summary = f'{len(writes)} weeks updated in Excel.'
        if skipped:
            summary += ' Skipped existing, paid, or out-of-range weeks: ' + ', '.join(skipped) + '.'
        return summary
    finally:
        try:
            if book is not None:
                book.Close(False)
        finally:
            excel.Quit()

