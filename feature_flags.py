"""Named build capabilities with a local kill switch for support and testing."""

import os


def feature_flags(*, secure_sync_available=False):
    disabled = {value.strip() for value in os.environ.get('SHIFTSYNC_DISABLE_FEATURES', '').split(',')}
    defaults = {'forecast': True, 'greeting': True, 'secure_sync': secure_sync_available}
    return {name: enabled and name not in disabled for name, enabled in defaults.items()}
