import hashlib
import io
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from model_store import MODELS, Model, ModelSetup, ensure_model


class Response(io.BytesIO):
    def __init__(self, data, offset=0):
        super().__init__(data[offset:])
        self.status = 206 if offset else 200
        self.headers = {"Content-Range": f"bytes {offset}-{len(data)-1}/{len(data)}"}


def fixture(data):
    return Model("Test model", "owner/model", "revision",
                 {"sub/file.bin": (len(data), hashlib.sha256(data).hexdigest())})


class ManifestTests(unittest.TestCase):
    def test_every_workflow_has_pinned_downloads(self):
        self.assertEqual(set(MODELS), {"base", "small", "translation", "hplt", "e5", "madlad"})
        self.assertEqual(list(MODELS)[-1], "madlad")
        for model in MODELS.values():
            self.assertRegex(model.revision, "^[a-f0-9]{40}$")
            for size, digest in model.files.values():
                self.assertGreater(size, 0)
                self.assertRegex(digest, "^[a-f0-9]{64}$")


class ModelSetupTests(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.cache / "first/sub/file.bin"
        self.data = b"abcdefgh"
        self.enterContext(patch.dict(MODELS, {"first": fixture(self.data)}, clear=True))
        self.open = self.enterContext(patch("model_store.urllib.request.urlopen"))
        self.setup = ModelSetup(self.cache)
        self.addCleanup(self.setup.stop)

    def wait_for(self, state):
        until = time.monotonic() + 4
        while time.monotonic() < until:
            result = self.setup.snapshot()
            if result["state"] == state:
                return result
            time.sleep(0.01)
        self.fail(f"Expected {state}, got {result}")

    def test_queue_reuses_complete_files_and_skips_network_on_next_launch(self):
        MODELS.update(second=fixture(b"ab"), third=fixture(b"xyz"))
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(self.data)
        before = self.setup.snapshot()
        self.assertEqual((before["completed"], before["downloaded"], before["total"]), (1, 8, 13))
        self.open.assert_not_called()
        self.open.side_effect = [Response(b"ab"), Response(b"xyz")]
        self.setup.action("start")
        done = self.wait_for("done")
        self.assertEqual((done["percent"], done["completed"]), (100, 3))
        self.assertTrue(all(item["state"] == "done" for item in done["models"]))
        self.assertEqual(ModelSetup(self.cache).snapshot()["state"], "done")
        ensure_model("first", self.cache, Mock())
        self.assertEqual(self.open.call_count, 2)

    def test_restart_resumes_incomplete_file_without_claiming_it_is_ready(self):
        self.open.side_effect = [Response(self.data[:3]), Response(self.data, 3)]
        self.setup.action("start")
        paused = self.wait_for("error")
        self.assertEqual((paused["completed"], paused["downloaded"]), (0, 3))
        self.assertFalse(self.path.exists())
        self.setup.stop()
        self.setup = ModelSetup(self.cache)
        self.addCleanup(self.setup.stop)
        self.setup.action("start")
        self.wait_for("done")
        self.assertEqual(self.open.call_args.args[0].get_header("Range"), "bytes=3-")
        self.assertEqual(self.path.read_bytes(), self.data)

    def test_ignored_range_restarts_instead_of_appending(self):
        self.open.side_effect = [Response(self.data[:3]), Response(self.data)]
        self.setup.action("start")
        self.wait_for("error")
        self.setup.action("retry")
        self.wait_for("done")
        self.assertEqual(self.path.read_bytes(), self.data)

    def test_wrong_range_preserves_downloaded_bytes(self):
        self.open.side_effect = [Response(self.data[:3]), Response(self.data, 2)]
        self.setup.action("start")
        self.wait_for("error")
        self.setup.action("retry")
        result = self.wait_for("error")
        self.assertIn("byte range", result["message"])
        self.assertEqual(result["downloaded"], 3)
        self.assertFalse(self.path.exists())

    def test_bad_checksum_and_offline_retries_never_install_bad_files(self):
        self.open.side_effect = [OSError("offline"), Response(b"bad-data"), Response(self.data)]
        self.setup.action("start")
        self.assertIn("internet", self.wait_for("error")["message"])
        self.setup.action("retry")
        self.assertIn("Verification", self.wait_for("error")["message"])
        self.assertFalse(self.path.exists())
        self.assertFalse(list(self.cache.rglob("*.part")))
        self.setup.action("retry")
        self.wait_for("done")
        self.assertIsNone(self.open.call_args.args[0].get_header("Range"))

    def test_low_space_fails_before_writing(self):
        with patch("model_store.shutil.disk_usage", return_value=Mock(free=1)):
            self.setup.action("start")
            self.assertIn("disk space", self.wait_for("error")["message"])
            self.open.assert_not_called()

    def test_pause_while_downloading_then_resume_after_job(self):
        blocked, release, closed = threading.Event(), threading.Event(), threading.Event()

        class Slow(Response):
            def close(self):
                super().close()
                closed.set()

            def read(self, n):
                if self.tell():
                    blocked.set()
                    release.wait(3)
                return super().read(2)

        self.open.side_effect = [Slow(self.data), Response(self.data, 4)]
        self.setup.action("start")
        self.assertTrue(blocked.wait(2))
        current = self.setup.snapshot()
        self.assertEqual((current["current"], current["file"]), ("first", "sub/file.bin"))
        self.assertEqual(current["models"][0]["percent"], 25)
        self.setup.action("pause")
        self.setup.action("start")  # another editor opening must not cancel the pause
        release.set()
        self.assertTrue(closed.wait(2))
        self.wait_for("paused")
        self.setup.set_busy(True)
        self.assertEqual(self.setup.action("resume")["state"], "waiting")
        self.assertEqual(self.open.call_count, 1)
        self.setup.set_busy(False)
        self.wait_for("done")
        self.assertEqual(self.open.call_args.args[0].get_header("Range"), "bytes=4-")
        self.assertEqual(self.path.read_bytes(), self.data)

    def test_worker_and_background_share_one_download(self):
        started, release = threading.Event(), threading.Event()

        def fetch(request, timeout):
            started.set()
            release.wait(3)
            return Response(self.data)

        self.open.side_effect = fetch
        worker = threading.Thread(target=ensure_model, args=("first", self.cache, Mock()))
        worker.start()
        self.assertTrue(started.wait(2))
        self.setup.action("start")
        self.wait_for("downloading")
        release.set()
        worker.join(timeout=2)
        self.wait_for("done")
        self.open.assert_called_once()
