import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from update_bundle import build, stage
from updates import RELEASES, selected_release


class UpdateBundleTests(TestCase):
    def test_bundle_stages_only_changed_and_added_files(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            base, target, staged = (root / label for label in ('base', 'target', 'staged'))
            for folder in (base, target):
                (folder / 'engine').mkdir(parents=True)
                (folder / 'ShiftSyncDesktop.exe').write_bytes(b'unchanged')
            (base / 'engine/ShiftSyncEngine.exe').write_bytes(b'old')
            (target / 'engine/ShiftSyncEngine.exe').write_bytes(b'new')
            (base / 'retired.txt').write_text('retired')
            (target / 'added.txt').write_text('added')
            bundle = root / 'update.zip'

            build(base, target, '1.4.0', '1.5.0', bundle)
            with ZipFile(bundle) as archive:
                self.assertEqual(set(archive.namelist()),
                                 {'patch.json', 'files/engine/ShiftSyncEngine.exe', 'files/added.txt'})
            stage(bundle, staged, '1.4.0', '1.5.0')
            self.assertEqual((staged / 'files/engine/ShiftSyncEngine.exe').read_bytes(), b'new')
            changes = {file['path']: file for file in json.loads((staged / 'patch.json').read_text())['files']}
            self.assertIsNone(changes['retired.txt']['after'])
            self.assertNotIn('ShiftSyncDesktop.exe', changes)
            with self.assertRaises(ValueError):
                stage(bundle, root / 'wrong-version', '1.3.0', '1.5.0')

    def test_stage_rejects_path_outside_installation(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            bundle = root / 'update.zip'
            with ZipFile(bundle, 'w') as archive:
                archive.writestr('patch.json', json.dumps({
                    'base': '1.4.0', 'version': '1.5.0',
                    'files': [{'path': '../outside.txt', 'before': None, 'after': 'a' * 64}]}))
                archive.writestr('files/../outside.txt', 'unexpected')
            with self.assertRaises(ValueError):
                stage(bundle, root / 'staged', '1.4.0', '1.5.0')
            self.assertFalse((root / 'outside.txt').exists())

    def test_only_official_exact_base_asset_with_digest_enables_patch(self):
        name = 'ShiftSync-Update-v1.4.0-to-v1.5.0.zip'
        asset = {'name': name, 'size': 100, 'browser_download_url': f'{RELEASES}/download/v1.5.0/{name}'}
        release = {'tag_name': 'v1.5.0', 'assets': [asset]}
        self.assertIsNone(selected_release(release, current='1.4.0')['patch'])
        asset['digest'] = 'sha256:' + 'a' * 64
        self.assertEqual(selected_release(release, current='1.4.0')['patch']['size'], 100)
        self.assertIsNone(selected_release(release, current='1.3.0')['patch'])
