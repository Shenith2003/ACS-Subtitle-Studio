import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import Mock, patch

import portable_updates as updates


class PortableUpdateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.exe = self.root / "My studio.exe"
        self.exe.write_bytes(b"original")
        self.binary = b"MZ" + b"new build" * 15
        self.asset = dict(id=123, name=updates.ASSET, state="uploaded", size=len(self.binary),
                          digest="sha256:" + hashlib.sha256(self.binary).hexdigest())
        self.release = dict(tag_name="v1.0.10", draft=False, prerelease=False, assets=[self.asset])
        self.http = self.enterContext(patch.object(updates, "request", side_effect=self.response))

    def response(self, path, binary=False):
        if binary:
            self.assertEqual(path, "/assets/123")
            return io.BytesIO(self.binary)
        self.assertEqual(path, "/latest")
        return io.BytesIO(json.dumps(self.release).encode())

    def open(self):
        self.updater = updates.Updater(self.exe, "v1.0.9", self.root)
        self.addCleanup(self.updater.finish)
        return self.wait()

    def wait(self):
        self.updater.worker.join(timeout=5)
        self.assertFalse(self.updater.worker.is_alive())
        status = self.updater.snapshot()
        self.assertNotIn("connected", status)
        self.assertNotEqual(status["state"], "setup")
        return status["state"]

    @unittest.skipUnless(os.name == "nt", "Windows ReplaceFileW")
    def test_install_on_exit_and_cleanup_on_next_launch(self):
        self.assertEqual(self.open(), "ready")
        self.assertEqual(self.updater.snapshot()["percent"], 100)
        self.assertEqual(self.exe.read_bytes(), b"original")
        self.updater.finish()
        self.assertEqual(self.exe.read_bytes(), self.binary)
        self.assertEqual(self.updater.backup.read_bytes(), b"original")
        self.release["tag_name"] = "v1.0.9"
        self.assertEqual(self.open(), "current")
        self.assertFalse(self.updater.backup.exists())

    def test_fresh_copy_automatically_checks_and_downloads(self):
        self.assertEqual(self.open(), "ready")
        self.assertTrue(self.updater.snapshot()["enabled"])
        self.assertEqual(self.updater.snapshot()["latest"], "v1.0.10")
        self.assertEqual(self.http.call_count, 2)
        self.updater.action("disable")
        self.assertEqual(self.wait(), "disabled")

    def test_setup_asset_is_never_installed_as_the_application(self):
        self.release["assets"].insert(0, dict(self.asset, name="ACS-Subtitle-Studio-Setup.exe", id=999))
        self.assertEqual(self.open(), "ready")
        self.assertEqual(self.http.call_args.args[0], "/assets/123")
        self.updater.action("disable")
        self.assertEqual(self.wait(), "disabled")

    @unittest.skipUnless(os.name == "nt", "Windows Installed apps")
    def test_update_only_changes_matching_installation(self):
        import winreg
        target = self.root / "ACS Subtitle Studio.exe"
        with (patch.object(winreg, "OpenKey") as opened,
              patch.object(winreg, "QueryValueEx", return_value=(str(self.root), winreg.REG_SZ)),
              patch.object(winreg, "SetValueEx") as write):
            updates.update_installed_version(self.exe, "v1.0.10")
            updates.update_installed_version(self.root / "portable" / target.name, "v1.0.10")
            write.assert_not_called()
            updates.update_installed_version(target, "v1.0.10")
            write.assert_called_once_with(opened.return_value.__enter__.return_value,
                                          "DisplayVersion", 0, winreg.REG_SZ, "1.0.10")

    def test_disabled_does_not_contact_github(self):
        (self.root / "updates-disabled").touch()
        self.assertEqual(self.open(), "disabled")
        self.http.assert_not_called()
        self.updater.action("enable")
        self.assertEqual(self.wait(), "ready")
        self.updater.action("disable")
        self.assertEqual(self.wait(), "disabled")
        self.assertFalse(self.updater.pending)
        self.assertEqual(self.exe.read_bytes(), b"original")

    def test_no_downgrades_or_reinstall(self):
        for version in ("v1.0.8", "v1.0.9", "v0.9.19"):
            self.release["tag_name"] = version
            self.assertEqual(self.open(), "current")
        self.assertEqual(self.http.call_count, 3)

    def test_bad_download_never_changes_installed_exe(self):
        for data in (self.binary[:-2], self.binary + b"extra", b"MZ" + b"x" * (len(self.binary) - 2)):
            self.binary = data
            self.assertEqual(self.open(), "error")
            self.assertIsNone(self.updater.pending)
            self.assertEqual(self.exe.read_bytes(), b"original")

    def test_reject_untrusted_releases(self):
        for invalid in ({"tag_name": "v3.1.1-rc"}, {"draft": True}, {"prerelease": True},
                        {"assets": [dict(self.asset, digest=None)]}, {"assets": [dict(self.asset, id="../other")]}):
            with patch.dict(self.release, invalid):
                self.assertEqual(self.open(), "error")
                self.assertIsNone(self.updater.pending)

    def test_disable_during_download_cancels_installation(self):
        entered = threading.Event()
        resume = threading.Event()

        def paused_download(*args):
            entered.set()
            resume.wait(timeout=5)
            args[-1](95)

        with patch.object(updates, "download", side_effect=paused_download):
            self.updater = updates.Updater(self.exe, "v1.0.9", self.root)
            self.assertTrue(entered.wait(timeout=5))
            first = self.updater.worker
            self.updater.action("disable")
            resume.set()
            first.join(timeout=5)
            self.assertEqual(self.wait(), "disabled")
        self.updater.finish()
        self.assertEqual(self.exe.read_bytes(), b"original")

    def test_changed_file_is_preserved(self):
        self.assertEqual(self.open(), "ready")
        self.exe.rename(self.root / "renamed.exe")
        self.exe.write_bytes(b"user file")
        with self.assertRaises(updates.UpdateError):
            self.updater.finish()
        self.assertEqual(self.exe.read_bytes(), b"user file")

    def test_offline_check_keeps_the_app_and_manual_retry_works(self):
        self.http.side_effect = OSError("offline")
        self.assertEqual(self.open(), "error")
        self.assertEqual(self.exe.read_bytes(), b"original")
        self.http.side_effect = self.response
        self.release["tag_name"] = "v1.0.9"
        self.updater.action("check")
        self.assertEqual(self.wait(), "current")

    def test_old_login_actions_are_rejected(self):
        self.release["tag_name"] = "v1.0.9"
        self.assertEqual(self.open(), "current")
        for action in ("connect", "disconnect"):
            with self.assertRaises(ValueError):
                self.updater.action(action)

    def test_metadata_and_download_are_anonymous_and_require_github_https(self):
        with patch.object(urllib.request, "build_opener") as factory:
            for path, binary in (("/latest", False), ("/assets/123", True)):
                self.actual_request(path, binary=binary)
                req = factory.return_value.open.call_args.args[0]
                self.assertEqual(req.full_url, updates.API + path)
                self.assertFalse(req.has_header("Authorization"))
                self.assertFalse(req.has_header("Cookie"))
            redirect = updates.AssetRedirect()
            safe = redirect.redirect_request(req, Mock(), 302, "", {}, "https://release-assets.githubusercontent.com/a")
            self.assertFalse(safe.has_header("Authorization"))
            for url in ("http://objects.githubusercontent.com/a", "https://github.com.example.com/a"):
                with self.assertRaises(updates.UpdateError):
                    redirect.redirect_request(req, Mock(), 302, "", {}, url)

    actual_request = staticmethod(updates.request)
