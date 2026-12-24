"""Exercise the installation diagnostic with synthetic Apple tool output."""
import io
import json
import plistlib
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import check_watch as check


class WatchChecks(unittest.TestCase):
    def test_profile_devices_and_expiration(self):
        now = datetime(2026, 1, 1)
        profile = {"ProvisionedDevices": ["device"], "ExpirationDate": now + timedelta(days=1)}
        check._check_watch(profile, {"DEVICE"}, now)
        for devices, error in [(set(), "0 available"), ({"OTHER"}, "absent"), ({"A", "B"}, "2 available")]:
            with self.assertRaisesRegex(check.CheckError, error):
                check._check_watch(profile, devices, now)
        with self.assertRaisesRegex(check.CheckError, "expired"):
            check._check_watch(profile, {"DEVICE"}, profile["ExpirationDate"])
        with self.assertRaisesRegex(check.CheckError, "No devices"):
            check._check_watch(dict(profile, ProvisionedDevices=[]), {"DEVICE"}, now)

    def test_no_device_build_or_invalid_metadata(self):
        with tempfile.TemporaryDirectory() as root, self.assertRaises(check.CheckError):
            check._latest(Path(root))
        with self.assertRaises(check.CheckError):
            check._plist(b"invalid")
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("security", 30)):
            with self.assertRaisesRegex(check.CheckError, "could not complete"):
                check._run("security")

    def test_embedded_app(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        phone = Path(temp.name) / "MercuryRemote-test/Build/Products/Debug-iphoneos/Mercury Remote.app"
        watch = phone / "Watch/Mercury Watch.app"
        watch.mkdir(parents=True)
        self.assertEqual(check._latest(Path(temp.name)), phone)
        info = {"CFBundleIdentifier": "org.test", "CFBundleVersion": "1", "CFBundleShortVersionString": "1.0"}
        (phone / "Info.plist").write_bytes(plistlib.dumps(info))
        metadata = dict(info, CFBundleIdentifier="org.test.watch", WKCompanionAppBundleIdentifier="org.test")
        (watch / "Info.plist").write_bytes(plistlib.dumps(metadata))
        (watch / "embedded.mobileprovision").touch()
        profile = {"ExpirationDate": datetime(2099, 1, 1), "ProvisionedDevices": ["private-id"],
                   "TeamIdentifier": ["TEAM"], "Entitlements": {"application-identifier": "TEAM.org.test.watch"}}

        def tool(*args):
            if args[0].endswith("/security"):
                return plistlib.dumps(profile)
            if args[0].endswith("/xcrun"):
                row = {"available": True, "platform": "com.apple.platform.watchos", "simulator": False}
                return json.dumps([dict(row, identifier="private-id"), dict(row, identifier="sim", simulator=True),
                                   dict(row, identifier="offline", available=False)]).encode()
            if "--verify" in args:
                return b""
            self.assertIn("--xml", args)
            bundle = metadata if args[-1] == str(watch) else info
            return plistlib.dumps({"application-identifier": "TEAM." + bundle["CFBundleIdentifier"],
                                   "com.apple.developer.team-identifier": "TEAM"})

        output = io.StringIO()
        with patch.object(check, "_run", side_effect=tool), redirect_stdout(output):
            check._inspect(phone)
            self.assertIn("device inclusion", output.getvalue())
            self.assertNotIn("private-id", output.getvalue())
            profile["TeamIdentifier"] = ["OTHER"]
            with self.assertRaisesRegex(check.CheckError, "does not authorize"):
                check._inspect(phone)
            (watch / "Info.plist").write_bytes(plistlib.dumps(dict(metadata, WKCompanionAppBundleIdentifier="other")))
            with self.assertRaisesRegex(check.CheckError, "bundle IDs"):
                check._inspect(phone)


if __name__ == "__main__":
    unittest.main()
