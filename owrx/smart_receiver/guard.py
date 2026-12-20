# SPDX-License-Identifier: AGPL-3.0-or-later
"""DL0PTB V4 alpha: serialize receiver requests and scheduled decoder setup.

This gate is deliberately non-blocking at all entry points. Hardware callbacks
can run on monitor threads that another operation is waiting for. Never wait
for the gate from a callback, and never take it in a disconnect path.
"""
from threading import Lock
from math import isfinite
from pathlib import Path
import json
import secrets
import time

from . import ownership

operation_gate = Lock()


def availability(source, states):
    if source is None or not source.isEnabled() or source.isFailed():
        return "unavailable"
    if source.getState() not in (states.RUNNING, states.STOPPED):
        return "transition"
    return None


def change_reason(source, requester, receiver_type, client_classes, scheduler_type, handler):
    """Called under operation_gate; count real receiver sessions, not DSPs."""
    if any(isinstance(c, receiver_type) and c is not requester
           for c in list(source.getClients(client_classes.USER))):
        return "listeners"
    # Foreground listeners have priority over background services.
    # Native services are rescheduled when the receive window changes.
    return None


def valid_frequency(freq):
    return (isinstance(freq, (int, float)) and not isinstance(freq, bool)
            and freq >= 0 and (isinstance(freq, int) or isfinite(freq)))


# All allocation decisions and confirmation checks run under operation_gate.
# SdrSource.clients is insertion ordered; a receiver session is appended on attach
# and removed on departure. Internal DSP/spectrum clients never own a profile.
def raw_listeners(source, receiver_type, client_classes):
    users = [c for c in source.getClients(client_classes.USER)
             if isinstance(c, receiver_type) and not getattr(c, "_sr_closed", False)]
    # A narrowly scoped reconnect can recover the original first position.
    return tuple(sorted(users, key=lambda c: getattr(c, "_sr_restored_source", None) is not source))


def listeners(source, receiver_type, client_classes, policy=None):
    users = raw_listeners(source, receiver_type, client_classes)
    if policy is not None:
        ownership.sync(source, users, policy)
    return ownership.ordered(source, users)


def role(source, requester, receiver_type, client_classes, policy=None):
    users = listeners(source, receiver_type, client_classes, policy) if source is not None else ()
    owner = ownership.owner(source, users) if source is not None else None
    return "owner" if owner is requester else ("member" if owner is not None else "vacant") if requester in users else "none"


def profile_window(profile):
    try:
        c, rate, start = (profile[k] for k in ("center_freq", "samp_rate", "start_freq"))
        if not all(valid_frequency(x) for x in (c, rate, start)) or rate <= 0:
            return None
        return c-rate/2, c+rate/2, start
    except (KeyError, TypeError, ValueError):
        return None


def equivalent(a, b):
    # The explicit operator-approved map is necessary but not sufficient: recheck
    # live configuration so stale group definitions cannot allocate unrelated bands.
    x, y = profile_window(a), profile_window(b)
    if x is None or y is None:
        return False
    low, high = max(x[0], y[0]), min(x[1], y[1])
    return low < high and all(low <= v <= high for v in (x[2], y[2])) and "start_mod" in a and "start_mod" in b and isinstance(a["start_mod"], str) and bool(a["start_mod"]) and a["start_mod"] == b["start_mod"]


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("schema") == 1 else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def allocation_config():
    from .configuration import runtime
    return runtime()


def candidates(service, source, profile, allowed, states, mapping, policy, automatic=True):
    """Resolve candidates exclusively from the server's own map and live sources."""
    ref = source.getId() + "|" + profile
    names = service.getAvailableProfileNames()
    entry = mapping.get(ref)
    if automatic and (not isinstance(entry, dict) or not entry.get("automatic", True)):
        return []
    keys = [ref]
    if isinstance(entry, dict) and entry.get("native_name") == names.get(ref) and entry.get("group"):
        keys += [key for key, value in mapping.items() if key != ref and isinstance(value, dict)
                 and value.get("group") == entry["group"] and value.get("automatic", True) and value.get("native_name") == names.get(key)]
    result = []
    for key in keys:
        try:
            sid, pid = key.split("|")
            target = service.getSource(sid)
            if availability(target, states) or pid not in target.getProfiles():
                continue
            if target.isLocked(pid) and not allowed:
                continue
            if key != ref and not equivalent(source.getProfiles()[profile], target.getProfiles()[pid]):
                continue
            result.append((target, pid))
        except (KeyError, ValueError, TypeError):
            continue
    return result


def priority(source, profile, mapping, policy):
    entry = mapping.get(source.getId()+"|"+profile, {})
    if isinstance(entry, dict) and "priority" in entry:
        return -entry["priority"]
    group = entry.get("group") if isinstance(entry, dict) else None
    preferences = policy.get("group_priorities", {})
    order = preferences.get(group, []) if isinstance(preferences, dict) else []
    if not isinstance(order, list):
        order = []
    return order.index(source.getId()) if source.getId() in order else len(order)


def active_matches(source, profile, states):
    if source.getState() != states.RUNNING or source.getProfileId() != profile:
        return False
    try:
        props = source.getProps()
        configured = source.getProfiles()[profile]
        # A manually moved receive window is not the same nominal profile.
        return all(props[k] == configured[k] for k in ("center_freq", "samp_rate"))
    except (KeyError, TypeError):
        return False


def choose(candidates_, requester, receiver_type, classes, states, mapping, policy):
    ranked = []
    for source, profile in candidates_:
        users = listeners(source, receiver_type, classes, policy)
        same = source.getProfileId() == profile
        matching = active_matches(source, profile, states)
        if matching:
            # Pack listeners onto a running matching receiver before retuning one.
            tier = 0 if users else 1
        elif same and source.getState() == states.RUNNING:
            # Do not silently join a manually moved window.
            continue
        elif any(c is not requester for c in users):
            continue
        else:
            tier = 2
        rank = (tier, -len(users) if tier == 0 else 0,
                priority(source, profile, mapping, policy),
                0 if source is requester.sdr else 1, source.getId(), profile)
        ranked.append((rank, source, profile))
    if ranked:
        _, source, profile = min(ranked, key=lambda x: x[0])
        return source, profile
    return None
