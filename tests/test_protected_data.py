import base64
import json
from unittest import TestCase
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from portable_backup import seal, unseal
from release_trust import verify_release
from updates import github_api_url, github_download_url


class ProtectedDataTests(TestCase):
    def test_portable_backup_rejects_changes_and_wrong_passphrase(self):
        data = {'format': 1, 'settings': {'country': 'NZ'}}
        password = 'correct horse fixture'
        encrypted = seal(data, password)
        self.assertEqual(unseal(encrypted, password), data)
        with self.assertRaises(ValueError):
            unseal(encrypted, 'another fixture password')
        with self.assertRaises(ValueError):
            unseal(encrypted[:-1] + bytes([encrypted[-1] ^ 1]), password)

    def test_release_manifest_cannot_be_reused_for_another_version(self):
        signer = Ed25519PrivateKey.generate()
        public = base64.b64encode(signer.public_key().public_bytes_raw()).decode()
        payload = json.dumps({'version': 'v1.5.0', 'assets': {'fixture': {'size': 20}}}).encode()
        envelope = json.dumps({'payload': base64.b64encode(payload).decode(),
                               'signature': base64.b64encode(signer.sign(payload)).decode()})
        with patch('release_trust.PUBLIC_KEY', public):
            self.assertEqual(verify_release(envelope, 'v1.5.0')['fixture']['size'], 20)
            with self.assertRaises(ValueError):
                verify_release(envelope, 'v1.5.1')

    def test_update_redirect_policies_are_https_and_host_specific(self):
        self.assertTrue(github_api_url('https://api.github.com/repos/test'))
        self.assertFalse(github_api_url('http://api.github.com/repos/test'))
        self.assertFalse(github_api_url('https://api.github.com.example.test/'))
        self.assertTrue(github_download_url('https://release-assets.githubusercontent.com/asset'))
        self.assertFalse(github_download_url('https://example.test/asset'))
