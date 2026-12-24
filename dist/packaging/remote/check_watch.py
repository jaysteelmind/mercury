"""Read-only checks for a development-signed Mercury Watch app on the build Mac.

Inspect the latest embedded device build, never a simulator or standalone Watch
product. Work is linear in local build folders and profile/device entries (usually
a handful). Only report checks, never raw Apple tool output or device identifiers.
"""

import argparse
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import json
from pathlib import Path
import plistlib
import subprocess


class CheckError(Exception):
    """A diagnostic without local paths, team names or signing identifiers."""


def _run(*args):
    try:
        return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise CheckError(f"{Path(args[0]).name} could not complete the check.") from error


def _latest(root):
    products = root.glob("MercuryRemote-*/Build/Products/Debug-iphoneos/Mercury Remote.app")
    app = max(products, key=lambda p: p.stat().st_mtime, default=None)
    if app is None:
        raise CheckError("No iPhone Debug app found. Run on your iPhone or pass the built .app path.")
    return app


def _plist(data):
    try:
        item = plistlib.loads(data)
    except (ValueError, plistlib.InvalidFileException, OverflowError) as error:
        raise CheckError("Unreadable signing or app metadata.") from error
    if not isinstance(item, dict):
        raise CheckError("Expected an Apple property list dictionary.")
    return item


def _watch_ids():
    devices = json.loads(_run("/usr/bin/xcrun", "xcdevice", "list", "--timeout", "6"))
    if not isinstance(devices, list):
        raise CheckError("Unexpected device inventory.")
    return {row["identifier"].upper() for row in devices if isinstance(row, dict)
            and row.get("platform") == "com.apple.platform.watchos" and row.get("simulator") is False
            and row.get("available") is True and isinstance(row.get("identifier"), str) and row["identifier"]}


def _check_watch(profile, watch_ids, now):
    expiry = profile.get("ExpirationDate")
    if not isinstance(expiry, datetime) or expiry <= now:
        raise CheckError("Watch profile expired or missing its expiration date. Refresh signing in Xcode.")
    devices = profile.get("ProvisionedDevices")
    if not isinstance(devices, list) or not devices:
        raise CheckError("No devices in the Watch profile. Use an Apple Development profile.")
    if len(watch_ids) != 1:
        raise CheckError(f"Xcode lists {len(watch_ids)} available physical Watches. Connect just the intended Watch in Device Hub.")
    if watch_ids.isdisjoint(device.upper() for device in devices if isinstance(device, str)):
        raise CheckError("The available Watch is absent from the Watch profile. Register it and rebuild with automatic signing.")


def _signed_team(app, info, label):
    try:
        _run("/usr/bin/codesign", "--verify", "--strict", str(app))
    except CheckError as error:
        raise CheckError(f"{label} signature verification failed. Clean the build folder and rebuild.") from error
    print("OK ", label, "signature")
    signed = _plist(_run("/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", str(app)))
    team = signed.get("com.apple.developer.team-identifier")
    app_id = signed.get("application-identifier")
    bundle = info.get("CFBundleIdentifier")
    if not team or not isinstance(app_id, str) or not bundle or not app_id.endswith("." + bundle):
        raise CheckError(f"{label} signature has a missing or inconsistent team or application identifier.")
    return team, app_id


def _inspect(app):
    watch = app / "Watch/Mercury Watch.app"
    if not app.is_absolute():
        raise CheckError("Please supply the absolute path of the built iPhone .app.")
    if not watch.is_dir():
        raise CheckError("The iPhone app has no embedded Mercury Watch app.")
    phone_info = _plist((app / "Info.plist").read_bytes())
    info = _plist((watch / "Info.plist").read_bytes())
    print("Embedded Watch build", info.get("CFBundleVersion", "unknown"))
    companion = info.get("WKCompanionAppBundleIdentifier")
    if (not companion or companion != phone_info.get("CFBundleIdentifier")
            or not info.get("CFBundleIdentifier", "").startswith(companion + ".")):
        raise CheckError("Watch and iPhone bundle IDs do not match. Review both targets.")
    for field in ("CFBundleVersion", "CFBundleShortVersionString"):
        if not info.get(field) or info[field] != phone_info.get(field):
            raise CheckError("Watch and iPhone versions differ. Update both targets.")
    print("OK  Companion identifiers and versions")
    watch_team, watch_id = _signed_team(watch, info, "Watch")
    phone_team, _ = _signed_team(app, phone_info, "iPhone")
    if watch_team != phone_team:
        raise CheckError("Signing teams differ. Select the same team on both targets.")
    profile_file = watch / "embedded.mobileprovision"
    if not profile_file.is_file():
        raise CheckError("No embedded Watch provisioning profile. Check Watch signing in Xcode.")
    profile = _plist(_run("/usr/bin/security", "cms", "-D", "-i", str(profile_file)))
    allowed = profile.get("Entitlements", {}).get("application-identifier")
    if (watch_team not in profile.get("TeamIdentifier", []) or not isinstance(allowed, str)
            or not fnmatchcase(watch_id, allowed)):
        raise CheckError("Watch profile does not authorize the signed team and app ID.")
    print("OK  Signing teams and Watch profile app ID")
    _check_watch(profile, _watch_ids(), datetime.now(timezone.utc).replace(tzinfo=None))
    print("OK  Watch profile expiration and device inclusion")
    print("If installation still fails, copy the underlying Xcode installation error code.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", nargs="?", type=Path, help="Built iPhone .app (defaults to latest Debug device build)")
    args = parser.parse_args()
    try:
        _inspect(args.app or _latest(Path.home() / "Library/Developer/Xcode/DerivedData"))
    except CheckError as error:
        parser.exit(1, f"CHECK  {error}\n")
    except (OSError, ValueError, TypeError, AttributeError):
        parser.exit(1, "CHECK  Could not read build or device data. Check the selected Xcode and device build.\n")


if __name__ == "__main__":
    main()
