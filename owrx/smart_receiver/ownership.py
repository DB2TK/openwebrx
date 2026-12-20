# SPDX-License-Identifier: AGPL-3.0-or-later
"""Monotonic inactivity leases, evaluated under the existing operation gate.

A single daemon sweeps expired leases; every ownership decision independently
reconciles expiry. No per-listener timers, hardware changes or persisted identity.
"""
import time
import weakref
import logging
import threading
from .configuration import mode, options

logger = logging.getLogger(__name__)
_tracked = weakref.WeakSet()
_sweeper = None

def expire_due():
    """Run a bounded, non-blocking sweep, even with no foreground browser."""
    from .guard import operation_gate, raw_listeners
    from .receiver import _receiver_type, allocation_config
    from owrx.source import SdrClientClass
    if not operation_gate.acquire(blocking=False):
        return
    try:
        now = time.monotonic()
        due = [source for source in list(_tracked)
               if state(source) is not None and state(source).deadline() is not None
               and now >= state(source).deadline()]
        if not due:
            return
        policy = allocation_config()[1]
        for source in due:
            try:
                sync(source, raw_listeners(source, _receiver_type(), SdrClientClass), policy)
            except (KeyError, AttributeError, RuntimeError, TypeError):
                logger.debug("Unable to reconcile receiver ownership", exc_info=True)
    finally:
        operation_gate.release()

def _run_sweeper():
    while True:
        time.sleep(1)
        try:
            expire_due()
        except Exception:
            logger.exception("Ownership timeout sweep failed")

def _ensure_sweeper():
    # All callers hold operation_gate, so only one worker is started.
    global _sweeper
    if _sweeper is None:
        _sweeper = threading.Thread(target=_run_sweeper, name="smart-receiver-ownership", daemon=True)
        _sweeper.start()

def enabled(policy):
    return mode(policy) in ("owner", "smart_owner") and options(policy)["owner_timeout"]

class Lease:
    def __init__(self, duration):
        self.duration = duration
        self.queue = []
        self.owner = None
        self.vacant = None
        self.since = self.last = None
        self.policy = None

    def assign(self, client, now):
        self.owner = weakref.ref(client) if client is not None else None
        self.since = self.last = now if client is not None else None
        self.vacant = None
        if client is not None:
            client._sr_timed_out_source = None

    def current(self):
        return self.owner() if self.owner else None

    def deadline(self):
        return self.last + self.duration if self.last is not None else None

def state(source):
    return getattr(source, "_sr_lease", None)

def invalidate_owner(source, owner):
    from . import continuity
    continuity.invalidate(source)
    owner._sr_confirmation = None
    owner._sr_resume_offer = None
    owner._sr_restored_source = None

def sync(source, users, policy, now=None):
    if source is None:
        return None
    now = time.monotonic() if now is None else now
    old = state(source)
    if not enabled(policy) or not users:
        if old is not None:
            del source._sr_lease
        _tracked.discard(source)
        return None
    duration = options(policy)["owner_idle_minutes"] * 60
    lease = old
    if lease is None:
        lease = source._sr_lease = Lease(duration)
        _tracked.add(source)
        _ensure_sweeper()
        lease.queue = [weakref.ref(c) for c in users]
        lease.assign(users[0], now)
        lease.policy = {"settings": options(policy)}
        return lease
    # Duration changes apply to the existing owner and last real activity.
    # Never promote the original first listener merely because settings changed.
    if lease.duration != duration:
        from . import continuity
        continuity.invalidate(source)
        lease.duration = duration
    lease.policy = {"settings": options(policy)}
    queue = [r() for r in lease.queue if r() is not None and r() in users]
    queue += [c for c in users if c not in queue]
    owner = lease.current()
    if owner in queue:
        event = getattr(owner, "_sr_activity", None)
        # Activity belongs to this receiver and this lease, not to an old
        # profile, an expired owner, or someone else's browser.
        if event and event[0]() is source and lease.last < event[1] < lease.deadline() and lease.since <= event[1] <= now:
            lease.last = min(event[1], now)
        if now >= lease.deadline():
            deadline = lease.deadline()
            invalidate_owner(source, owner)
            owner._sr_timed_out_source = weakref.ref(source)
            queue.remove(owner)
            queue.append(owner)
            if len(queue) > 1:
                lease.assign(queue[0], now)
            else:
                lease.assign(None, now)
                lease.vacant = weakref.ref(owner)
                owner._sr_vacant_since = deadline
                if event and event[0]() is source and deadline <= event[1] <= now:
                    lease.assign(owner, now)
    else:
        vacant = lease.vacant() if lease.vacant else None
        eligible = [c for c in queue if c is not vacant]
        if eligible:
            lease.assign(eligible[0], now)
        elif vacant is not None and vacant in queue:
            # Sole expired listener can regain ownership by actually tuning,
            # never by polling or resending the same setting.
            event = getattr(vacant, "_sr_activity", None)
            if event and event[0]() is source and getattr(vacant, "_sr_vacant_since", float("inf")) <= event[1] <= now:
                lease.assign(vacant, now)
        else:
            lease.assign(queue[0] if queue else None, now)
    lease.queue = [weakref.ref(c) for c in queue]
    return lease

def ordered(source, users):
    lease = state(source)
    if lease is None:
        return users
    queue = [r() for r in lease.queue if r() is not None and r() in users]
    queue += [c for c in users if c not in queue]
    owner = lease.current()
    if owner in queue:
        queue.remove(owner)
        queue.insert(0, owner)
    return tuple(queue)

def owner(source, users):
    lease = state(source)
    return lease.current() if lease is not None else (users[0] if users else None)

def mark_activity(client, source, now=None):
    client._sr_activity = (weakref.ref(source), time.monotonic() if now is None else now)

def restore(client, source, deadline):
    lease = state(source)
    if lease is None:
        return deadline is None
    now = time.monotonic()
    if deadline is None or deadline <= now:
        return False
    lease.assign(client, now)
    lease.last = deadline - lease.duration
    return True

def remaining(source, client):
    lease = state(source)
    if lease is None or lease.current() is not client:
        return None
    return max(0, int((lease.deadline() - time.monotonic()) * 1000))
