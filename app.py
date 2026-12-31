import argparse
import importlib.metadata
import json
import mimetypes
import os
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from batch import BatchJob, BatchPlan
from media import FFMPEG_OPTIONS, VIDEO_EXTENSIONS, probe
from model_store import ModelSetup
from subtitles import parse_srt_with_stats, srt_bytes


ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
FROZEN = getattr(sys, "frozen", False)
WINDOWLESS = WINDOWS and (FROZEN or Path(sys.executable).name.lower() == "pythonw.exe")
# The desktop host uses pythonw. Workers and the Tcl/Tk picker need standard streams.
PYTHON = str(Path(sys.executable).with_name("python.exe")) if WINDOWLESS and not FROZEN else sys.executable
ASSETS = {
    "": ("index.html", "text/html; charset=utf-8"),
    "studio.css": ("studio.css", "text/css; charset=utf-8"),
    "editor.js": ("editor.js", "application/javascript; charset=utf-8"),
    "batch.js": ("batch.js", "application/javascript; charset=utf-8"),
    "studio.svg": ("studio.svg", "image/svg+xml"),
    "dusk.png": ("dusk.png", "image/png"),
}
VIDEO_MIME = {".mkv": "video/x-matroska", ".m4v": "video/mp4", ".m2ts": "video/mp2t"}


def default_directory():
    for path in (Path("F:/Download IDM") if WINDOWS else None, Path.home() / "Videos", Path.home()):
        if path and path.is_dir():
            return str(path)


def pick_file(mode, folder, name=""):
    import tkinter
    from tkinter import filedialog

    window = tkinter.Tk()
    window.withdraw()
    window.attributes("-topmost", True)
    try:
        if mode == "folder":
            selected = filedialog.askdirectory(parent=window, title="Choose a season or subtitle folder", initialdir=folder, mustexist=True)
        elif mode == "video":
            options = [("Video files", " ".join("*" + extension for extension in VIDEO_EXTENSIONS)), ("All files", "*.*")]
            selected = filedialog.askopenfilename(parent=window, title="Open a movie or episode", initialdir=folder, filetypes=options)
        else:
            selected = filedialog.asksaveasfilename(parent=window, title="Save Sinhala SRT", initialdir=folder, initialfile=name, defaultextension=".srt", filetypes=[("SubRip subtitles", "*.srt")], confirmoverwrite=True)
        print(json.dumps(selected, ensure_ascii=True), flush=True)
    finally:
        window.destroy()


def validate_file(raw_path):
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Choose a video file.")
    path = Path(raw_path.strip().strip('"')).expanduser().resolve()
    if not path.is_file():
        raise ValueError("The selected video file could not be opened.")
    return path


