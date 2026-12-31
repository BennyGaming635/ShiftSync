from unittest import TestCase
from updates import RELEASES, selected_release, version_tuple


class UpdateTests(TestCase):
    def test_version_comparison_is_numeric(self):
        self.assertGreater(version_tuple('v1.10.0'), version_tuple('1.2.9'))
        result = selected_release({'tag_name':'v1.2.0'}, current='1.2.0')
        self.assertFalse(result['available'])
        with self.assertRaises(ValueError):
            version_tuple('v1.3.0-rc1')

    def test_an_update_only_links_to_the_project_asset(self):
        release = {'tag_name':'v1.3.0', 'body':'Changes', 'assets':[{
            'name':'ShiftSync-Setup.exe', 'browser_download_url':'https://example.com/installer.exe'}]}
        self.assertEqual(selected_release(release)['installer'], '')
        release['assets'][0]['browser_download_url'] = RELEASES + '/download/v1.3.0/ShiftSync-Setup.exe'
        self.assertTrue(selected_release(release)['installer'].endswith('/ShiftSync-Setup.exe'))
        self.assertEqual(selected_release(release)['notes'], 'Changes')
