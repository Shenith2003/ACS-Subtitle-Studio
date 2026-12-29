"""Season scans and sequential Auto Sync using the studio's existing worker."""

import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from batch_match import match_episodes
from media import VIDEO_EXTENSIONS, probe
from subtitles import load_srt_with_stats, save_synced, srt_bytes


def folder_path(value):
    raw = value.strip().strip('"') if isinstance(value, str) else ""
    if not raw:
        raise ValueError("Choose a folder containing your episodes.")
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"Folder not found: {path}")
    return path


def media_files(folder):
    for directory, children, files in os.walk(folder):
        root = Path(directory)
        children[:] = [name for name in children if not name.startswith(".")
                       and not (root / name).is_symlink()
                       and not getattr(root / name, "is_junction", lambda: False)()]
        for name in files:
            path = root / name
            if path.suffix.lower() in (*VIDEO_EXTENSIONS, ".srt") and not path.is_symlink():
                yield path


class BatchPlan:
    """The UI can only select IDs from the latest scan, never output paths."""

    def __init__(self, number, data):
        self.id = number
        self.folder = folder_path(data.get("folder"))
        self.srt_folder = folder_path(data.get("srtFolder") or str(self.folder))
        files = list(media_files(self.folder))
        videos = [p for p in files if p.suffix.lower() in VIDEO_EXTENSIONS]
        if not videos:
            raise ValueError("No videos found. Choose a folder containing episodes.")
        sources = files if self.folder == self.srt_folder else media_files(self.srt_folder)
        self.subtitles = sorted(
            (p for p in sources if p.suffix.lower() == ".srt"
             and not re.search(r"\.synced(?:\.\d+)?\.srt$", p.name, re.I)),
            key=lambda p: str(p).casefold(),
        )
        indices = {path: i for i, path in enumerate(self.subtitles)}
        self.videos = []
        self.rows = []
        for i, row in enumerate(match_episodes(videos, self.subtitles)):
            self.videos.append(row["video"])
            self.rows.append({
                "id": i, "episode": row["episode"], "reason": row["reason"],
                "video": str(row["video"].relative_to(self.folder)),
                "subtitle": indices.get(row["subtitle"]),
                "candidates": [indices[p] for p in row["candidates"]],
            })

    def snapshot(self):
        return {
            "id": self.id, "folder": str(self.folder), "srtFolder": str(self.srt_folder),
            "subtitles": [str(p.relative_to(self.srt_folder)) for p in self.subtitles],
            "rows": self.rows,
        }

    def selection(self, data):
        if type(data.get("planId")) is not int or data["planId"] != self.id:
            raise ValueError("The folder selection changed. Scan the folders again.")
        pairs = data.get("pairs")
        if not isinstance(pairs, list) or not pairs:
            raise ValueError("Select at least one episode and its SRT.")
        selected = {}
        used = set()
        for pair in pairs:
            if not isinstance(pair, dict):
                raise ValueError("Invalid episode selection.")
            row, sub = pair.get("id"), pair.get("subtitle")
            if (type(row) is not int or not 0 <= row < len(self.videos)
                    or type(sub) is not int or not 0 <= sub < len(self.subtitles)):
                raise ValueError("Choose a video and SRT from the current scan.")
            if row in selected or sub in used:
                raise ValueError("Each video and SRT can only be selected once.")
            selected[row] = sub
            used.add(sub)
        return [{"id": i, "subtitle": selected[i], "status": "queued", "saved": None,
                 "sync": None, "error": None, "skippedEmpty": 0} for i in sorted(selected)]


class BatchJob:
    action = "batch"

    def __init__(self, number, plan, data, workspace, cache, job_factory):
        self.id = number
        self.plan = plan
        self.items = plan.selection(data)
        self.method = data.get("method", "samples")
        if self.method not in ("samples", "precise", "audio"):
            raise ValueError("Choose a matching method.")
        self.model = data.get("model", "small")
        self.language = data.get("language", "auto")
        self.cache = cache
        self.job_factory = job_factory
        self.workspace = workspace
        self.thread = None
        self.lock = threading.Lock()
        self.child = None
        self.cancelled = False
        self.status = "working"
        self.error = None
        self.stage = "Preparing episodes"
        self.results = {}

    def snapshot(self):
        with self.lock:
            child = self.child.snapshot() if self.child else None
            return {
                "id": self.id, "action": self.action, "planId": self.plan.id,
                "method": self.method, "model": self.model, "language": self.language,
                "status": self.status, "error": self.error,
                "stage": child["stage"] if child and not self.cancelled else self.stage,
                "percent": child["percent"] if child and not self.cancelled else None,
                "items": [item.copy() for item in self.items],
            }

    def cancel(self):
        with self.lock:
            if self.status != "working":
                return
            self.cancelled = True
            self.stage = "Cancelling"
            child = self.child
        if child:
            child.cancel()

    def discard(self):
        for path in self.results.values():
            path.unlink(missing_ok=True)

    def run(self):
        try:
            for item in self.items:
                with self.lock:
                    if self.cancelled:
                        break
                    item["status"] = "working"
                    self.stage = "Reading subtitles and audio tracks"
                try:
                    # Never retain an episode's audio or AI process for the next one.
                    with tempfile.TemporaryDirectory(dir=self.workspace, prefix="episode-") as temp:
                        self._sync(item, Path(temp))
                except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                    with self.lock:
                        if not self.cancelled:
                            item.update(status="error", error=str(error))
                finally:
                    with self.lock:
                        self.child = None
        except Exception as error:
            with self.lock:
                self.error = str(error)
        finally:
            with self.lock:
                for item in self.items:
                    if item["status"] in ("queued", "working"):
                        item["status"] = "cancelled"
                self.status = "cancelled" if self.cancelled else "error" if self.error else "done"
                self.stage = {"cancelled": "Cancelled", "error": "Batch stopped", "done": "Finished"}[self.status]

    def _sync(self, item, temp):
        video = self.plan.videos[item["id"]]
        source = self.plan.subtitles[item["subtitle"]]
        cues, skipped = load_srt_with_stats(source)
        srt_bytes(cues)
        info = probe(video)
        if info["defaultTrack"] is None:
            raise ValueError("The episode has no audio track.")
        config = {
            "action": "sync", "video": str(video), "info": info, "track": info["defaultTrack"],
            "language": self.language, "model": self.model, "modelCache": str(self.cache),
            "audio": str(temp / "audio.wav"), "cues": cues,
            "precise": self.method == "precise", "speedOnly": self.method == "audio",
        }
        with self.lock:
            if self.cancelled:
                return
            item["skippedEmpty"] = skipped
            self.child = child = self.job_factory(self.id, config, temp)
        child.run()
        if child.status != "done":
            raise ValueError(child.error or "Could not sync this episode.")
        payload = json.loads(child.result.read_text(encoding="utf-8"))
        summary = payload["sync"]
        with self.lock:
            self.child = None
            if self.cancelled:
                return
            self.stage = "Saving synchronized subtitles"
        # Keep the review flags for Open in editor, but never expose unverified
        # timing as a successful sync on disk.
        result = self.workspace / f"batch-{self.id}-{item['id']}.json"
        child.result.replace(result)
        self.results[item["id"]] = result
        uncertain = summary["confidence"] == "Review"
        saved = None if uncertain else save_synced(video, payload["cues"])
        with self.lock:
            if self.language == "multi":
                item.update(languages=payload.get("languages", []), languageReview=payload.get("languageReview", 0))
            item.update(status="review" if uncertain or summary.get("review") or item.get("languageReview") else "done",
                        saved=saved, sync=summary)
