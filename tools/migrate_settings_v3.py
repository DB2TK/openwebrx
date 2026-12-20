#!/usr/bin/env python3
"""Offline migration: generic SDRplay SoapyRemote -> dedicated sdrplay_remote.

No service operations, no live file changes, no station-specific identifiers.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import sys


def selectors(device):
    driver = device.get("remote_driver")
    identifier = device.get("device") or ""
    if not isinstance(identifier, str) or (driver is not None and not isinstance(driver, str)):
        raise ValueError("Invalid remote driver or device selector")
    values = {driver.strip()} if driver and driver.strip() else set()
    values.update(value.strip() for item in identifier.split(",")
                  for key, sep, value in [item.partition("=")]
                  if sep and key.strip() == "remote:driver" and value.strip())
    return values


def migrate(settings):
    result = copy.deepcopy(settings)
    sdrs = result.get("sdrs")
    if not isinstance(sdrs, dict):
        raise ValueError("settings.json has no valid sdrs dictionary")
    changed = []
    for sid, receiver in sdrs.items():
        if not isinstance(receiver, dict):
            raise ValueError("Invalid SDR dictionary")
        if receiver.get("type") != "soapy_remote":
            continue
        selected = selectors(receiver)
        profiles = receiver.get("profiles")
        if not isinstance(profiles, dict):
            raise ValueError("Invalid profiles dictionary on generic remote device")
        # A profile with a conflicting or profile-only selector must be reviewed.
        per_profile = set()
        for profile in profiles.values():
            if not isinstance(profile, dict):
                raise ValueError("Invalid remote profile dictionary")
            per_profile.update(selectors(profile))
        if "sdrplay" not in selected | per_profile:
            continue
        if selected != {"sdrplay"} or per_profile - {"sdrplay"}:
            raise ValueError("Ambiguous SDRplay selector; review device and profile configuration manually")
        if not receiver.get("remote") or not profiles:
            raise ValueError("SDRplay Remote requires an endpoint and profiles")
        receiver["type"] = "sdrplay_remote"
        receiver.pop("remote_driver", None)
        changed.append((sid, len(profiles)))
    return result, changed


def work_path(path):
    resolved = path.resolve()
    if any(resolved.is_relative_to(Path(p)) for p in ("/usr", "/etc", "/var", "/lib", "/opt")):
        raise ValueError("Use offline copies in a private working directory, not the live system")
    return resolved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="copy of settings.json")
    parser.add_argument("output", type=Path, nargs="?", help="new migrated JSON (never overwritten)")
    args = parser.parse_args()
    try:
        src = work_path(args.input)
        settings = json.loads(src.read_text(encoding="utf-8"))
        migrated, changed = migrate(settings)
        print(f"Detected {len(changed)} generic SDRplay Remote device(s); "
              f"{sum(count for _, count in changed)} profile(s) preserved.")
        if args.output is None:
            print("Preview only; no files written.")
            return 0
        target = work_path(args.output)
        if target == src:
            raise ValueError("Input and output must differ")
        content = (json.dumps(migrated, indent=4, ensure_ascii=False) + "\n").encode()
        with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
            stream.write(content)
        print("Saved private offline copy:", target)
        return 0
    except (OSError, ValueError, TypeError) as error:
        print("STOP:", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
