from unittest import TestCase
from myjob_session import session_message, sign_in_required


class MyJobSessionTests(TestCase):
    def test_a_network_failure_does_not_mark_an_expired_session(self):
        self.assertFalse(sign_in_required(False, False))
        self.assertIn('connection', session_message(False))

    def test_confirmed_expiry_is_latched_until_successful_roster_sync(self):
        self.assertTrue(sign_in_required(False, True))
        self.assertTrue(sign_in_required(True, False))
        self.assertIn('sign-in', session_message(True))
