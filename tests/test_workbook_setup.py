from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pay_preview import read_book
from workbook_setup import create_tracker, tracker_path


class WorkbookSetupTests(TestCase):
    def test_simple_tracker_preserves_existing_files_and_has_supported_columns(self):
        template = Path(__file__).resolve().parents[1] / 'templates' / 'weekly-pay.xlsx'
        with TemporaryDirectory() as directory:
            destination = Path(directory)
            original = destination / 'Shift Sync Weekly Pay.xlsx'
            original.write_bytes(b'Keep existing')
            created = create_tracker(destination, template)
            self.assertEqual(original.read_bytes(), b'Keep existing')
            self.assertEqual(created.name, 'Shift Sync Weekly Pay (2).xlsx')
            rates, weeks = read_book(created)
            self.assertTrue(rates)
            self.assertIn('2026-12-28', weeks)
            self.assertEqual(tracker_path(original, created.name), created)
            self.assertEqual(tracker_path(original, '../other.xlsx'), original)
