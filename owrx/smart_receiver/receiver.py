# SPDX-License-Identifier: AGPL-3.0-or-later
"""V4 receiver operations, moved without changing allocation policy."""
import logging
import secrets
import threading
import time
import weakref
from owrx.sdr import SdrService
from owrx.source import SdrSourceState, SdrClientClass
from owrx.client import ClientRegistry
from .guard import (operation_gate, availability, change_reason, valid_frequency,
                    listeners, raw_listeners, role, allocation_config, candidates, choose)

from .configuration import mode, options as settings_options
from . import continuity, ownership

logger = logging.getLogger("owrx.connection")


def _receiver_type():
    # Lazy import: connection imports this mixin at module initialization.
    from owrx.connection import OpenWebRxReceiverClient
    return OpenWebRxReceiverClient


class SmartReceiverMixin:
    """Native receiver lifecycle and message dispatch integration."""

    def _srInit(self):
        self._sr_closed = False
        self._sr_confirmation = None
        self._sr_retry = None
        self._sr_retry_lock = threading.Lock()
        self._sr_initial_done = False
        self._sr_resume_offer = None
        self._sr_restored_source = None
        self._sr_role_last = -float("inf")
        self._sr_activity = None
        self._sr_timed_out_source = None
        self._sr_initialized_dsp = None

    def _srClose(self):
        # Never wait for the operation gate from a native disconnect callback.
        if not self._sr_closed and operation_gate.acquire(blocking=False):
            try:
                source = getattr(self, "sdr", None)
                if source is not None:
                    policy = allocation_config()[1]
                    users = listeners(source, _receiver_type(), SdrClientClass, policy)
                    if mode(policy) in ("owner", "smart_owner") and settings_options(policy)["resume_owner"]:
                        continuity.departing(self, source, users, policy.get("revision"))
                    self._sr_closed = True
                    listeners(source, _receiver_type(), SdrClientClass, policy)
            except (KeyError, TypeError, AttributeError, RuntimeError):
                logger.debug("Ownership recovery not available", exc_info=True)
            finally:
                self._sr_closed = True
                operation_gate.release()
        self._sr_closed = True
        self._sr_resume_offer = None
        self._sr_restored_source = None
        with self._sr_retry_lock:
            if self._sr_retry is not None:
                self._sr_retry.cancel()
                self._sr_retry = None

    def _srHandleMessage(self, message):
        if message["type"] == "setsdr":
            if "params" in message and "sdr" in message["params"]:
                target = message["params"]["sdr"]
                if isinstance(target, str) and target:
                    self.setSdr(target)
                else:
                    self._srReject("unavailable")

        elif message["type"] == "selectprofile":
            if "params" in message and "profile" in message["params"]:
                params  = message["params"]
                value = params["profile"]
                profile = value.split("|") if isinstance(value, str) else []
                if len(profile) == 2 and all(profile):
                    self.setProfile(profile[0], profile[1], self._allowed(params))
                else:
                    self._srReject("invalid_profile")

        elif message["type"] == "smart_receiver":
            params = message.get("params")
            if isinstance(params, dict):
                action = params.get("action")
                if action == "role":
                    # Do not let role polling monopolize the shared hardware gate.
                    now = time.monotonic()
                    if now - getattr(self, "_sr_role_last", -float("inf")) >= 1:
                        self._sr_role_last = now
                        self._srRole(resume=params.get("resume"), allowed=self._allowed(params))
                elif action in ("auto", "manual"):
                    value = params.get("profile")
                    parts = value.split("|") if isinstance(value, str) else []
                    if len(parts) == 2 and all(parts):
                        self.setProfile(*parts, allowed=self._allowed(params), automatic=action == "auto", smart_manual=action == "manual")
                    else:
                        self._srReject("invalid_profile")
                elif action == "confirm":
                    self._srConfirm(params.get("token"), self._allowed(params))
                elif action == "cancel":
                    request = self._sr_confirmation
                    if request and params.get("token") == request[0]:
                        self._sr_confirmation = None

        elif message["type"] == "setfrequency":
            # If the magic key is set in the settings, only allow
            # changes if it matches the received key
            if "params" in message and "frequency" in message["params"]:
                params = message["params"]
                freq   = params["frequency"]
                if self.stack["allow_center_freq_changes"] and self._allowed(params) and valid_frequency(freq):
                    self._srSetFrequency(freq)

    def _srReject(self, reason):
        # Do not reset/reconnect the SDR on rejection. Restore only the browser's
        # selected profile and publish a normal log_message for existing clients.
        if self._sr_closed:
            return False
        messages = {
            "listeners": "Other listeners are using the target receiver.",
            "background": "Background services are active on the target receiver.",
            "busy": "Another receiver operation is in progress. Try again.",
            "transition": "Receiver is changing state. Try again.",
            "unavailable": "Receiver unavailable.",
            "locked": "Profile is locked.",
            "invalid_profile": "Unknown profile.",
            "no_capacity": "No suitable receiver is available; your current reception is retained.",
            "alternative_available": "An alternative receiver is available. Select automatic or choose it manually.",
            "confirmation_expired": "The confirmation expired or receiver occupancy changed. Request again.",
            "policy_disabled": "This operation is disabled by the receiver policy.",
        }
        self.write_log_message("Smart Receiver: " + reason + " - " + messages.get(reason, reason))
        source = self.sdr
        if not self._sr_closed and source is not None:
            try:
                self.write_config({"sdr_id": source.getId(), "profile_id": source.getProfileId()})
            except KeyError:
                pass
        return False

    def _srChangeReason(self, source):
        if mode(allocation_config()[1]) == "classic":
            return None
        from owrx.service import Services
        from owrx.service.schedule import ServiceScheduler
        return change_reason(source, self, _receiver_type(), SdrClientClass,
                             ServiceScheduler, Services.handlers.get(source.getId()))

    def _srSync(self, source, policy=None):
        if source is not None:
            policy = allocation_config()[1] if policy is None else policy
            return listeners(source, _receiver_type(), SdrClientClass, policy)
        return ()

    def _srRecordActivity(self, source, guarded=False, policy=None):
        if self._sr_closed or source is None or self.sdr is not source:
            return
        locked = guarded or operation_gate.acquire(blocking=False)
        try:
            if locked:
                if policy is None:
                    # High-rate DSP tuning uses the last evaluated policy;
                    # every authorization/poll independently reloads config.
                    lease = ownership.state(source)
                    if lease is None:
                        return
                    policy = lease.policy
                self._srSync(source, policy)
            ownership.mark_activity(self, source)
            if locked:
                self._srSync(source, policy)
        finally:
            if locked and not guarded:
                operation_gate.release()

    def _srDspProperties(self, dsp, params, initial=False):
        # Native DSP validation and application remain authoritative.
        # The first parameter batch of every new DSP is initialization, not
        # user activity (WebSocket reconnects and profile changes recreate DSPs).
        source = self.sdr
        previous = getattr(self, "_sr_initialized_dsp", None)
        first = previous is None or previous() is not dsp
        keys = ("offset_freq", "mod", "low_cut", "high_cut", "secondary_mod",
                "secondary_offset_freq")
        def snapshot():
            return tuple(dsp.props[k] if k in dsp.props else None for k in keys)
        before = snapshot()
        dsp.setProperties(params)
        self._sr_initialized_dsp = weakref.ref(dsp)
        if not (first or initial) and before != snapshot() and self.dsp is dsp:
            try:
                self._srRecordActivity(source)
            except (KeyError, TypeError, AttributeError, RuntimeError):
                # Native tuning has already succeeded. An ownership bookkeeping
                # race must not break the receiver's personal demodulator.
                logger.debug("Unable to record tuning activity", exc_info=True)

    def _srSetFrequency(self, freq):
        if not operation_gate.acquire(blocking=False):
            return self._srReject("busy")
        try:
            if self._sr_closed:
                return False
            self._sr_confirmation = None
            source = self.sdr
            policy = allocation_config()[1]
            self._srSync(source, policy)
            reason = availability(source, SdrSourceState)
            if reason:
                return self._srReject(reason)
            if source.getProps()["center_freq"] == freq:
                return True
            reason = self._srChangeReason(source)
            if reason:
                return self._srReject(reason)
            continuity.invalidate(source)
            self._sr_resume_offer = None
            source.setCenterFreq(freq)
            if source.getProps()["center_freq"] == freq:
                self._srRecordActivity(source, guarded=True, policy=policy)
            return True
        finally:
            operation_gate.release()

    def _srEvent(self, event, **data):
        if not self._sr_closed:
            self.send({"type": "smart_receiver", "value": {"event": event, **data}})

    def _srRole(self, guarded=False, resume=None, allowed=False):
        if not guarded and not operation_gate.acquire(blocking=False):
            return
        try:
            source = self.sdr
            policy = allocation_config()[1]
            current = role(source, self, _receiver_type(), SdrClientClass, policy)
            payload = {"role": current, "profile": source.getId()+"|"+source.getProfileId() if source is not None else ""}
            if source is not None and current != "none" and not self._sr_closed:
                if mode(policy) in ("owner", "smart_owner") and settings_options(policy)["resume_owner"]:
                    if not availability(source, SdrSourceState) and (allowed or not source.isLocked(source.getProfileId())):
                        revision = policy.get("revision")
                        if resume and continuity.recover(self, source, listeners(source, _receiver_type(), SdrClientClass), revision, resume):
                            payload["role"] = "owner"
                            payload["resumed"] = True
                        if payload["role"] == "owner":
                            payload["resume_token"] = continuity.offer(self, source, revision)
                else:
                    self._sr_resume_offer = None
            if source is not None and ownership.enabled(policy):
                left = ownership.remaining(source, self)
                if payload["role"] == "owner" and left is not None:
                    payload.update(remaining_ms=left,
                                   warning_seconds=settings_options(policy)["owner_warning_seconds"])
                elif payload["role"] != "owner":
                    self._sr_resume_offer = None
                    expired = getattr(self, "_sr_timed_out_source", None)
                    if expired is not None and expired() is source:
                        payload["previous_owner_expired"] = True
            self._srEvent("role", **payload)
        except (KeyError, TypeError, AttributeError, RuntimeError):
            self._srEvent("role", role="none", profile="")
        finally:
            if not guarded:
                operation_gate.release()

    def _srCandidates(self, target, profile, allowed, automatic=True):
        mapping, policy = allocation_config()
        options = candidates(SdrService, target, profile, allowed, SdrSourceState, mapping, policy, automatic=automatic)
        return options, mapping, policy

    def _srChoose(self, options, mapping, policy):
        return choose(options, self, _receiver_type(), SdrClientClass, SdrSourceState, mapping, policy)

    def _srOfferConfirmation(self, target, profile, allowed, automatic, reference):
        policy = allocation_config()[1]
        if mode(policy) not in ("owner", "smart_owner") or not settings_options(policy)["force"]:
            return self._srReject("no_capacity" if automatic else "listeners")
        users = self._srSync(target, policy)
        if target is not self.sdr or not users or ownership.owner(target, users) is not self:
            return self._srReject("no_capacity" if automatic else "listeners")
        token = secrets.token_urlsafe(24)
        # Never grant a generic override: bind to this session, source, profile,
        # occupancy and old profile; check again under the gate on confirmation.
        self._sr_confirmation = (token, time.monotonic()+30, target, target.getProfileId(),
                                 profile, users, automatic, reference, policy.get("revision"), mode(policy))
        self._srEvent("confirm", token=token, others=len(users)-1, receiver=target.getName(),
                      current=target.getProfileName(), requested=target.getProfiles()[profile]["name"])
        return False

    def _srConfirm(self, token, allowed):
        if not operation_gate.acquire(blocking=False):
            return self._srReject("busy")
        try:
            request = getattr(self, "_sr_confirmation", None)
            self._sr_confirmation = None  # one use, even on failure
            policy = allocation_config()[1]
            if mode(policy) not in ("owner", "smart_owner") or not settings_options(policy)["force"]:
                return self._srReject("confirmation_expired")
            if self._sr_closed or not request or not isinstance(token, str) or token != request[0]:
                return self._srReject("confirmation_expired")
            _, expires, target, old, profile, users, automatic, reference, revision, original_mode = request
            if revision != policy.get("revision") or original_mode != mode(policy):
                return self._srReject("confirmation_expired")
            if (time.monotonic() > expires or target is not self.sdr or
                SdrService.getSource(target.getId()) is not target or availability(target, SdrSourceState) or
                target.getProfileId() != old or profile not in target.getProfiles() or
                self._srSync(target, policy) != users or not users or ownership.owner(target, users) is not self):
                return self._srReject("confirmation_expired")
            if target.isLocked(profile) and not allowed:
                return self._srReject("locked")
            ref, ref_profile = reference
            if SdrService.getSource(ref.getId()) is not ref or ref_profile not in ref.getProfiles():
                return self._srReject("confirmation_expired")
            if mode(policy) == "smart_owner":
                options, mapping, policy = self._srCandidates(ref, ref_profile, allowed, automatic=automatic)
                if automatic and not any(s is target and p == profile for s, p in options):
                    return self._srReject("confirmation_expired")
                if self._srChoose(options, mapping, policy) is not None:
                    return self._srReject("alternative_available")
            return self._srApply(target, profile, forced_users=users[1:])
        finally:
            operation_gate.release()

    def setProfile(self, sdr: str, profile: str, allowed: bool = False, automatic: bool = False, smart_manual: bool = False):
        if not operation_gate.acquire(blocking=False):
            return self._srReject("busy")
        try:
            if self._sr_closed:
                return False
            self._sr_confirmation = None
            target = SdrService.getSource(sdr)
            if target is None or profile not in target.getProfiles():
                return self._srReject("invalid_profile")
            mapping, policy = allocation_config()
            current_mode = mode(policy)
            self._srSync(self.sdr, policy)
            self._srSync(target, policy)
            if automatic and current_mode not in ("smart", "smart_owner"):
                return self._srReject("policy_disabled")
            entry = mapping.get(sdr+"|"+profile, {})
            if smart_manual and (not settings_options(policy)["enabled"] or not entry or not entry.get("manual", True)):
                return self._srReject("policy_disabled")
            # A locked reference is never used to bypass key protection. In
            # automatic mode only eligible candidates may be selected.
            if not automatic and target.isLocked(profile) and not allowed:
                return self._srReject("locked")
            if automatic:
                options, mapping, policy = self._srCandidates(target, profile, allowed)
                chosen = self._srChoose(options, mapping, policy)
                if chosen is not None:
                    return self._srApply(*chosen)
                # Only the owner of the CURRENT receiver may override, and only
                # if it actually offers an eligible profile in this group.
                for source, pid in options:
                    if source is self.sdr and source.getProfileId() != pid:
                        return self._srOfferConfirmation(source, pid, allowed, True, (target, profile))
                return self._srReject("no_capacity")
            reason = availability(target, SdrSourceState)
            if reason:
                return self._srReject(reason)
            if target.getProfileId() != profile and self._srChangeReason(target):
                if current_mode not in ("owner", "smart_owner"):
                    return self._srReject("listeners")
                if role(target, self, _receiver_type(), SdrClientClass, policy) != "owner" or target is not self.sdr:
                    return self._srReject("listeners")
                if current_mode == "smart_owner":
                    options, mapping, policy = self._srCandidates(target, profile, allowed, automatic=False)
                    if self._srChoose(options, mapping, policy) is not None:
                        return self._srReject("alternative_available")
                return self._srOfferConfirmation(target, profile, allowed, False, (target, profile))
            return self._srApply(target, profile)
        finally:
            operation_gate.release()

    def _srApply(self, target, profile, forced_users=()):
        if self._sr_closed:
            return False
        policy = allocation_config()[1]
        users = self._srSync(target, policy)
        if forced_users and (target is not self.sdr or users != (self, *forced_users) or ownership.owner(target, users) is not self):
            return self._srReject("confirmation_expired")
        same = target.getProfileId() == profile
        # All callers hold the operation gate and have checked permission and occupancy.
        if target is not self.sdr or not same:
            thisChange = time.time()
            robotScore = 10 - (thisChange - self.lastProfileChange)
            self.lastProfileChange = thisChange
            if robotScore < 0:
                self.robotAlert = 0
            else:
                self.robotAlert += robotScore
            if self.robotAlert >= 30 and self.stack["bot_ban_enabled"]:
                ClientRegistry.getSharedInstance().banClient(self, 60 * 12)
                return False
        if not same:
            continuity.invalidate(target)
            self._sr_resume_offer = None
            target.activateProfile(profile)
            if target.getProfileId() != profile:
                return self._srReject("invalid_profile")
        if self._sr_closed or availability(target, SdrSourceState):
            return self._srReject("unavailable")
        self._srAttach(target)
        if self._sr_closed or self.sdr is not target:
            return self._srReject("unavailable")
        if not same:
            self._srRecordActivity(target, guarded=True, policy=policy)
        notify = not forced_users or settings_options(policy)["notify"]
        for user in forced_users if notify else ():
            if not user._sr_closed and user.sdr is target:
                try:
                    user.write_log_message("Smart Receiver: owner_changed - The profile owner changed the shared band.")
                    user._srEvent("owner_changed")
                except Exception:
                    logger.debug("Unable to notify departed listener", exc_info=True)
        self._srEvent("selected", profile=target.getId()+"|"+profile)
        self._srRole(guarded=True)
        return True

    def _srRetryDefault(self, token):
        with self._sr_retry_lock:
            if self._sr_retry is not token[0]:
                return
            self._sr_retry = None
        source = self.sdr
        if not self._sr_closed and (source is None or not source.isEnabled() or source.isFailed()
                                    or SdrService.getSource(source.getId()) is not source):
            self.setSdr()

    def _srDeferDefault(self):
        # Automatic failover/initial attach must not block a hardware callback.
        with self._sr_retry_lock:
            if not self._sr_closed and self._sr_retry is None:
                token = []
                timer = threading.Timer(0.5, self._srRetryDefault, args=(token,))
                token.append(timer)
                timer.daemon = True
                self._sr_retry = timer
                timer.start()

    def setSdr(self, id=None):
        if not operation_gate.acquire(blocking=False):
            if id is None:
                self._srDeferDefault()
                return False
            return self._srReject("busy")
        try:
            if self._sr_closed:
                return False
            self._sr_confirmation = None
            with self._sr_retry_lock:
                if self._sr_retry is not None:
                    self._sr_retry.cancel()
                    self._sr_retry = None
            target = SdrService.getSource(id) if id is not None else SdrService.getFirstSource()
            if id is None and target is None:
                self._srAttach(None)
                return False
            reason = availability(target, SdrSourceState)
            if reason:
                if id is None:
                    self._srDeferDefault()
                    return False
                return self._srReject(reason)
            if id is None and not getattr(self, "_sr_initial_done", self.sdr is not None):
                mapping, policy = allocation_config()
                options = settings_options(policy)
                if mode(policy) in ("smart", "smart_owner") and options["startup_auto"] and options["auto_default"]:
                    try:
                        pid = target.getProfileId()
                        if not target.isLocked(pid):
                            eligible = candidates(SdrService, target, pid, False, SdrSourceState, mapping, policy)
                            selected = self._srChoose(eligible, mapping, policy)
                            if selected is not None:
                                candidate, profile = selected
                                if candidate.getProfileId() != profile:
                                    continuity.invalidate(candidate)
                                    candidate.activateProfile(profile)
                                if not availability(candidate, SdrSourceState) and candidate.getProfileId() == profile:
                                    target = candidate
                    except (KeyError, TypeError, AttributeError, RuntimeError):
                        logger.warning("Smart Receiver initial allocation failed; using native default", exc_info=True)
            if availability(target, SdrSourceState):
                if id is None:
                    self._srDeferDefault()
                    return False
                return self._srReject("unavailable")
            self._srAttach(target)
            return True
        finally:
            operation_gate.release()

    def _srAttach(self, next):
        if self._sr_closed:
            return
        with self._sr_retry_lock:
            if self._sr_retry is not None:
                self._sr_retry.cancel()
                self._sr_retry = None
        policy = allocation_config()[1]
        # exit condition: no change
        if next == self.sdr and next is not None:
            self._srSync(next, policy)
            return

        self.stopDsp()
        self.stack.removeLayerByPriority(0)

        previous = self.sdr
        self._sr_resume_offer = None
        self._sr_restored_source = None
        self._sr_activity = None
        self._sr_timed_out_source = None
        if previous is not None:
            continuity.invalidate(previous)
            previous.removeClient(self)
            self._srSync(previous, policy)

        if self._sr_closed:
            return
        self.sdr = next

        if next is None:
            # exit condition: no sdrs available
            logger.warning("no more SDR devices available")
            self.handleNoSdrsAvailable()
            return

        next.addClient(self)
        self._srSync(next, policy)
        self._sr_initial_done = True
        if self._sr_closed:
            next.removeClient(self)