def save_atomic(path, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".acs-", suffix=".tmp", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def dependencies_installed():
    if FROZEN:
        # The EXE contains the engine dependencies. Never run pip from the app.
        return True
    for requirement in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        name, version = requirement.split("==")
        try:
            if importlib.metadata.version(name) != version:
                return False
        except importlib.metadata.PackageNotFoundError:
            return False
    return True


class Job:
    def __init__(self, number, config, workspace):
        self.id = number
        self.config = config
        self.action = config["action"]
        self.status = "working"
        self.stage = "Starting"
        self.percent = None
        self.error = None
        self.process = None
        self.lock = threading.Lock()
        self.cancelled = False
        self.result = workspace / f"job-{number}.json"
        self.request = workspace / f"request-{number}.json"
        self.thread = None

    def snapshot(self):
        with self.lock:
            state = {"id": self.id, "action": self.action, "status": self.status, "stage": self.stage, "percent": self.percent, "error": self.error}
            if self.action != "preview":
                state.update(track=self.config.get("track"), language=self.config.get("language", "auto"), model=self.config.get("model", "small"),
                             translationMode=self.config.get("translationMode", "compact"))
            if self.action == "sync":
                state["method"] = "audio" if self.config["speedOnly"] else "precise" if self.config["precise"] else "samples"
            return state

    def report(self, stage, percent=None):
        with self.lock:
            self.stage, self.percent = stage, percent

    def execute(self, command, worker=False):
        subprocess_options = FFMPEG_OPTIONS if WINDOWS else {"start_new_session": True}
        if WINDOWS:
            subprocess_options = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        with self.lock:
            if self.cancelled:
                return -1
            self.process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE if worker else None, text=True, encoding="utf-8", errors="replace", **subprocess_options)
            process = self.process
        if worker:
            with process.stdout:
                for line in process.stdout:
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        print(line.rstrip(), flush=True)
                        continue
                    if event.get("type") == "progress":
                        self.report(event["stage"], event.get("percent"))
                    elif event.get("type") == "error":
                        self.error = event["message"]
        code = process.wait()
        with self.lock:
            self.process = None
        return code

    def run(self):
        try:
            if self.action != "preview" and not dependencies_installed():
                self.report("Installing local AI components")
                cmd = [PYTHON, "-m", "pip", "--disable-pip-version-check", "install", "-r", str(ROOT / "requirements.txt")]
                if self.execute(cmd):
                    raise ValueError("AI component setup failed. Check the internet connection and retry.")
            self.config["result"] = str(self.result)
            self.request.write_text(json.dumps(self.config, ensure_ascii=False), encoding="utf-8")
            command = [sys.executable, "--worker"] if FROZEN else [PYTHON, "-u", str(ROOT / "engine.py")]
            code = self.execute([*command, str(self.request)], worker=True)
            with self.lock:
                if self.result.is_file() and code == 0:
                    self.status = "done"
                elif self.cancelled:
                    self.status = "cancelled"
                else:
                    self.status = "error"
                    self.error = self.error or "The local AI worker stopped unexpectedly. Check available memory and disk space."
        except Exception as error:
            with self.lock:
                self.status = "cancelled" if self.cancelled else "error"
                self.error = str(error)
        finally:
            self.request.unlink(missing_ok=True)
            if self.status != "done":
                for name in ("audio", "preview"):
                    if name in self.config:
                        path = Path(self.config[name])
                        leftover = path.with_suffix(".part.wav") if name == "audio" else path
                        leftover.unlink(missing_ok=True)
                self.result.with_suffix(".part.json").unlink(missing_ok=True)

    def cancel(self):
        with self.lock:
            if self.status != "working":
                return
            self.cancelled = True
            self.stage = "Cancelling"
            process = self.process
        if process and process.poll() is None:
            try:
                if WINDOWS:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10, **FFMPEG_OPTIONS)
                    if process.poll() is None:
                        process.terminate()
                else:
                    os.killpg(process.pid, signal.SIGTERM)
            except (OSError, subprocess.TimeoutExpired):
                if process.poll() is None:
                    process.terminate()


