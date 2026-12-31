"""Check the Windows release EXE without a browser, AI models or a source checkout."""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from http.client import HTTPConnection
from pathlib import Path


def wait_for_server(process, log):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and process.poll() is None:
        match = re.search(rb"http://127\.0\.0\.1:(\d+)(/[\w-]+/)", log.read_bytes())
        if match:
            return int(match[1]), match[2].decode("ascii")
        time.sleep(0.25)
    raise RuntimeError(f"Studio did not start (exit code {process.poll()})")


def check_editor(port, prefix, clip):
    def fetch(route, payload=None, partial=False):
        headers = {"Range": "bytes=0-127"} if partial else {}
        if payload is not None:
            headers.update({"X-ACS-Studio": "1", "Content-Type": "application/json"})
        connection = HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            body = json.dumps(payload) if payload is not None else None
            connection.request("POST" if body else "GET", prefix + route, body, headers)
            response = connection.getresponse()
            data = response.read()
            if response.status != (206 if partial else 200) or not data:
                raise RuntimeError(f"Unexpected response for {route!r} (HTTP {response.status})")
            return json.loads(data) if route.startswith("api/") else data
        finally:
            connection.close()

    try:
        for name in ("", "studio.css", "editor.js", "batch.js", "studio.svg", "dusk.png"):
            fetch(name)
        video = fetch("api/session")["video"]
        if video["name"] != clip.name or not video["tracks"] or video["duration"] < 1000:
            raise RuntimeError("The bundled ffprobe did not detect the test streams")
        if fetch(video["url"], partial=True) != clip.read_bytes()[:128]:
            raise RuntimeError("Video byte range mismatch")
        state = fetch("api/start", {"action": "preview", "videoId": video["id"], "forceEncode": True})
        deadline = time.monotonic() + 120
        while state["status"] == "working" and time.monotonic() < deadline:
            time.sleep(0.5)
            state = fetch("api/job")
        if state["status"] != "done":
            raise RuntimeError(state.get("error") or "Preview worker timed out")
        preview = fetch(fetch("api/result")["preview"], partial=True)
        if len(preview) != 128 or preview[4:8] != b"ftyp":
            raise RuntimeError("Expected a byte range from an MP4 preview")
    finally:
        fetch("api/exit", {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ACS release check ") as folder:
        root = Path(folder)
        exe = root / args.exe.name
        shutil.copyfile(args.exe, exe)
        work = root / "Empty working directory"
        work.mkdir()
        clip = root / "Test clip.mkv"
        subprocess.run([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10",
            "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2", "-c:v", "ffv1", "-c:a", "pcm_s16le",
            str(clip),
        ], check=True, timeout=30)
        windows = Path(os.environ["SystemRoot"])
        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(("PYTHON", "VIRTUAL_ENV", "_PYI", "FFMPEG", "FFPROBE"))}
        env["PATH"] = os.pathsep.join((str(windows / "System32"), str(windows)))
        log = root / "server.log"
        with log.open("wb") as output:
            process = subprocess.Popen(
                [str(exe), "--no-browser", str(clip)], cwd=work, env=env, stdout=output,
                stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                port, prefix = wait_for_server(process, log)
                check_editor(port, prefix, clip)
            finally:
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], timeout=10)
                    process.wait(timeout=10)
                    raise
            if process.returncode:
                raise RuntimeError(f"Studio exited with code {process.returncode}")
    print("Standalone editor, media ranges, FFmpeg preview and clean exit passed.")


if __name__ == "__main__":
    main()
