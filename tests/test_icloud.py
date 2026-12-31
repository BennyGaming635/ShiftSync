from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from caldav.lib.error import AuthorizationError
from niquests.exceptions import Timeout

from icloud import icloud_calendar


class ICloudTests(TestCase):
    credentials = ('example@example.invalid', 'test-app-password')

    def test_connects_to_the_exact_calendar(self):
        target = SimpleNamespace(name='Work Shifts')
        with patch('icloud.DAVClient') as factory:
            client = factory.return_value.__enter__.return_value
            client.principal.return_value.get_calendars.return_value = [
                target, SimpleNamespace(name='Personal')
            ]
            with icloud_calendar(self.credentials, 'Work Shifts') as calendar:
                self.assertIs(calendar, target)
            factory.assert_called_once_with(url='https://caldav.icloud.com/',
                                            username=self.credentials[0], password=self.credentials[1],
                                            timeout=15, enable_rfc6764=False)

    def test_reports_a_missing_calendar_after_authentication(self):
        with patch('icloud.DAVClient') as factory:
            factory.return_value.__enter__.return_value.principal.return_value.get_calendars.return_value = []
            with self.assertRaisesRegex(ValueError, 'iCloud signed in'):
                with icloud_calendar(self.credentials, 'Work Shifts'):
                    self.fail('A missing calendar was accepted.')

    def test_does_not_expose_the_account_url_or_server_body(self):
        with patch('icloud.DAVClient') as factory:
            factory.return_value.__enter__.return_value.principal.side_effect = AuthorizationError(
                'https://caldav.icloud.com/private-id', reason='remote response', status=401)
            with self.assertRaisesRegex(ValueError, 'Apple declined') as failure:
                with icloud_calendar(self.credentials, 'Work Shifts'):
                    self.fail('An authentication failure was accepted.')
            self.assertNotIn('private-id', str(failure.exception))
            self.assertNotIn('remote response', str(failure.exception))

    def test_distinguishes_a_timeout_from_bad_credentials(self):
        with patch('icloud.DAVClient', side_effect=Timeout()):
            with self.assertRaisesRegex(ValueError, 'took too long'):
                with icloud_calendar(self.credentials, 'Work Shifts'):
                    self.fail('A timeout was accepted.')