class Studio:
    def __init__(self, workspace):
        self.workspace = Path(workspace)
        location = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache"))
        self.model_cache = Path(os.environ.get("ACS_STUDIO_MODEL_DIR", location / "ACS-Subtitle-Studio" / "models")).expanduser().resolve()
        self.models = ModelSetup(self.model_cache)
        self.token = secrets.token_urlsafe(22)
        self.video = None
        self.job = None
        self.batch_plan = None
        self.batch_job = None
        self.serial = 0
        self.lock = threading.RLock()
        self.picker_lock = threading.Lock()
        self.updater = None

    def dialog(self, mode, name="", initial=""):
        with self.picker_lock:
            folder = str(self.video["path"].parent) if self.video else default_directory()
            if mode == "folder" and isinstance(initial, str) and initial and Path(initial).is_dir():
                folder = initial
            command = [sys.executable] if FROZEN else [PYTHON, str(ROOT / "app.py")]
            cmd = [*command, "--pick", mode, folder, name]
            result = subprocess.run(cmd, capture_output=True, **FFMPEG_OPTIONS)
        if result.returncode:
            if mode == "folder":
                raise ValueError("The folder picker is unavailable. Paste a folder path instead.")
            if mode == "video":
                raise ValueError("The file picker is unavailable. Use Paste video path to open the file.")
            raise ValueError("The Save dialog is unavailable. Try Download SRT instead.")
        return json.loads(result.stdout)

    def session(self):
        with self.lock:
            return {
                "updates": self.updater.snapshot() if self.updater else None,
                "models": self.models.snapshot(),
                "video": self.video_data(),
                "job": self.job.snapshot() if self.job else None,
                "batchPlan": self.batch_plan.snapshot() if self.batch_plan else None,
                "batchJob": self.batch_job.snapshot() if self.batch_job and self.batch_job is not self.job else None,
            }

    def _require_idle(self):
        if self.job and self.job.snapshot()["status"] == "working":
            raise ValueError("Finish or cancel the current job first.")

    def _clear_job(self):
        if self.job and self.job.action != "batch":
            self.job.result.unlink(missing_ok=True)
        self.job = None

    def scan_batch(self, data):
        with self.lock:
            self._require_idle()
            self.serial += 1
            number = self.serial
        plan = BatchPlan(number, data)
        with self.lock:
            self._require_idle()
            if number != self.serial:
                raise ValueError("Another action changed the session. Scan again.")
            if self.batch_job:
                self.batch_job.discard()
                if self.job is self.batch_job:
                    self.job = None
                self.batch_job = None
            self.batch_plan = plan
            return plan.snapshot()

    def open_batch_item(self, data):
        with self.lock:
            self._require_idle()
            batch = self.batch_job
            row = data.get("id")
            if not batch or batch.id != data.get("jobId") or type(row) is not int or row not in batch.results:
                raise ValueError("This batch result is no longer available.")
            item = next(entry for entry in batch.items if entry["id"] == row)
            result = json.loads(batch.results[row].read_text(encoding="utf-8"))
            name = Path(item["saved"] or batch.plan.subtitles[item["subtitle"]]).name
            return {"video": self.open(str(batch.plan.videos[row])), "name": name,
                    "language": batch.language, "method": batch.method, "model": batch.model,
                    "languages": result.get("languages", []), "languageReview": result.get("languageReview", 0),
                    "cues": result["cues"], "sync": result["sync"]}

    def open(self, raw_path):
        if not raw_path:
            return {"cancelled": True}
        path = validate_file(raw_path)
        with self.lock:
            self._require_idle()
            info = probe(path)
            self._clear_job()
            for leftover in self.workspace.glob("audio-*.wav"):
                leftover.unlink(missing_ok=True)
            for leftover in self.workspace.glob("preview-*.mp4"):
                try:
                    leftover.unlink(missing_ok=True)
                except OSError:
                    pass
            self.serial += 1
            self.video = {"id": self.serial, "path": path, "info": info, "previews": {}}
            return self.video_data()

    def video_data(self):
        if not self.video:
            return None
        video = self.video
        return {**video["info"], "id": video["id"], "url": f"media/video/{video['id']}"}

    def _launch(self, job):
        def run():
            try:
                job.run()
            finally:
                with self.lock:
                    if self.job is None or self.job is job:
                        self.models.set_busy(False)

        self._clear_job()
        self.job = job
        self.models.set_busy(job.action != "preview")
        job.thread = threading.Thread(target=run, daemon=True)
        job.thread.start()
        return job.snapshot()

    def start(self, data):
        with self.lock:
            self._require_idle()
            model = data.get("model", "small")
            language = data.get("language", "auto")
            if model not in ("base", "small") or not isinstance(language, str) or not re.fullmatch(r"auto|multi|[a-z]{2,3}", language):
                raise ValueError("Choose a speech model and a source language.")
            action = data.get("action")
            if action == "batch":
                if self.batch_plan is None:
                    raise ValueError("Scan a season folder first.")
                self.serial += 1
                batch = BatchJob(self.serial, self.batch_plan, data, self.workspace, self.model_cache, Job)
                if self.batch_job:
                    self.batch_job.discard()
                self.batch_job = batch
                return self._launch(batch)
            if not self.video or data.get("videoId") != self.video["id"]:
                raise ValueError("Open the video before starting a job.")
            info = self.video["info"]
            track = data.get("track", info["defaultTrack"])
            if action not in ("preview", "generate", "sync"):
                raise ValueError("Choose a studio action.")
            if (track is None and (action != "preview" or info["tracks"])) or (track is not None and (type(track) is not int or track not in [row["index"] for row in info["tracks"]])):
                raise ValueError("Choose an audio track for this video.")
            self.serial += 1
            number = self.serial
            config = {
                "action": action, "video": str(self.video["path"]), "info": info, "track": track,
                "model": model, "language": language, "modelCache": str(self.model_cache),
                "autosave": bool(data.get("autosave", True)),
                "translationMode": "detailed" if data.get("translationMode") == "detailed" else "compact",
            }
            if action == "preview":
                config.update(preview=str(self.workspace / f"preview-{number}.mp4"), forceEncode=bool(data.get("forceEncode")))
            else:
                config["audio"] = str(self.workspace / f"audio-{self.video['id']}-{track}.wav")
            if action == "sync":
                cues = data.get("cues")
                srt_bytes(cues)
                config.update(cues=[{**cue, "start": max(0, cue["start"])} for cue in cues if cue["end"] > max(0, cue["start"])], precise=bool(data.get("precise")), speedOnly=bool(data.get("speedOnly")))
            return self._launch(Job(number, config, self.workspace))

    def result(self):
        with self.lock:
            if not self.job or self.job.snapshot()["status"] != "done":
                raise ValueError("The result is still being prepared.")
            if self.job.action == "batch":
                return self.job.snapshot()
            result = json.loads(self.job.result.read_text(encoding="utf-8"))
            if "preview" in result:
                number = self.job.id
                self.video["previews"][number] = Path(result["preview"])
                return {"preview": f"media/preview/{number}"}
            return result

    def export(self, data):
        contents = srt_bytes(data.get("cues"))
        fallback = self.video["path"].stem if self.video else "Sinhala"
        name = data.get("name") or fallback + ".srt"
        if not isinstance(name, str) or Path(name).name != name or not name.lower().endswith(".srt") or "/" in name or "\\" in name:
            name = fallback + ".srt"
        selected = self.dialog("save", name)
        if not selected:
            return {"cancelled": True}
        destination = Path(selected)
        if destination.suffix.lower() != ".srt":
            destination = destination.with_suffix(".srt")
        save_atomic(destination, contents)
        return {"saved": str(destination)}

    def media(self, route):
        if not self.video:
            return None
        parts = route.split("/")
        if len(parts) != 3 or not parts[2].isdigit():
            return None
        number = int(parts[2])
        if parts[1] == "video" and number == self.video["id"]:
            return self.video["path"]
        if parts[1] == "preview":
            return self.video["previews"].get(number)
        return None

    def stop(self):
        self.models.stop()
        if self.job:
            self.job.cancel()
            if self.job.thread and self.job.thread.is_alive():
                self.job.thread.join(timeout=6)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def handle_one_request(self):
        self.response_started = False
        try:
            super().handle_one_request()
        except ConnectionError:
            self.close_connection = True

    def route(self):
        if self.headers.get("Host") != self.server.host_header:
            return None
        prefix = f"/{self.server.studio.token}/"
        path = urlsplit(self.path).path
        return path[len(prefix):] if path.startswith(prefix) else None

    def start_response(self, code, kind, length, headers=()):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        for key, value in headers:
            self.send_header(key, value)
        self.response_started = True
        self.end_headers()

    def respond(self, value, code=200):
        data = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.start_response(code, "application/json; charset=utf-8", len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    def serve_media(self, path):
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            first, last, code = 0, size - 1, 200
            headers = [("Accept-Ranges", "bytes")]
            requested = self.headers.get("Range")
            if requested:
                match = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", requested)
                if match and match[1]:
                    first = int(match[1])
                    last = min(last, int(match[2])) if match[2] else last
                elif match and match[2] and int(match[2]):
                    first = max(0, size - int(match[2]))
                else:
                    first = size
                if first > last:
                    self.start_response(416, "application/octet-stream", 0, [*headers, ("Content-Range", f"bytes */{size}")])
                    return
                code = 206
                headers.append(("Content-Range", f"bytes {first}-{last}/{size}"))
            remaining = last - first + 1
            kind = VIDEO_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.start_response(code, kind, remaining, headers)
            if self.command != "HEAD":
                stream.seek(first)
                while remaining:
                    chunk = stream.read(min(remaining, 256 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    def do_GET(self):
        route = self.route()
        studio = self.server.studio
        try:
            if route in ASSETS:
                name, kind = ASSETS[route]
                data = (ROOT / "web" / name).read_bytes()
                self.start_response(200, kind, len(data))
                if self.command != "HEAD":
                    self.wfile.write(data)
            elif route == "api/session":
                self.respond(studio.session())
            elif route == "api/models":
                self.respond(studio.models.snapshot())
            elif route == "api/updates" and studio.updater:
                self.respond(studio.updater.snapshot())
            elif route == "api/job":
                self.respond(studio.job.snapshot() if studio.job else None)
            elif route == "api/result":
                self.respond(studio.result())
            else:
                path = studio.media(route) if route else None
                if path and path.is_file():
                    self.serve_media(path)
                else:
                    self.respond({"error": "Studio resource not found."}, 404)
        except (OSError, ValueError) as error:
            if isinstance(error, ConnectionError) or self.response_started:
                raise
            self.respond({"error": str(error)}, 400)

    do_HEAD = do_GET

    def do_POST(self):
        route = self.route()
        origin = self.headers.get("Origin")
        if route is None or self.headers.get("X-ACS-Studio") != "1" or (origin and origin != f"http://{self.server.host_header}"):
            self.respond({"error": "Studio request rejected."}, 403)
            return
        studio = self.server.studio
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 12_000_000:
                raise ValueError("The studio request has an invalid size.")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("The studio request has an invalid format.")
            if route == "api/open-video":
                result = studio.open(data.get("path") if "path" in data else studio.dialog("video"))
            elif route == "api/models":
                result = studio.models.action(data.get("action"))
            elif route == "api/updates" and studio.updater:
                result = studio.updater.action(data.get("action"))
            elif route == "api/batch-folder":
                result = {"folder": studio.dialog("folder", initial=data.get("folder")) or ""}
            elif route == "api/batch-scan":
                result = studio.scan_batch(data)
            elif route == "api/batch-open":
                result = studio.open_batch_item(data)
            elif route == "api/parse":
                source = data.get("text")
                if not isinstance(source, str):
                    raise ValueError("Choose a UTF-8 SRT file.")
                cues, skipped = parse_srt_with_stats(source)
                result = {"cues": cues, "skippedEmpty": skipped}
            elif route == "api/start":
                result = studio.start(data)
            elif route == "api/cancel":
                if studio.job:
                    studio.job.cancel()
                result = {"ok": True}
            elif route == "api/save":
                result = studio.export(data)
            elif route == "api/exit":
                if getattr(self.server, "close_window", None):
                    self.respond({"ok": True, "desktop": True})
                    self.server.close_window()
                    return
                studio.stop()
                self.respond({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            else:
                self.respond({"error": "Studio action not found."}, 404)
                return
            self.respond(result)
        except (ValueError, TypeError, OSError, subprocess.TimeoutExpired) as error:
            if isinstance(error, ConnectionError) or self.response_started:
                raise
            self.respond({"error": str(error)}, 400)


def main():
    parser = argparse.ArgumentParser(description="Run ACS Subtitle Studio on this computer.")
    parser.add_argument("video", nargs="?")
    parser.add_argument("--no-browser", action="store_true", help="Run only the local server, without a desktop window.")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ACS-Subtitle-Studio-") as workspace:
        studio = Studio(workspace)
        if options.video:
            studio.open(options.video)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.studio = studio
            server.host_header = f"127.0.0.1:{server.server_port}"
            url = f"http://{server.host_header}/{studio.token}/"
            try:
                if options.no_browser:
                    print(f"ACS Subtitle Studio is running.\n{url}\nKeep this window open while using the studio.", flush=True)
                    server.serve_forever()
                else:
                    from desktop import run_window
                    version = ROOT / "release-version.txt"
                    if FROZEN and version.is_file():
                        from portable_updates import Updater
                        settings = Path(os.environ["LOCALAPPDATA"]) / "ACS-Subtitle-Studio"
                        studio.updater = Updater(Path(sys.executable), version.read_text(encoding="ascii").strip(), settings)
                    run_window(server, url)
            except KeyboardInterrupt:
                pass
            finally:
                studio.stop()
            if studio.updater:
                studio.updater.finish()


if __name__ == "__main__":
    if FROZEN and len(sys.argv) == 3 and sys.argv[1] == "--worker":
        from engine import main as run_worker
        run_worker(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "--pick":
        pick_file(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "")
    else:
        try:
            main()
        except Exception as error:
            if not WINDOWLESS:
                raise
            import ctypes
            hint = "Try reopening ACS Subtitle Studio." if FROZEN else "Try reopening Start-ACS-Studio.cmd."
            ctypes.windll.user32.MessageBoxW(None, f"{error}\n\n{hint}", "ACS Subtitle Studio", 0x10)
            sys.exit(1)
