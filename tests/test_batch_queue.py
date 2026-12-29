import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from app import Job, Studio
from subtitles import load_srt


class BatchQueueTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = root / "Season 1"
        self.subs = self.folder / "Subtitles"
        self.subs.mkdir(parents=True)
        for episode in ("E03", "E01", "E02"):
            (self.folder / f"Show.S01{episode}.mkv").touch()
            (self.subs / f"Show.S01{episode}.si.srt").write_text(
                "1\n00:00:01,000 --> 00:00:02,000\n\n"
                f"2\n00:00:03,000 --> 00:00:04,000\nආයුබෝවන් {episode}\n", encoding="utf-8")
        self.studio = Studio(root)
        self.enterContext(patch("batch.probe", return_value={
            "defaultTrack": 1, "tracks": [{"index": 1}], "duration": 5000,
        }))
        self.enterContext(patch.object(Job, "run", autospec=True, side_effect=self.worker))
        self.addCleanup(self.studio.stop)
        self.started = []
        self.review = None
        self.pause = None
        self.running = threading.Event()
        self.resume = threading.Event()

    def worker(self, job):
        episode = Path(job.config["video"]).stem[-3:]
        self.started.append(episode)
        if episode == self.pause:
            self.running.set()
            self.resume.wait(timeout=5)
        if job.cancelled:
            job.status = "cancelled"
            return
        sync = dict(offset=0, scale=1, applied=False, review=0, anchors=0, exact=0,
                    confidence="Review" if episode == self.review else "High")
        job.result.write_text(json.dumps(dict(cues=job.config["cues"], sync=sync)), encoding="utf-8")
        job.status = "done"

    def scan(self):
        plan = self.studio.scan_batch({"folder": str(self.folder), "srtFolder": ""})
        pairs = [dict(id=row["id"], subtitle=row["subtitle"]) for row in plan["rows"]]
        return dict(action="batch", planId=plan["id"], pairs=pairs,
                    method="audio", language="auto", model="small")

    def finish(self, status="done"):
        job = self.studio.job
        job.thread.join(timeout=5)
        self.assertFalse(job.thread.is_alive())
        snapshot = job.snapshot()
        self.assertEqual(snapshot["status"], status)
        return snapshot["items"]

    def test_sequential_sync_preserves_inputs_and_excludes_previous_outputs(self):
        existing = self.folder / "Show.S01E01.synced.srt"
        existing.write_bytes(b"previous output")
        original = self.subs / "Show.S01E01.si.srt"
        before = original.read_bytes()
        self.studio.start(self.scan())
        items = self.finish()
        self.assertEqual(self.started, ["E01", "E02", "E03"])
        self.assertEqual([item["status"] for item in items], ["done"] * 3)
        self.assertEqual(items[0]["skippedEmpty"], 1)
        self.assertEqual(Path(items[0]["saved"]), self.folder / "Show.S01E01.synced.2.srt")
        self.assertEqual(load_srt(Path(items[0]["saved"])), load_srt(original))
        self.assertEqual(existing.read_bytes(), b"previous output")
        self.assertEqual(original.read_bytes(), before)
        rescan = self.studio.scan_batch({"folder": str(self.folder), "srtFolder": ""})
        self.assertEqual(len(rescan["subtitles"]), 3)

    def test_bad_file_and_uncertain_timing_do_not_block_later_episodes(self):
        (self.subs / "Show.S01E01.si.srt").write_text("broken", encoding="utf-8")
        self.review = "E02"
        self.studio.start(self.scan())
        items = self.finish()
        self.assertEqual([item["status"] for item in items], ["error", "review", "done"])
        self.assertTrue(items[0]["error"])
        self.assertEqual(list(self.folder.glob("*.srt")), [self.folder / "Show.S01E03.synced.srt"])

    def test_subset_keeps_episode_order_and_results_can_be_reviewed(self):
        request = self.scan()
        request["pairs"] = request["pairs"][::-2]
        self.review = "E03"
        record = self.studio.start(request)
        items = self.finish()
        self.assertEqual(self.started, ["E01", "E03"])
        self.assertEqual(self.studio.session()["job"]["items"], items)
        with patch("app.probe", return_value={"name": "test.mp4"}):
            for item in reversed(items):
                opened = self.studio.open_batch_item({"jobId": record["id"], "id": item["id"]})
                self.assertEqual(opened["sync"], item["sync"])
                self.assertEqual(opened["name"].endswith(".synced.srt"), item["status"] == "done")
                self.assertTrue(opened["cues"][0]["text"].endswith(f"E{item['id'] + 1:02}"))
        self.assertEqual(self.studio.session()["batchJob"]["items"], items)
        self.assertFalse(list(self.studio.workspace.glob("episode-*")))
        self.scan()
        with self.assertRaises(ValueError):
            self.studio.open_batch_item({"jobId": record["id"], "id": items[0]["id"]})

    def test_separate_folder_uses_manual_assignment_and_recovers_from_missing_track(self):
        video = self.folder / "Show.S01E01.mkv"
        renamed = self.folder / "Pilot.mkv"
        video.rename(renamed)
        plan = self.studio.scan_batch({"folder": str(self.folder), "srtFolder": str(self.subs)})
        self.assertEqual(plan["subtitles"][0], "Show.S01E01.si.srt")
        self.assertIsNone(plan["rows"][-1]["subtitle"])
        with patch("batch.probe", side_effect=[{"defaultTrack": None}, {"defaultTrack": 1}]):
            self.studio.start(dict(action="batch", planId=plan["id"],
                                   pairs=[dict(id=0, subtitle=1), dict(id=2, subtitle=0)]))
            items = self.finish()
        self.assertEqual([item["status"] for item in items], ["error", "done"])
        self.assertIn("audio", items[0]["error"])
        self.assertEqual(load_srt(renamed.with_suffix(".synced.srt"))[0]["text"], "ආයුබෝවන් E01")

    def test_cancel_stops_active_and_pending_work(self):
        self.pause = "E02"
        request = self.scan()
        self.studio.start(request)
        try:
            self.assertTrue(self.running.wait(timeout=5))
            self.assertEqual(self.started, ["E01", "E02"])
            with self.assertRaises(ValueError):
                self.studio.start(request)
            self.studio.job.cancel()
        finally:
            self.resume.set()
        items = self.finish("cancelled")
        self.assertEqual([item["status"] for item in items], ["done", "cancelled", "cancelled"])
        self.assertEqual(self.started, ["E01", "E02"])
        self.assertEqual(list(self.folder.glob("*.srt")), [self.folder / "Show.S01E01.synced.srt"])

    def test_reject_stale_plan_invalid_ids_and_duplicate_assignments(self):
        stale = self.scan()
        current = self.scan()
        with self.assertRaises(ValueError):
            self.studio.start(stale)
        first, second, _ = current["pairs"]
        for pairs in ([], [dict(first, subtitle=-1)], [dict(first, id=999)],
                      [first, first], [first, dict(second, subtitle=first["subtitle"])]):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                self.studio.start(dict(current, pairs=pairs))
        self.assertFalse(self.started)
