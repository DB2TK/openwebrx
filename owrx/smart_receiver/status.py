# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only aggregate Smart Receiver status (V4 wire protocol)."""
import json
import time
from owrx.sdr import SdrService
from owrx.jsons import Encoder
from owrx.source import SdrClientClass, SdrSourceState


def smart_receiver_action(self):
    """Read-only aggregate snapshot; not a reservation or allocation API."""
    from owrx.service import Services, ServiceDemodulatorChain
    from owrx.connection import OpenWebRxReceiverClient
    from .configuration import mode, runtime
    headers = {"Cache-Control": "no-store, max-age=0"}
    try:
        receivers = []
        for source_id, source in list(SdrService.getAllSources().items()):
            state = source.getState()
            enabled = bool(source.isEnabled())
            failed = bool(source.isFailed())
            profile_id = source.getProfileId()
            props = source.getProps()
            running = state is SdrSourceState.RUNNING and enabled and not failed
            handler = Services.handlers.get(source_id)
            # Decoder chains and BACKGROUND clients are distinct concepts.
            # Do not acquire the decoder or hardware locks in a status request.
            chains = (sum(isinstance(c, ServiceDemodulatorChain)
                          for c in list(handler.services))
                      if handler is not None and handler.source is source else 0)
            receivers.append({
                "id": source_id,
                "name": source.getName(),
                "enabled": enabled,
                "failed": failed,
                "state": state.value,
                "profile_id": profile_id,
                "profile_name": source.getProfiles()[profile_id]["name"],
                "listeners": sum(isinstance(c, OpenWebRxReceiverClient) for c in source.getClients(SdrClientClass.USER)),
                "background_clients": len(source.getClients(SdrClientClass.BACKGROUND)),
                "decoder_chains": chains,
                "center_freq": props["center_freq"] if running else None,
                "sample_rate": props["samp_rate"] if running else None,
            })
        data = {"schema": 1, "timestamp": int(time.time()), "receivers": receivers,
                "switch_guard": mode(runtime()[1]) != "classic", "smart_receiver_version": 4, "admin_version": "5.5-alpha1"}
    except (KeyError, RuntimeError):
        # Configuration can change while a snapshot is being collected.
        self.send_response(json.dumps({"error": "snapshot_unavailable"}), code=503,
                           content_type="application/json", headers=headers)
        return
    self.send_response(json.dumps(data, cls=Encoder),
                       content_type="application/json", headers=headers)
