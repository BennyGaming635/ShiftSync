from unittest import TestCase

from updates import eligible_release, selected_release, version_tuple


class ChannelTests(TestCase):
    def test_beta_builds_advance_numerically_and_stable_wins_same_version(self):
        self.assertLess(version_tuple('v1.6.1-beta.9'), version_tuple('v1.6.1-beta.10'))
        self.assertLess(version_tuple('v1.6.1-beta.999'), version_tuple('v1.6.1'))

    def test_regular_never_offers_beta_and_beta_can_take_new_stable(self):
        beta = {'tag_name':'v1.6.1-beta.12','prerelease':True}
        stable = {'tag_name':'v1.6.1','prerelease':False}
        self.assertFalse(eligible_release(beta, 'reg'))
        self.assertFalse(eligible_release({**beta,'prerelease':False}, 'reg'))
        self.assertTrue(selected_release(beta, '1.6.0', 'beta')['available'])
        self.assertTrue(selected_release(stable, '1.6.1-beta.12', 'beta')['available'])

    def test_return_to_regular_uses_full_installer(self):
        release = selected_release({'tag_name':'v1.6.0'}, '1.6.1-beta.12', 'reg')
        self.assertTrue(release['returning'])
        self.assertTrue(release['available'])
        self.assertIsNone(release['patch'])
