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
        # Windows runners can expose TEMP through an 8.3 alias such as RUNNER~1.
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = root / "Season 1"
        self.subs = self.folder / "Subtitles"
        self.subs.mkdir(parents=True)
        for episode in ("E03", "E01", "E02"):
            (self.folder / f"Show.S01{episode}.mkv").touch()
            (self.subs / f"Show.S01{episode}.si.srt").write_text(
                "1\n00:00:01,000 --> 00:00:02,000\n\n"
                f"2\n00:00:03,000 --> 00:00:04,000\nආයුබෝවන් {episode}\n", encoding="utf-8")
        self.studio = Studio(root)
        self.probe = self.enterContext(patch("batch.probe", return_value={
            "defaultTrack": 1, "tracks": [{"index": 1}], "duration": 5000,
        }))
        self.run_job = self.enterContext(patch.object(Job, "run", autospec=True, side_effect=self.worker))
        self.addCleanup(self.studio.stop)
        self.results = {}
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
        result = dict(cues=job.config["cues"], sync=sync) if job.action == "sync" else dict(cues=[])
        result.update(self.results.get(episode, {}))
        job.result.write_text(json.dumps(result), encoding="utf-8")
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

    def test_multi_language_settings_survive_generate_and_sync_snapshots(self):
        with patch("app.probe", self.probe):
            video = self.studio.open(str(self.folder / "Show.S01E01.mkv"))
        request = dict(videoId=video["id"], language="multi", model="base")
        cues = load_srt(self.subs / "Show.S01E01.si.srt")
        for action, options, method in (
            ("generate", dict(translationMode="detailed"), None),
            ("sync", dict(cues=cues), "samples"),
            ("sync", dict(cues=cues, precise=True), "precise"),
        ):
            with self.subTest(action=action, method=method):
                record = self.studio.start(dict(request, action=action, **options))
                self.studio.job.thread.join(timeout=5)
                self.assertEqual(self.studio.job.config["language"], "multi")
                restored = self.studio.session()["job"]
                self.assertEqual(restored["status"], "done")
                for snapshot in (record, restored):
                    self.assertEqual(snapshot["language"], "multi")
                    self.assertEqual(snapshot["model"], "base")
                    self.assertEqual(snapshot["translationMode"], options.get("translationMode", "compact"))
                    self.assertEqual(snapshot.get("method"), method)

    def test_multi_language_batch_preserves_detections_per_episode_for_review(self):
        cues = [
            dict(start=500, end=1200, text="ආයුබෝවන්", detectedLanguage="en",
                 languageProbability=0.98, languageReview=False),
            dict(start=2000, end=3000, text="සුබ උදෑසනක්", detectedLanguage="fr",
                 languageProbability=0.46, languageReview=True),
        ]
        self.results["E01"] = dict(cues=cues, languages=["en", "fr"], languageReview=1)
        self.results["E02"] = dict(languages=["ja"], languageReview=0)
        request = dict(self.scan(), language="multi", method="precise")
        request["pairs"] = request["pairs"][:2]
        record = self.studio.start(request)
        items = self.finish()
        self.assertEqual(record["language"], "multi")
        configs = [call.args[0].config for call in self.run_job.call_args_list]
        self.assertEqual([config["language"] for config in configs], ["multi", "multi"])
        self.assertTrue(all(config["precise"] and not config["speedOnly"] for config in configs))
        self.assertEqual([item["languages"] for item in items], [["en", "fr"], ["ja"]])
        self.assertEqual([item["languageReview"] for item in items], [1, 0])
        self.assertEqual([item["status"] for item in items], ["review", "done"])
        with patch("app.probe", self.probe):
            opened = self.studio.open_batch_item({"jobId": record["id"], "id": items[0]["id"]})
        self.assertEqual(opened["language"], "multi")
        self.assertEqual(opened["languages"], ["en", "fr"])
        self.assertEqual(opened["languageReview"], 1)
        self.assertEqual(opened["cues"], cues)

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
