import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import publish_windows as windows
from tools import refresh_desktop as desktop


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "ACS Subtitle Studio.exe"
        self.exe.write_bytes(b"test build")
        self.sha = "a" * 40
        self.tag = "v1.0.1"
        self.info = {"isDraft": True, "targetCommitish": self.sha, "url": "test", "assets": []}
        self.asset = {
            "name": windows.ASSET, "state": "uploaded", "size": self.exe.stat().st_size,
            "digest": "sha256:" + hashlib.sha256(self.exe.read_bytes()).hexdigest(),
        }
        self.commands = []
        self.current = self.sha
        self.enterContext(patch.object(windows, "gh", self.gh))
        self.enterContext(patch("builtins.print"))

    def gh(self, *args):
        self.commands.append(args)
        if args[0] == "api":
            return self.current
        if args[1] == "list":
            return json.dumps([{"tagName": self.tag}])
        if args[1] == "view":
            return json.dumps(self.info)
        if args[1] == "upload":
            self.assertTrue(self.info["isDraft"])
            self.assertEqual(Path(args[3]).read_bytes(), self.exe.read_bytes())
            self.info["assets"] = [self.asset]
        return ""

    def test_retry_verifies_draft_before_publishing(self):
        windows.publish(self.exe, self.tag, self.sha)
        self.assertEqual(self.commands[-1][:2], ("release", "edit"))
        self.assertIn("--latest=true", self.commands[-1])

    def test_checksum_mismatch_cannot_publish(self):
        self.asset["digest"] = "sha256:incorrect"
        with self.assertRaisesRegex(RuntimeError, "verification failed"):
            windows.publish(self.exe, self.tag, self.sha)
        self.assertFalse(any("edit" in cmd for cmd in self.commands))

    def test_old_build_cannot_replace_latest(self):
        self.current = "b" * 40
        windows.publish(self.exe, self.tag, self.sha)
        self.assertIn("--latest=false", self.commands[-1])

    def test_preserve_existing_releases(self):
        self.info["isDraft"] = False
        windows.publish(self.exe, self.tag, self.sha)
        with self.assertRaisesRegex(RuntimeError, "another commit"):
            windows.publish(self.exe, self.tag, "c" * 40)
        self.assertTrue(all(cmd[1] in {"list", "view"} for cmd in self.commands))


class DesktopRefreshTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = root / "Desktop copy.exe"
        self.target.write_bytes(b"previous")
        self.download = root / windows.ASSET
        self.download.write_bytes(b"new")
        self.expected = desktop.digest(self.download)
        self.command = self.enterContext(patch.object(desktop, "command"))
        self.command.side_effect = [desktop.digest(self.target), "head", "saved"]

    def test_verified_download_replaces_registered_file(self):
        with patch("builtins.print"):
            desktop.install(self.target, self.download, self.expected, "head")
        self.assertEqual(self.target.read_bytes(), b"new")
        self.command.assert_called_with("git", "config", "--local", "acs.desktopDigest", self.expected)

    def test_newer_commit_supersedes_pending_download(self):
        desktop.install(self.target, self.download, self.expected, "older")
        self.assertEqual(self.target.read_bytes(), b"previous")

    def test_portable_copy_already_updated_is_recognized(self):
        self.target.write_bytes(self.download.read_bytes())
        desktop.install(self.target, self.download, self.expected, "head")
        self.assertTrue(self.download.exists())
        self.command.assert_called_with("git", "config", "--local", "acs.desktopDigest", self.expected)

    def test_do_not_overwrite_a_changed_file_or_use_a_bad_download(self):
        with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
            desktop.install(self.target, self.download, "invalid", "head")
        self.target.write_bytes(b"independent edit")
        with self.assertRaisesRegex(RuntimeError, "changed independently"):
            desktop.install(self.target, self.download, self.expected, "head")
        self.assertEqual(self.target.read_bytes(), b"independent edit")
