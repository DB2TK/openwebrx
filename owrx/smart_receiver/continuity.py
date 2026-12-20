# SPDX-License-Identifier: AGPL-3.0-or-later
"""Optional, bounded, one-use ownership recovery; all calls under operation_gate.

No reservation is held while a listener is disconnected. No identity/address
is used. Recovery is deliberately restricted to the same live receiver/profile
and the same successor, without retuning or attaching a different SDR.
"""
import hashlib
import secrets
import time
import weakref
from . import ownership
from collections import OrderedDict

TTL = 30
LIMIT = 512
_leases = OrderedDict()


def fingerprint(source):
    props = source.getProps()
    return (source.getProfileId(), props['center_freq'], props['samp_rate'])


def purge(now=None):
    now = time.monotonic() if now is None else now
    for key, record in list(_leases.items()):
        if record[0] <= now or record[1]() is None or record[3]() is None:
            _leases.pop(key, None)
    while len(_leases) > LIMIT:
        _leases.popitem(last=False)


def invalidate(source):
    for key, record in list(_leases.items()):
        if record[1]() is source:
            _leases.pop(key, None)


def offer(client, source, revision):
    fp = fingerprint(source)
    previous = getattr(client, '_sr_resume_offer', None)
    if not previous or previous[1:] != (source, fp, revision):
        previous = (secrets.token_urlsafe(32), source, fp, revision)
        client._sr_resume_offer = previous
    return previous[0]


def departing(client, source, users, revision):
    old = getattr(client, '_sr_resume_offer', None)
    client._sr_resume_offer = None
    if not old or len(users) < 2 or ownership.owner(source, users) is not client:
        return
    if old[1:] != (source, fingerprint(source), revision):
        return
    invalidate(source)
    key = hashlib.sha256(old[0].encode('ascii')).digest()
    lease = ownership.state(source)
    deadline = lease.deadline() if lease is not None else None
    expires = min(time.monotonic() + TTL, deadline) if deadline is not None else time.monotonic() + TTL
    _leases[key] = (expires, weakref.ref(source), old[2], weakref.ref(users[1]), revision, deadline)
    purge()


def recover(client, source, users, revision, token):
    purge()
    if not isinstance(token, str) or len(token) != 43 or not token.isascii():
        return False
    key = hashlib.sha256(token.encode('ascii')).digest()
    record = _leases.get(key)
    if not record:
        return False
    _, old_source, fp, successor, old_revision, deadline = record
    if (source is not old_source() or old_revision != revision or
            not users or client not in users or users[0] is client or
            ownership.owner(source, users) is not successor() or fingerprint(source) != fp):
        return False
    # Consume all grants for this source before promoting this exact session.
    if not ownership.restore(client, source, deadline):
        return False
    invalidate(source)
    client._sr_restored_source = source
    return True
