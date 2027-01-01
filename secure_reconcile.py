"""Synchronize one encrypted snapshot with explicit conflict resolution."""

from secure_transport import RevisionConflict, UNCHANGED
from secure_vault import fingerprint


def reconcile(vault, state, payload, preference='auto'):
    local_hash = fingerprint(payload)
    remote = vault.fetch(state['revision'] if preference == 'auto' else None)
    if remote is UNCHANGED:
        if local_hash == state['baseline']:
            return {'revision': state['revision'], 'baseline': local_hash}
        try:
            revision = vault.upload(payload, state['revision'])
        except RevisionConflict as error:
            return {'conflict': str(error)}
        return {'revision': revision, 'baseline': local_hash}
    if remote is None:
        if preference == 'local':
            revision = vault.upload(payload)
            return {'revision': revision, 'baseline': local_hash}
        return {'conflict': 'The online copy is missing. Keep this PC’s copy to recreate it.'}

    remote_hash = fingerprint(remote.content)
    if local_hash == remote_hash:
        return {'revision': remote.revision, 'baseline': local_hash}
    if preference == 'remote':
        return {'revision': remote.revision, 'baseline': remote_hash, 'incoming': remote.content}
    if preference == 'local' or (preference == 'auto' and remote_hash == state['baseline']):
        try:
            revision = vault.upload(payload, remote.revision)
        except RevisionConflict as error:
            return {'conflict': str(error)}
        return {'revision': revision, 'baseline': local_hash}
    if preference == 'auto' and local_hash == state['baseline']:
        return {'revision': remote.revision, 'baseline': remote_hash, 'incoming': remote.content}
    return {'conflict': 'Both devices changed. Choose which copy to keep, or download a local backup first.'}
